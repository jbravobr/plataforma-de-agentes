"""Propostas de correção: pedir a partir de um achado `fail`, ver o diff e decidir."""

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import BUDGET_EXCEEDED, ErrorBody
from plataforma.api.pagination import Page, decode_cursor, encode_cursor
from plataforma.api.routes.runs import RunAccepted
from plataforma.confluence.storage import storage_to_text
from plataforma.domain import Frozen
from plataforma.evaluation.types import Mandate
from plataforma.identity import Person, people
from plataforma.proposals.types import (
    FieldProposal,
    PageProposal,
    Proposal,
    ProposalErrorCode,
    ProposalEvent,
    ProposalKind,
    ProposalStatus,
)

router = APIRouter(tags=["propostas"])

Limit = Annotated[int, Query(ge=1, le=100)]
NOT_VISIBLE = {
    404: {
        "model": ErrorBody,
        "description": "Não existe, ou você não lê a issue ou uma página do Confluence que "
        "entrou no conteúdo",
    }
}


class CreateProposal(Frozen):
    idempotency_key: str = Field(min_length=1, max_length=200)


class ApproveProposal(Frozen):
    """O `payload_hash` que a tela mostrou. A aprovação vale só para esse payload."""

    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class RejectProposal(Frozen):
    note: str = Field(min_length=1, max_length=4000, pattern=r"\S")


class ProposalSummary(BaseModel):
    """`mandate_id`, `logical_field` e `field_name`: só em field_update; `title` (o da
    página): só em page_publish."""

    id: UUID
    run_id: UUID
    kind: ProposalKind
    issue_key: str
    mandate_id: str | None
    logical_field: str | None
    field_name: str | None
    title: str | None
    status: ProposalStatus
    error_code: ProposalErrorCode | None
    requested_by: Person
    decided_by: Person | None
    created_at: datetime
    expires_at: datetime


class ProposalEventView(ProposalEvent):
    actor: Person | None


class FieldProposalDetail(FieldProposal):
    """`payload.value` é o valor inteiro proposto e `base_text` o valor do campo quando a
    proposta foi aberta: o diff é entre os dois."""

    requested_by: Person
    decided_by: Person | None
    mandate: Mandate | None
    events: list[ProposalEventView]


class PageProposalDetail(PageProposal):
    """Para a tela de diff da publicação: `base_text` é a página atual em texto quando a
    proposta foi aberta (None se ela ainda não existia) e `new_text` a página proposta em
    texto; `attachments` traz o conteúdo de cada anexo; `findings` é o que as regras do
    agente acharam do artefato (fail não bloqueia), com as regras em `mandates`."""

    requested_by: Person
    decided_by: Person | None
    new_text: str
    mandates: list[Mandate]
    events: list[ProposalEventView]


ProposalDetail = Annotated[FieldProposalDetail | PageProposalDetail, Field(discriminator="kind")]


PEOPLE = {"requested_by", "decided_by"}
People = dict[UUID | None, Person | None]


def _people(ctx: Context, ids: Iterable[UUID | None]) -> People:
    """Nome exibido de cada id, numa consulta só; `None` (ninguém) continua `None`."""
    with Session(ctx.engine) as session:
        return {None: None, **people(session, {id_ for id_ in ids if id_ is not None})}


def _named(proposal: Proposal, found: People) -> dict[str, Person | None]:
    return {field: found[getattr(proposal, field)] for field in PEOPLE}


SUMMARY_OF: dict[ProposalKind, Callable[[Any], dict[str, str | None]]] = {
    "field_update": lambda proposal: {
        "mandate_id": proposal.mandate_id,
        "logical_field": proposal.payload.logical_field,
        "field_name": proposal.field_name,
        "title": None,
    },
    "page_publish": lambda proposal: {
        "mandate_id": None,
        "logical_field": None,
        "field_name": None,
        "title": proposal.payload.title,
    },
}
DETAIL_OF: dict[ProposalKind, Callable[[Any, list[Mandate]], dict[str, Any]]] = {
    "field_update": lambda _proposal, mandates: {"mandate": mandates[0] if mandates else None},
    "page_publish": lambda proposal, mandates: {
        "mandates": mandates,
        "new_text": storage_to_text(proposal.payload.body),
    },
}
DETAIL_MODEL: dict[ProposalKind, type[FieldProposalDetail] | type[PageProposalDetail]] = {
    "field_update": FieldProposalDetail,
    "page_publish": PageProposalDetail,
}
SUMMARY_FIELDS = {"id", "run_id", "kind", "status", "error_code", "created_at", "expires_at"}


