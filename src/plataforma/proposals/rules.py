"""Regras puras da proposta: o que o servidor aceita do proponente e o que fazer na escrita."""

from datetime import datetime
from typing import Literal

from pydantic import JsonValue

from plataforma.domain import DomainError, canonical_hash
from plataforma.evaluation.types import LogicalField, Mandate
from plataforma.jira.adf import jira_value_to_text
from plataforma.proposals.types import (
    MAX_VALUE_LENGTH,
    Draft,
    FieldBase,
    Proposal,
    ProposalPayload,
)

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


def next_write_step(current: JsonValue, proposal: Proposal, now: datetime) -> WriteStep:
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
