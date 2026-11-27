import logging
from dataclasses import dataclass
from datetime import date
from typing import Protocol, TypedDict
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
from plataforma.workflow import Contract, Node, RouterSpec, SkillSpec, State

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
READ_SCOPES = ("read:jira-work",)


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


class EvaluationPorts(Protocol):
    """O que as Skills da avaliação usam: a fonte da issue, o avaliador, as regras candidatas e
    a data do run."""

    @property
    def source(self) -> IssueSource: ...

    @property
    def evaluator(self) -> Evaluator: ...

    @property
    def mandates(self) -> list[Mandate]: ...

    @property
    def today(self) -> date: ...


@dataclass(frozen=True)
class EvaluationSetup:
    """As portas da avaliação fora de um run de agente: gabarito, CLI e regras sobre o
    artefato de um gerador."""

    source: IssueSource
    evaluator: Evaluator
    mandates: list[Mandate]
    today: date


class IssueKeyInput(Contract):
    issue_key: str


class SnapshotOutput(Contract):
    snapshot: IssueSnapshot


class SnapshotInput(Contract):
    snapshot: IssueSnapshot


class ApplicableOutput(Contract):
    applicable: list[Mandate]


class EvaluateInput(Contract):
    snapshot: IssueSnapshot
    applicable: list[Mandate]


class EvaluateOutput(Contract):
    sent: list[Mandate]
    unmapped: list[Finding]
    result: Claims | EvaluatorFailure | None


class ConsolidateInput(Contract):
    snapshot: IssueSnapshot
    applicable: list[Mandate]
    sent: list[Mandate]
    unmapped: list[Finding]
    result: Claims | EvaluatorFailure | None


class EvaluationOutput(Contract):
    evaluation: Evaluation


class EvaluationInput(Contract):
    evaluation: Evaluation


def _judged(state: State) -> list[Finding]:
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


def load_issue(ports: EvaluationPorts) -> Node:
    source = ports.source

    def node(state: State) -> State:
        return {"snapshot": source.load(state["issue_key"])}

    return node


def select_mandates(ports: EvaluationPorts) -> Node:
    mandates, today = ports.mandates, ports.today

    def node(state: State) -> State:
        snapshot = state["snapshot"]
        applicable = select_applicable(mandates, snapshot.project, snapshot.issue_type, today)
        return {"applicable": applicable}

    return node


def evaluate(ports: EvaluationPorts) -> Node:
    evaluator = ports.evaluator

    def node(state: State) -> State:
        sendable, unmapped = split_unmapped(state["applicable"], state["snapshot"])
        result = evaluator.evaluate(state["snapshot"], sendable) if sendable else None
        return {"sent": sendable, "unmapped": unmapped, "result": result}

    return node


def consolidate(ports: EvaluationPorts) -> Node:
    evaluator = ports.evaluator

    def node(state: State) -> State:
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

    return node


EVALUATION_SKILLS = (
    SkillSpec(
        id="jira.issue.read@1",
        purpose="Lê a issue do Jira com o acesso de quem pediu e a converte em IssueSnapshot "
        "(campos lógicos em texto plano).",
        owner="plataforma",
        input=IssueKeyInput,
        output=SnapshotOutput,
        effect="read",
        scopes=READ_SCOPES,
        node=load_issue,
    ),
    SkillSpec(
        id="mandates.select@1",
        purpose="Escolhe, entre as regras vigentes do agente, as que valem para o projeto e o "
        "tipo da issue.",
        owner="plataforma",
        input=SnapshotInput,
        output=ApplicableOutput,
        effect="read",
        node=select_mandates,
    ),
    SkillSpec(
        id="mandates.evaluate@1",
        purpose="Pergunta ao avaliador do agente se a issue cumpre as regras aplicáveis cujos "
        "campos ela tem; as outras viram achado sem campo mapeado.",
        owner="plataforma",
        input=EvaluateInput,
        output=EvaluateOutput,
        effect="read",
        node=evaluate,
    ),
    SkillSpec(
        id="mandates.consolidate@1",
        purpose="Confere a evidência de cada achado contra a issue e fecha a avaliação com o "
        "veredito geral.",
        owner="plataforma",
        input=ConsolidateInput,
        output=EvaluationOutput,
        effect="read",
        node=consolidate,
    ),
)
EVALUATION_ROUTERS = (
    RouterSpec(
        id="mandates.route_overall@1",
        purpose="Segue pelo veredito geral da avaliação.",
        owner="plataforma",
        input=EvaluationInput,
        outcomes=("pass", "fail", "inconclusive"),
        route=lambda state: state["evaluation"].overall,
    ),
)
EVALUATION_NODES = dict(
    zip(
        ("load_issue", "select_mandates", "evaluate", "validate"),
        EVALUATION_SKILLS,
        strict=True,
    )
)


def build_graph(
    source: IssueSource,
    evaluator: Evaluator,
    catalog: list[Mandate],
    today: date,
    checkpointer: BaseCheckpointSaver | None = None,
):
    return build_evaluation_graph(EvaluationSetup(source, evaluator, catalog, today), checkpointer)


def build_evaluation_graph(ports: EvaluationPorts, checkpointer: BaseCheckpointSaver | None = None):
    graph = StateGraph(EvaluationState)
    for name, skill in EVALUATION_NODES.items():
        graph.add_node(name, skill.node(ports))
    names = list(EVALUATION_NODES)
    graph.add_edge(START, names[0])
    for before, after in zip(names, names[1:], strict=False):
        graph.add_edge(before, after)
    graph.add_edge(names[-1], END)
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