def _summary(proposal: Proposal, found: People) -> ProposalSummary:
    return ProposalSummary(
        **proposal.model_dump(include=SUMMARY_FIELDS),
        **_named(proposal, found),
        **SUMMARY_OF[proposal.kind](proposal),
        issue_key=proposal.payload.issue_key,
    )


def _detail(ctx: Context, user: CurrentUser, proposal_id: UUID) -> ProposalDetail:
    proposal, mandates, events = ctx.proposals.detail(user, proposal_id)
    found = _people(
        ctx, [proposal.requested_by, proposal.decided_by, *(event.actor for event in events)]
    )
    return DETAIL_MODEL[proposal.kind](
        **proposal.model_dump(exclude=PEOPLE),
        **_named(proposal, found),
        **DETAIL_OF[proposal.kind](proposal, mandates),
        events=[
            ProposalEventView(**event.model_dump(exclude={"actor"}), actor=found[event.actor])
            for event in events
        ],
    )


@router.post(
    "/runs/{run_id}/findings/{mandate_id}/proposals",
    status_code=202,
    responses={
        200: {
            "model": RunAccepted,
            "description": "Pedido repetido, ou o achado já tem uma proposta em andamento: a "
            "execução dela",
        },
        404: {"model": ErrorBody, "description": "Execução ou achado não encontrado"},
        409: {
            "model": ErrorBody,
            "description": "domain_rule (execução não concluída ou achado que não é fail), "
            "payload_expired (a retenção apagou a avaliação da execução), "
            "idempotency_conflict, jira_not_connected ou jira_reconnect_required",
        },
        **BUDGET_EXCEEDED,
    },
)
def request_proposal(
    run_id: UUID,
    mandate_id: str,
    body: CreateProposal,
    user: CurrentUser,
    ctx: Context,
    response: Response,
) -> RunAccepted:
    """Enfileira o agente para propor o novo texto do campo que falhou no Mandate. Só quem
    pediu a avaliação de origem. A proposta aparece em `GET /runs/{id}` (`proposal_id`)
    quando o run chega a `waiting`. Um achado tem uma proposta em andamento de cada vez: enquanto
    o run dela não termina, um pedido novo devolve esse run (200)."""
    needs_jira = ctx.settings.jira_access == "oauth"
    run, created = ctx.proposals.request(
        user,
        run_id,
        mandate_id,
        body.idempotency_key,
        (lambda: ctx.jira.require_usable(user.id)) if needs_jira else lambda: None,
    )
    response.status_code = 202 if created else 200
    return RunAccepted(run_id=run.id, status=run.status)


@router.get("/proposals")
def list_proposals(
    user: CurrentUser,
    ctx: Context,
    status: ProposalStatus | None = None,
    cursor: str | None = None,
    limit: Limit = 50,
) -> Page[ProposalSummary]:
    """As propostas que você pediu ou decidiu, mais recentes primeiro."""
    after = decode_cursor(cursor, tuple[datetime, UUID])
    proposals, last = ctx.proposals.list_mine(user, status, after, limit)
    found = _people(ctx, (getattr(p, field) for p in proposals for field in PEOPLE))
    return Page(
        items=[_summary(proposal, found) for proposal in proposals],
        next_cursor=encode_cursor(last) if last else None,
    )


@router.get("/proposals/{proposal_id}", responses=NOT_VISIBLE)
def get_proposal(proposal_id: UUID, user: CurrentUser, ctx: Context) -> ProposalDetail:
    return _detail(ctx, user, proposal_id)


@router.post(
    "/proposals/{proposal_id}/approve",
    responses={
        **NOT_VISIBLE,
        409: {
            "model": ErrorBody,
            "description": "payload_mismatch, proposal_expired, jira_write_scope_missing "
            "(field_update), confluence_scope_missing (page_publish) ou invalid_transition",
        },
    },
)
def approve_proposal(
    proposal_id: UUID, body: ApproveProposal, user: CurrentUser, ctx: Context
) -> ProposalDetail:
    """Aprova o payload exibido. A escrita sai depois, no worker, com o seu acesso: o PUT do
    campo no Jira, ou a página no Confluence e o comentário com o link na issue."""
    ctx.proposals.approve(user, proposal_id, body.payload_hash)
    return _detail(ctx, user, proposal_id)


@router.post(
    "/proposals/{proposal_id}/reject",
    responses={**NOT_VISIBLE, 409: {"model": ErrorBody, "description": "invalid_transition"}},
)
def reject_proposal(
    proposal_id: UUID, body: RejectProposal, user: CurrentUser, ctx: Context
) -> ProposalDetail:
    ctx.proposals.reject(user, proposal_id, body.note)
    return _detail(ctx, user, proposal_id)
