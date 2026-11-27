from datetime import date, datetime
from typing import Literal

from pydantic import Field

from plataforma.domain import Frozen
from plataforma.evaluation.types import LogicalField, MandateScope, MandateStatus, Severity

MandateTransition = Literal["submit", "request_changes", "approve", "retire", "discard"]
ProvenanceKind = Literal["rovo", "yaml", "manual"]


class Provenance(Frozen):
    """De onde veio a versão. Gravada na criação e nunca editada; o rascunho criado a partir
    de uma versão herda a proveniência dela."""

    kind: ProvenanceKind
    confluence_url: str | None = None
    page_title: str | None = None
    prompt: str | None = None
    prompt_hash: str | None = None
    captured_at: datetime | None = None
    imported_by: str
    imported_at: datetime


class MandateDraft(Frozen):
    """O conteúdo editável de uma versão. O rascunho aceita campos faltando; o submit exige o
    Mandate completo."""

    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    severity: Severity | None = None
    scope: MandateScope | None = None
    fields: list[LogicalField] | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    source: str | None = None
    owner: str | None = None
    example: bool = False


class MandateRecord(Frozen):
    """Uma versão no banco. `owners` são subjects: quem pode aprovar, pedir mudança e
    aposentar; o primeiro é quem criou a regra."""

    id: str
    version: int = Field(ge=1)
    status: MandateStatus
    body: MandateDraft
    owners: list[str] = Field(min_length=1)
    created_by: str
    edited_by: str
    approved_by: str | None = None
    approved_at: datetime | None = None
    superseded_by: int | None = None
    review_note: str | None = None
    provenance: Provenance
    created_at: datetime
    updated_at: datetime


class MandateEvent(Frozen):
    """Uma mudança de status: `kind` é o status novo."""

    id: int
    mandate_id: str
    version: int
    at: datetime
    kind: MandateStatus
    actor: str
    note: str | None = None
