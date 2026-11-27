from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from plataforma.domain import DomainError
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.ports import IssueSource
from plataforma.evaluation.types import Finding, IssueSnapshot, LogicalField, Mandate
from plataforma.proposals.ports import Proposer
from plataforma.proposals.repository import Proposals
from plataforma.proposals.rules import check_draft, failed_finding
from plataforma.proposals.types import Draft, FieldBase, ProposalPayload
from plataforma.proposals.writing import WriterFactory, write_approved
from plataforma.runs.types import Run

PROPOSAL_STATE_TYPES = (FieldBase, Draft, ProposalPayload)
"""Tipos da proposta que voltam do checkpoint, além dos da avaliação."""

NODES = ("load_base", "draft", "check_draft", "open_proposal", "await_approval", "write")


class ProposalState(TypedDict, total=False):
    source_run_id: str
    mandate_id: str
    snapshot: IssueSnapshot
    mandate: Mandate
    finding: Finding
    base: dict[LogicalField, FieldBase]
    drafted: Draft
    payload: ProposalPayload
    proposal_id: str


@dataclass(frozen=True)
class ProposalDeps:
    runs: Callable[[UUID], Run | None]
    sources: Callable[[UUID], IssueSource]
    writers: WriterFactory
    proposer: Proposer
    catalog: MandateCatalog
    proposals: Proposals
    clock: Callable[[], datetime]


def build_proposal_graph(deps: ProposalDeps, run: Run, checkpointer: BaseCheckpointSaver):
    """Grafo de um run de proposta. Antes da aprovação tudo usa o acesso de quem pediu; a
    escrita usa o de quem aprovou. O estado guarda o `proposal_id`, e o nó de escrita lê a
    proposta do banco, que é a fonte de verdade do payload e do status."""
    requester = run.requested_by

    def load_base(state: ProposalState) -> ProposalState:
        source_run = deps.runs(UUID(state["source_run_id"]))
        finding = failed_finding(source_run, requester, state["mandate_id"])
        mandate = deps.catalog.get(finding.mandate_id, finding.mandate_version)
        if mandate is None:
            raise DomainError(
                f"o Mandate {finding.mandate_id} v{finding.mandate_version} não está no catálogo"
            )
        snapshot = deps.sources(requester).load(source_run.job.issue_key)
        writer = deps.writers(requester)
        base: dict[LogicalField, FieldBase] = {}
        for logical in mandate.fields:
            field = writer.field(snapshot, logical)
            if field is not None:
                base[logical] = FieldBase(
                    field_id=field.id,
                    name=field.name,
                    raw=writer.read(snapshot.issue_key, field.id),
                    kind=writer.kind(snapshot.issue_key, field.id),
                )
        return {"snapshot": snapshot, "mandate": mandate, "finding": finding, "base": base}

    def draft(state: ProposalState) -> ProposalState:
        return {
            "drafted": deps.proposer.propose(state["snapshot"], state["mandate"], state["finding"])
        }

    def check(state: ProposalState) -> ProposalState:
        issue_key = state["snapshot"].issue_key
        return {
            "payload": check_draft(issue_key, state["mandate"], state["base"], state["drafted"])
        }

    def open_proposal(state: ProposalState) -> ProposalState:
        payload = state["payload"]
        base = state["base"][payload.logical_field]
        rationale = state["drafted"].rationale
        proposal_id = deps.proposals.open(run, state["mandate"], payload, base, rationale)
        return {"proposal_id": str(proposal_id)}

    def await_approval(state: ProposalState) -> ProposalState:
        interrupt({"proposal_id": state["proposal_id"]})
        return {}

    def write(state: ProposalState) -> ProposalState:
        write_approved(deps.proposals, deps.writers, UUID(state["proposal_id"]), deps.clock)
        return {}

    graph = StateGraph(ProposalState)
    for name, node in zip(
        NODES, (load_base, draft, check, open_proposal, await_approval, write), strict=True
    ):
        graph.add_node(name, node)
    graph.add_edge(START, NODES[0])
    for before, after in zip(NODES, NODES[1:], strict=False):
        graph.add_edge(before, after)
    graph.add_edge(NODES[-1], END)
    return graph.compile(checkpointer=checkpointer)
