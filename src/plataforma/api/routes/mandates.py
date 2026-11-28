from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import ErrorBody
from plataforma.domain import Frozen
from plataforma.evaluation.mandates import FIRST_AGENT
from plataforma.evaluation.types import LogicalField, MandateScope, MandateStatus, Severity
from plataforma.mandates.rules import diff
from plataforma.mandates.types import (
    MAX_TEXT,
    MAX_TITLE,
    MAX_URL,
    FieldChange,
    Loaded,
    MandateDraft,
    MandateEvent,
    MandateId,
    MandateRecord,
    MandateTransition,
    RovoPrompt,
)

router = APIRouter(tags=["mandates"])

MandateAction = Literal["submit", "approve", "request-changes", "retire", "discard"]
ACTIONS: dict[MandateAction, MandateTransition] = {
    "submit": "submit",
    "approve": "approve",
    "request-changes": "request_changes",
    "retire": "retire",
    "discard": "discard",
}
NOT_FOUND = {404: {"model": ErrorBody, "description": "Mandate ou versão não encontrado"}}
MAX_IMPORT = 200
"""Prompts Rovo por importação."""
UTF8_MAX_BYTES_PER_CHAR = 4
PROMPT_JSON_OVERHEAD_CHARS = 1_000
IMPORT_MAX_BYTES = (
    MAX_IMPORT
    * UTF8_MAX_BYTES_PER_CHAR
    * (MAX_URL + MAX_TITLE + MAX_TEXT + PROMPT_JSON_OVERHEAD_CHARS)
)


def _conflict(codes: str) -> dict:
    return {409: {"model": ErrorBody, "description": codes}}


class MandateCreate(MandateDraft):
    """Regra nova, em rascunho v1. Quem cria é o primeiro owner; `owners` acrescenta outros."""

    id: MandateId
    owners: list[str] = Field(default_factory=list)


class MandatePatch(Frozen):
    """Só rascunho. Campo ausente não muda; null limpa um campo opcional. Trocar `owners`
    exige ser owner."""

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    text: str | None = Field(default=None, min_length=1, max_length=MAX_TEXT)
    severity: Severity | None = None
    scope: MandateScope | None = None
    fields: list[LogicalField] | None = None
    agents: list[str] | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    source: str | None = None
    owner: str | None = None
    example: bool | None = None
    owners: list[str] | None = Field(default=None, min_length=1)


class Decision(Frozen):
    note: str | None = None
    updated_at: datetime | None = Field(
        default=None,
        description="approve: o `updated_at` da versão que a tela mostrou. A aprovação vale só "
        "para essa versão; sem ele, ou se a versão mudou depois, 409 mandate_changed.",
    )


class MandateDetail(BaseModel):
    id: str
    versions: list[MandateRecord] = Field(description="Da mais antiga à mais nova.")
    events: list[MandateEvent] = Field(
        description="Mudanças de status e edições de rascunho, em ordem."
    )


@router.get("/mandates")
def list_mandates(
    _user: CurrentUser,
    ctx: Context,
    status: MandateStatus | None = None,
    q: str | None = None,
    in_force: bool = False,
    agent: str | None = None,
) -> list[MandateRecord]:
    """A última versão de cada regra. `status` filtra pelo status dessa versão; `q` procura
    no id e no título; `agent` deixa só as regras que listam esse agente. `in_force=true` troca
    a última pela versão em vigor hoje (aprovada e na vigência), a que a avaliação e os
    gabaritos usam, mesmo com rascunho aberto depois dela."""
    return ctx.mandates.latest(status, q, in_force, agent)


@router.post("/mandates", status_code=201, responses=_conflict("domain_rule (id já existe)"))
def create_mandate(body: MandateCreate, user: CurrentUser, ctx: Context) -> MandateRecord:
    draft = MandateDraft(**body.model_dump(exclude={"id", "owners"}))
    return ctx.mandates.create(user.subject, body.id, draft, body.owners)


