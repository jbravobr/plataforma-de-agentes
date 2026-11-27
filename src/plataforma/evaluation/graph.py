import logging
from datetime import date
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from plataforma.evaluation import types
from plataforma.evaluation.mandates import select_applicable
from plataforma.evaluation.ports import (
    Claims,
    Evaluator,
    EvaluatorFailure,
    EvaluatorResult,
    IssueSource,
    Usage,
)
from plataforma.evaluation.rules import (
    check_evidence,
    inconclusive,
    overall,
    reconcile,
    split_unmapped,
)
from plataforma.evaluation.types import Evaluation, Finding, IssueSnapshot, Mandate

logger = logging.getLogger(__name__)

_STATE_TYPES = (
    types.IssueSnapshot,
    types.Mandate,
    types.MandateScope,
    types.Finding,
    types.ClaimedFinding,
    types.Quote,
    types.Absent,
    types.Evaluation,
    Claims,
    EvaluatorFailure,
    Usage,
)


def graph_serde(*extra: type) -> JsonPlusSerializer:
    """Serializador do estado: só os tipos de domínio listados voltam do checkpoint."""
    return JsonPlusSerializer(
        allowed_msgpack_modules=[
            (cls.__module__, cls.__name__) for cls in (*_STATE_TYPES, *extra)
        ]
    )


class EvaluationState(TypedDict, total=False):
    issue_key: str
    snapshot: IssueSnapshot
    applicable: list[Mandate]
    sent: list[Mandate]
    unmapped: list[Finding]
    result: EvaluatorResult | None
    evaluation: Evaluation


def _judged(state: EvaluationState) -> list[Finding]:
    sent, snapshot = state["sent"], state["snapshot"]
    match state["result"]:
        case None:
            return []
        case EvaluatorFailure(reason=reason, detail=detail):
            return [inconclusive(mandate, reason, detail) for mandate in sent]
        case Claims(findings=claims):
            findings, discarded = reconcile(sent, claims)
            if discarded:
                logger.warning(
                    "%s: %d finding(s) descartado(s): %s",
                    snapshot.issue_key,
                    len(discarded),
                    ", ".join(discarded),
                )
            return [check_evidence(finding, snapshot) for finding in findings]


def build_graph(
    source: IssueSource,
    evaluator: Evaluator,
    catalog: list[Mandate],
    today: date,
    checkpointer: BaseCheckpointSaver | None = None,
):
    def load_issue(state: EvaluationState) -> EvaluationState:
        return {"snapshot": source.load(state["issue_key"])}

    def select_mandates(state: EvaluationState) -> EvaluationState:
        snapshot = state["snapshot"]
        applicable = select_applicable(catalog, snapshot.project, snapshot.issue_type, today)
        return {"applicable": applicable}

    def evaluate(state: EvaluationState) -> EvaluationState:
        sendable, unmapped = split_unmapped(state["applicable"], state["snapshot"])
        result = evaluator.evaluate(state["snapshot"], sendable) if sendable else None
        return {"sent": sendable, "unmapped": unmapped, "result": result}

    def validate(state: EvaluationState) -> EvaluationState:
        applicable, snapshot = state["applicable"], state["snapshot"]
        order = {mandate.id: index for index, mandate in enumerate(applicable)}
        findings = sorted(
            [*state["unmapped"], *_judged(state)], key=lambda finding: order[finding.mandate_id]
        )
        status, reason = overall(findings, applicable)
        evaluation = Evaluation(
            issue_key=snapshot.issue_key,
            overall=status,
            overall_reason=reason,
            findings=findings,
            mandates_used=[(mandate.id, mandate.version) for mandate in applicable],
            model_alias=evaluator.model_alias,
            prompt_version=evaluator.prompt_version,
            snapshot_hash=snapshot.content_hash(),
        )
        return {"evaluation": evaluation}

    graph = StateGraph(EvaluationState)
    graph.add_node("load_issue", load_issue)
    graph.add_node("select_mandates", select_mandates)
    graph.add_node("evaluate", evaluate)
    graph.add_node("validate", validate)
    graph.add_edge(START, "load_issue")
    graph.add_edge("load_issue", "select_mandates")
    graph.add_edge("select_mandates", "evaluate")
    graph.add_edge("evaluate", "validate")
    graph.add_edge("validate", END)
    return graph.compile(checkpointer=checkpointer or MemorySaver(serde=graph_serde()))


def run_evaluation(
    issue_key: str,
    *,
    source: IssueSource,
    evaluator: Evaluator,
    catalog: list[Mandate],
    today: date,
) -> Evaluation:
    graph = build_graph(source, evaluator, catalog, today)
    final = graph.invoke(
        {"issue_key": issue_key}, config={"configurable": {"thread_id": uuid4().hex}}
    )
    return final["evaluation"]
