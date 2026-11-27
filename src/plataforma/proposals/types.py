from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import JsonValue

from plataforma.domain import Frozen, canonical_hash
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.types import LogicalField
from plataforma.runs.types import RunStatus

ProposalStatus = Literal[
    "pending", "approved", "writing", "applied", "rejected", "expired", "stale", "failed"
]
ProposalTransition = Literal[
    "approve", "reject", "expire", "start_write", "applied", "stale", "fail"
]
ProposalErrorCode = Literal[
    "payload_mismatch",
    "jira_write_scope_missing",
    "jira_forbidden",
    "jira_rejected",
    "jira_error",
    "write_unconfirmed",
    "run_ended",
]
FieldKind = Literal["rich_text", "plain_text", "unsupported"]
"""Como o campo aceita escrita, pelo editmeta: ADF, string, ou um tipo que a plataforma não
escreve."""

MAX_VALUE_LENGTH = 32_000


class ProposalPayload(Frozen):
    """O que vai para o Jira. A aprovação fica presa ao hash destes quatro valores."""

    issue_key: str
    field_id: str
    logical_field: LogicalField
    value: str

    def payload_hash(self) -> str:
        return canonical_hash(self.model_dump(mode="json"))


class FieldBase(Frozen):
    """O campo no momento da proposta: o valor bruto, como veio do Jira, e como ele aceita
    escrita (None: quem leu não pode editá-lo)."""

    field_id: str
    name: str
    raw: JsonValue
    kind: FieldKind | None


class Draft(Frozen):
    """O que o proponente sugere, antes de o servidor conferir."""

    logical_field: LogicalField
    value: str
    rationale: str
    usage: Usage | None = None


class Proposal(Frozen):
    id: UUID
    run_id: UUID
    source_run_id: UUID
    mandate_id: str
    mandate_version: int
    payload: ProposalPayload
    field_name: str
    payload_hash: str
    base_hash: str
    base_text: str | None
    rationale: str
    status: ProposalStatus
    error_code: ProposalErrorCode | None
    requested_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    decision_note: str | None
    approved_payload_hash: str | None
    created_at: datetime
    expires_at: datetime
    applied_at: datetime | None


class ProposalEvent(Frozen):
    """Uma mudança de status. `kind` é o status em que a proposta entrou; o detalhe nunca leva
    texto da issue."""

    id: int
    proposal_id: UUID
    at: datetime
    kind: ProposalStatus
    actor: UUID | None
    detail: dict[str, str | int | None]


class FindingProposal(Frozen):
    """Um pedido de proposta feito a partir de um achado: o run que prepara a proposta e, depois
    que ele a abre, a proposta. Enquanto o run não termina, o achado não aceita outro pedido."""

    run_id: UUID
    mandate_id: str
    run_status: RunStatus
    proposal_id: UUID | None
    status: ProposalStatus | None
