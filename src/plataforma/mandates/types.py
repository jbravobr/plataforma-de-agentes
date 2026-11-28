from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import Field

from plataforma.domain import Frozen
from plataforma.evaluation.types import LogicalField, MandateScope, MandateStatus, Severity

MandateTransition = Literal["submit", "request_changes", "approve", "retire", "discard"]
MAX_TITLE = 255
MAX_TEXT = 20_000
"""Uma regra entra inteira em todo prompt de avaliação do agente: o texto tem teto."""
MAX_URL = 2_000
MandateEventKind = Literal[MandateStatus, "edited"]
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

    title: str = Field(min_length=1, max_length=MAX_TITLE)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    severity: Severity | None = None
    scope: MandateScope | None = None
    fields: list[LogicalField] | None = None
    agents: list[str] | None = None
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
    """Uma mudança na versão: `kind` é o status novo, ou `edited` quando o rascunho foi editado
    e o status não mudou."""

    id: int
    mandate_id: str
    version: int
    at: datetime
    kind: MandateEventKind
    actor: str
    note: str | None = None


MandateId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$", max_length=50)]


class RovoPrompt(Frozen):
    """Um prompt Rovo como foi capturado da página do Confluence."""

    confluence_url: str = Field(min_length=1, max_length=MAX_URL)
    page_title: str = Field(min_length=1, max_length=MAX_TITLE)
    prompt: str = Field(min_length=1, max_length=MAX_TEXT)
    captured_at: datetime
    id: MandateId | None = None


class Loaded(Frozen):
    """O que a importação fez com um item: criou a versão ou achou uma igual."""

    mandate_id: str
    version: int
    result: Literal["created", "unchanged"]


class FieldChange(Frozen):
    field: str
    before: Any
    after: Any


class KnownField(Frozen):
    """Um campo lógico de config/jira_fields.toml e os projetos que o mapeiam; `projects`
    nulo quando os defaults o mapeiam para todo projeto."""

    field: str
    projects: list[str] | None