@router.post(
    "/mandates/import",
    responses={
        404: {"model": ErrorBody, "description": "Agente não encontrado"},
        **_conflict("open_draft_exists"),
    },
)
def import_rovo(
    body: Annotated[list[RovoPrompt], Field(max_length=MAX_IMPORT)],
    user: CurrentUser,
    ctx: Context,
    agent: str = FIRST_AGENT,
) -> list[Loaded]:
    """Prompts Rovo viram rascunhos com a proveniência do Confluence; nenhum nasce aprovado.
    A mesma URL com o mesmo prompt devolve `unchanged` e não cria nada. Regra nova vale para
    `agent`; versão nova de uma regra existente mantém os agentes dela."""
    return ctx.mandates.import_rovo(user.subject, body, ctx.agents.get(agent).id)


@router.get("/mandates/{mandate_id}", responses=NOT_FOUND)
def get_mandate(mandate_id: str, _user: CurrentUser, ctx: Context) -> MandateDetail:
    """Versões, eventos e a proveniência de cada versão."""
    return MandateDetail(
        id=mandate_id,
        versions=ctx.mandates.versions(mandate_id),
        events=ctx.mandates.events(mandate_id),
    )


@router.get("/mandates/{mandate_id}/versions/{version}", responses=NOT_FOUND)
def get_version(mandate_id: str, version: int, _user: CurrentUser, ctx: Context) -> MandateRecord:
    return ctx.mandates.version(mandate_id, version)


@router.get("/mandates/{mandate_id}/diff", responses=NOT_FOUND)
def diff_versions(
    mandate_id: str,
    _user: CurrentUser,
    ctx: Context,
    before: Annotated[int, Query(alias="from")],
    after: Annotated[int, Query(alias="to")],
) -> list[FieldChange]:
    """Os campos do conteúdo e os owners que mudaram de `from` para `to`."""
    return diff(ctx.mandates.version(mandate_id, before), ctx.mandates.version(mandate_id, after))


@router.post(
    "/mandates/{mandate_id}/draft",
    status_code=201,
    responses={**NOT_FOUND, **_conflict("open_draft_exists ou domain_rule (sem aprovada)")},
)
def new_draft(mandate_id: str, user: CurrentUser, ctx: Context) -> MandateRecord:
    """Rascunho `última + 1` a partir da maior versão aprovada ou aposentada."""
    return ctx.mandates.new_draft(user.subject, mandate_id)


@router.patch(
    "/mandates/{mandate_id}/versions/{version}",
    responses={**NOT_FOUND, **_conflict("invalid_transition (não é rascunho) ou not_owner")},
)
def edit_draft(
    mandate_id: str, version: int, body: MandatePatch, user: CurrentUser, ctx: Context
) -> MandateRecord:
    """Só owners e quem criou a versão editam o rascunho; trocar os owners, só owners."""
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"owners"})
    return ctx.mandates.edit(user.subject, mandate_id, version, changes, body.owners)


@router.post(
    "/mandates/{mandate_id}/versions/{version}/{action}",
    responses={
        **NOT_FOUND,
        **_conflict(
            "invalid_transition, incomplete_mandate, unknown_field, unknown_agent, "
            "same_editor_cannot_approve, mandate_changed ou not_owner"
        ),
    },
)
def decide(
    mandate_id: str,
    version: int,
    action: MandateAction,
    body: Decision,
    user: CurrentUser,
    ctx: Context,
) -> MandateRecord:
    """submit: qualquer pessoa. discard: owners e quem criou a versão. approve,
    request-changes e retire: só owners. Quem criou ou editou a versão não a aprova, e
    approve leva o `updated_at` da versão exibida. Aprovar aposenta a versão aprovada
    anterior."""
    return ctx.mandates.transition(
        user.subject, mandate_id, version, ACTIONS[action], body.note, body.updated_at
    )
