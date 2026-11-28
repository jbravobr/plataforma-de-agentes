"""O Builder: conversar, ver a recomendação, o diff e a validação, aprovar e acompanhar o PR ou
a issue que a plataforma abre no GitHub. Nunca faz merge."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import BUDGET_EXCEEDED, ErrorBody
from plataforma.builder.service import BuilderInfo
from plataforma.builder.types import (
    BuilderErrorCode,
    BuilderRequest,
    BuilderStatus,
    FileChange,
    GitHubLink,
    Message,
    MissingSkill,
    Recommendation,
    payload_hash,
)
from plataforma.domain import Frozen
from plataforma.identity import Person, people

router = APIRouter(tags=["builder"])

Limit = Annotated[int, Query(ge=1, le=100)]
Text = Annotated[str, Field(min_length=1, max_length=4_000, pattern=r"\S")]
NOT_VISIBLE = {404: {"model": ErrorBody, "description": "Não existe, ou não é seu"}}
CONVERSE = {
    **BUDGET_EXCEEDED,
    409: {"model": ErrorBody, "description": "invalid_transition ou conversation_changed"},
    422: {
        "model": ErrorBody,
        "description": "secret_in_message: a mensagem parece trazer um segredo; nada é gravado",
    },
    502: {
        "model": ErrorBody,
        "description": "github_error, github_forbidden, llm_error, llm_refusal ou "
        "invalid_llm_output: o GitHub ou o modelo falharam; nada foi gravado",
    },
    503: {"model": ErrorBody, "description": "builder_unavailable: falta [builder] ou token"},
}


class StartBuilder(Frozen):
    message: Text
    idempotency_key: str = Field(min_length=1, max_length=200)


class SayToBuilder(Frozen):
    message: Text


class ApproveBuilder(Frozen):
    """O `payload_hash` que a tela mostrou. A aprovação vale só para esse diff sobre esse
    commit-base."""

    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class DraftView(BaseModel):
    """O rascunho atual. `refused`: o que a fronteira recusou na resposta do assistente (os
    arquivos não são guardados). `problems`: o que agents check e workflows check acharam com
    os arquivos sobre o commit-base. `payload_hash` existe só quando o rascunho é aprovável."""

    recommendation: Recommendation | None
    message: str | None
    title: str | None
    files: list[FileChange]
    missing_skill: MissingSkill | None
    refused: list[str]
    problems: list[str]
    base_sha: str | None
    diff: str
    target: Literal["pull_request", "issue"] | None = Field(
        description="O que a aprovação abre no GitHub; null se nada sai da plataforma."
    )
    branch: str | None = Field(description="PR: a branch builder/<id> que a aprovação cria.")
    payload_hash: str | None


class BuilderRequestView(BaseModel):
    id: UUID
    status: BuilderStatus = Field(
        description="draft: conversa aberta; approved e opening: o worker abre o PR ou a issue; "
        "opened: aberto (veja `link`); stale: o branch base andou antes da branch existir, "
        "mande outra mensagem para refazer; failed: veja `error_code`."
    )
    requested_by: Person
    messages: list[Message]
    draft: DraftView | None
    approved_by: Person | None
    approved_at: datetime | None
    approved_hash: str | None
    link: GitHubLink | None = Field(
        description="O PR ou a issue, com o estado lido do GitHub ao abrir esta página."
    )
    error_code: BuilderErrorCode | None
    created_at: datetime
    updated_at: datetime


class BuilderRequestSummary(BaseModel):
    id: UUID
    status: BuilderStatus
    title: str = Field(description="O título do rascunho, ou a primeira mensagem.")
    link: GitHubLink | None
    created_at: datetime
    updated_at: datetime


def _draft(request: BuilderRequest) -> DraftView | None:
    draft = request.draft
    if draft is None:
        return None
    reply, payload = draft.reply, draft.payload
    return DraftView(
        recommendation=reply and reply.recommendation,
        message=reply and reply.message,
        title=reply and reply.title,
        files=reply.files if reply else [],
        missing_skill=reply and reply.missing_skill,
        refused=draft.refused,
        problems=draft.problems,
        base_sha=draft.base_sha,
        diff=draft.diff,
        target=payload and payload.kind,
        branch=getattr(payload, "branch", None),
        payload_hash=payload and payload_hash(payload),
    )


def _view(ctx: Context, request: BuilderRequest) -> BuilderRequestView:
    with Session(ctx.engine) as session:
        found = people(session, {request.requested_by, request.approved_by} - {None})
    return BuilderRequestView(
        id=request.id,
        status=request.status,
        requested_by=found[request.requested_by],
        messages=request.messages,
        draft=_draft(request),
        approved_by=found.get(request.approved_by),
        approved_at=request.approved_at,
        approved_hash=request.approved_hash,
        link=request.link,
        error_code=request.error_code,
        created_at=request.created_at,
        updated_at=request.updated_at,
    )


def _title(request: BuilderRequest) -> str:
    reply = request.draft and request.draft.reply
    return reply.title if reply else request.messages[0].text[:120]


@router.get("/builder")
def builder_info(_user: CurrentUser, ctx: Context) -> BuilderInfo:
    """Se o Builder está disponível, o repositório e o branch base dos PRs."""
    return ctx.builder.info()


@router.get("/builder/requests")
def list_builder_requests(
    user: CurrentUser, ctx: Context, limit: Limit = 20
) -> list[BuilderRequestSummary]:
    """Os seus pedidos ao Builder, mais recentes primeiro."""
    return [
        BuilderRequestSummary(
            id=request.id,
            status=request.status,
            title=_title(request),
            link=request.link,
            created_at=request.created_at,
            updated_at=request.updated_at,
        )
        for request in ctx.builder.mine(user, limit)
    ]


@router.post(
    "/builder/requests",
    status_code=201,
    responses={200: {"model": BuilderRequestView, "description": "Pedido repetido"}, **CONVERSE},
)
def start_builder_request(
    body: StartBuilder, user: CurrentUser, ctx: Context, response: Response
) -> BuilderRequestView:
    """Começa a conversa: o assistente lê o catálogo no commit-base e responde com a
    recomendação, os arquivos, o diff e a validação."""
    request, created = ctx.builder.start(user, body.message, body.idempotency_key)
    response.status_code = 201 if created else 200
    return _view(ctx, request)


@router.get("/builder/requests/{request_id}", responses=NOT_VISIBLE)
def get_builder_request(request_id: UUID, user: CurrentUser, ctx: Context) -> BuilderRequestView:
    return _view(ctx, ctx.builder.detail(user, request_id))


@router.post(
    "/builder/requests/{request_id}/messages", responses={**NOT_VISIBLE, **CONVERSE}
)
def say_to_builder(
    request_id: UUID, body: SayToBuilder, user: CurrentUser, ctx: Context
) -> BuilderRequestView:
    """Uma mensagem nova refaz o rascunho. Só antes da aprovação, ou depois de stale."""
    return _view(ctx, ctx.builder.say(user, request_id, body.message))


@router.post(
    "/builder/requests/{request_id}/approve",
    responses={
        **NOT_VISIBLE,
        409: {
            "model": ErrorBody,
            "description": "invalid_transition, not_approvable (recusa, problema ou só "
            "pergunta) ou diff_mismatch (o rascunho mudou desde que foi exibido)",
        },
    },
)
def approve_builder_request(
    request_id: UUID, body: ApproveBuilder, user: CurrentUser, ctx: Context
) -> BuilderRequestView:
    """Aprova o rascunho com o hash que a tela mostrou; o worker cria a branch builder/<id> e
    abre o PR (ou a issue da Skill que falta). A plataforma nunca faz merge."""
    return _view(ctx, ctx.builder.approve(user, request_id, body.payload_hash))
