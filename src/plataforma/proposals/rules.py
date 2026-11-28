"""Regras puras da proposta: o que o servidor aceita do proponente e o que fazer na escrita."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import JsonValue

from plataforma.domain import DomainError, canonical_hash
from plataforma.evaluation.types import Finding, LogicalField, Mandate
from plataforma.gabarito.service import NotFoundError
from plataforma.jira.adf import jira_value_to_text
from plataforma.proposals.types import (
    MAX_VALUE_LENGTH,
    Draft,
    FieldBase,
    FieldProposal,
    ProposalPayload,
)
from plataforma.runs.types import Run, evaluation_of

DraftRefusal = Literal[
    "field_not_allowed",
    "field_not_mapped",
    "field_not_writable",
    "value_too_long",
    "value_unchanged",
]
WriteStep = Literal["applied", "expired", "stale", "put"]


class DraftRefusedError(DomainError):
    def __init__(self, reason: DraftRefusal):
        super().__init__(f"proposta recusada: {reason}")
        self.reason = reason


def same_text(a: str | None, b: str | None) -> bool:
    """Igualdade com espaços em branco colapsados; maiúsculas e acentos contam."""
    return (a or "").split() == (b or "").split()


def raw_hash(raw: JsonValue) -> str:
    return canonical_hash(raw)


def failed_finding(source: Run | None, requester: UUID, mandate_id: str) -> Finding:
    """O achado que a proposta corrige: `fail`, numa avaliação concluída de quem pede."""
    if source is None or source.requested_by != requester or source.job.kind != "agent_run":
        raise NotFoundError("execução de origem não encontrada")
    if source.status != "succeeded":
        raise DomainError(
            f"a execução de origem está {source.status}; só concluída recebe proposta"
        )
    findings = evaluation_of(source).findings
    finding = next((f for f in findings if f.mandate_id == mandate_id), None)
    if finding is None:
        raise NotFoundError(f"a execução de origem não tem achado para {mandate_id}")
    if finding.status != "fail":
        raise DomainError(
            f"o achado de {mandate_id} está {finding.status}; só fail recebe proposta"
        )
    return finding


def check_draft(
    issue_key: str, mandate: Mandate, base: dict[LogicalField, FieldBase], draft: Draft
) -> ProposalPayload:
    """O campo tem de ser do Mandate e estar mapeado na issue, mesmo que o modelo sugira outro."""
    if draft.logical_field not in mandate.fields:
        raise DraftRefusedError("field_not_allowed")
    field = base.get(draft.logical_field)
    if field is None:
        raise DraftRefusedError("field_not_mapped")
    if field.kind == "unsupported":
        raise DraftRefusedError("field_not_writable")
    if len(draft.value) > MAX_VALUE_LENGTH:
        raise DraftRefusedError("value_too_long")
    if same_text(draft.value, jira_value_to_text(field.raw)):
        raise DraftRefusedError("value_unchanged")
    return ProposalPayload(
        issue_key=issue_key,
        field_id=field.field_id,
        logical_field=draft.logical_field,
        value=draft.value,
    )


def next_write_step(current: JsonValue, proposal: FieldProposal, now: datetime) -> WriteStep:
    """Reconciliação antes de qualquer PUT: o Jira não tem idempotency key, então o valor atual
    diz se a escrita já aconteceu, se a issue mudou desde a proposta, ou se ainda dá para
    escrever."""
    if same_text(jira_value_to_text(current), proposal.payload.value):
        return "applied"
    if now >= proposal.expires_at:
        return "expired"
    if raw_hash(current) != proposal.base_hash:
        return "stale"
    return "put"
