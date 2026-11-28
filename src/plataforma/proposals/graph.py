"""Skills da proposta de correção de um campo do Jira: base, rascunho, validação, proposta e
escrita depois da aprovação."""

from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.domain import DomainError
from plataforma.evaluation.types import Finding, IssueSnapshot, LogicalField, Mandate
from plataforma.jira.oauth import READ_SCOPE, WRITE_SCOPE
from plataforma.ports import RunContext
from plataforma.proposals.rules import check_draft, failed_finding
from plataforma.proposals.types import Draft, FieldBase, ProposalPayload
from plataforma.proposals.writing import write_approved
from plataforma.workflow import (
    APPROVAL,
    Contract,
    Node,
    NoFields,
    ProposalRef,
    SkillSpec,
    State,
    Workflow,
    compile_workflow,
)

PROPOSAL_STATE_TYPES = (FieldBase, Draft, ProposalPayload)
"""Tipos da proposta que voltam do checkpoint, além dos da avaliação."""


def load_base(context: RunContext) -> Node:
    ports, requester = context.ports, context.requester

    def node(state: State) -> State:
        source_run = ports.runs(UUID(state["source_run_id"]))
        finding = failed_finding(source_run, requester, state["mandate_id"])
        mandate = ports.catalog.get(finding.mandate_id, finding.mandate_version)
        if mandate is None:
            raise DomainError(
                f"o Mandate {finding.mandate_id} v{finding.mandate_version} não está no catálogo"
            )
        snapshot = ports.sources(requester).load(source_run.job.issue_key)
        writer = ports.writers(requester)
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

    return node


def draft(context: RunContext) -> Node:
    proposer = context.ports.proposer

    def node(state: State) -> State:
        return {"drafted": proposer.propose(state["snapshot"], state["mandate"], state["finding"])}

    return node


def check(_context: RunContext) -> Node:
    def node(state: State) -> State:
        issue_key = state["snapshot"].issue_key
        return {
            "payload": check_draft(issue_key, state["mandate"], state["base"], state["drafted"])
        }

    return node


def open_proposal(context: RunContext) -> Node:
    proposals, run, site = context.ports.proposals, context.run, context.ports.site

    def node(state: State) -> State:
        payload = state["payload"].model_copy(update={"cloud_id": site(run.requested_by)})
        base = state["base"][payload.logical_field]
        rationale = state["drafted"].rationale
        proposal_id = proposals.open(run, state["mandate"], payload, base, rationale)
        return {"proposal_id": str(proposal_id)}

    return node


def write(context: RunContext) -> Node:
    ports = context.ports

    def node(state: State) -> State:
        write_approved(ports.proposals, ports.writers, UUID(state["proposal_id"]), ports.clock)
        return {}

    return node


class SourceInput(Contract):
    source_run_id: str
    mandate_id: str


class BaseOutput(Contract):
    snapshot: IssueSnapshot
    mandate: Mandate
    finding: Finding
    base: dict[LogicalField, FieldBase]


class DraftInput(Contract):
    snapshot: IssueSnapshot
    mandate: Mandate
    finding: Finding


class DraftOutput(Contract):
    drafted: Draft


class CheckInput(Contract):
    snapshot: IssueSnapshot
    mandate: Mandate
    base: dict[LogicalField, FieldBase]
    drafted: Draft


class PayloadOutput(Contract):
    payload: ProposalPayload


class ProposeInput(Contract):
    mandate: Mandate
    base: dict[LogicalField, FieldBase]
    drafted: Draft
    payload: ProposalPayload


PROPOSAL_SKILLS = (
    SkillSpec(
        id="jira.issue.read_fields@1",
        purpose="Lê o achado fail da avaliação de origem, a regra dele e o valor atual dos "
        "campos que ela cita na issue, com o acesso de quem pediu.",
        owner="plataforma",
        input=SourceInput,
        output=BaseOutput,
        effect="read",
        scopes=(READ_SCOPE,),
        node=load_base,
    ),
    SkillSpec(
        id="jira.issue.draft_update@1",
        purpose="Pede ao modelo o novo texto de um campo que corrige o achado fail.",
        owner="plataforma",
        input=DraftInput,
        output=DraftOutput,
        effect="read",
        node=draft,
    ),
    SkillSpec(
        id="jira.issue.check_update@1",
        purpose="Recusa o rascunho fora das regras determinísticas (campo da regra, tamanho, "
        "texto diferente do atual) e monta o payload.",
        owner="plataforma",
        input=CheckInput,
        output=PayloadOutput,
        effect="read",
        node=check,
    ),
    SkillSpec(
        id="jira.issue.propose_update@1",
        purpose="Abre a proposta de alterar o campo da issue, presa ao hash do payload, para uma "
        "pessoa decidir.",
        owner="plataforma",
        input=ProposeInput,
        output=ProposalRef,
        effect="propose",
        node=open_proposal,
    ),
    SkillSpec(
        id="jira.issue.update@1",
        purpose="Grava no Jira o campo da proposta aprovada, com o acesso de quem aprovou, e "
        "reconcilia se a resposta for ambígua.",
        owner="plataforma",
        input=ProposalRef,
        output=NoFields,
        effect="write",
        scopes=(READ_SCOPE, WRITE_SCOPE),
        requires_approval=True,
        node=write,
    ),
)
PROPOSAL = Workflow(
    entrypoint="load_base",
    nodes={
        "load_base": "jira.issue.read_fields@1",
        "draft": "jira.issue.draft_update@1",
        "check_draft": "jira.issue.check_update@1",
        "open_proposal": "jira.issue.propose_update@1",
        "await_approval": APPROVAL.id,
        "write": "jira.issue.update@1",
    },
    edges={
        "load_base": "draft",
        "draft": "check_draft",
        "check_draft": "open_proposal",
        "open_proposal": "await_approval",
        "await_approval": "write",
        "write": "END",
    },
)
"""A proposta de correção de um achado fail, pedida a um agente que pode propor
(`jira.issue.propose_update@1` nas permissões dele)."""
REGISTRY = {skill.id: skill for skill in (*PROPOSAL_SKILLS, APPROVAL)}


def build_proposal_graph(context: RunContext, checkpointer: BaseCheckpointSaver):
    """Grafo de um run de proposta. Antes da aprovação tudo usa o acesso de quem pediu; a
    escrita usa o de quem aprovou. O estado guarda o `proposal_id`, e o nó de escrita lê a
    proposta do banco, que é a fonte de verdade do payload e do status."""
    return compile_workflow(
        PROPOSAL,
        context,
        skills=REGISTRY,
        routers={},
        start=SourceInput,
        checkpointer=checkpointer,
    )
