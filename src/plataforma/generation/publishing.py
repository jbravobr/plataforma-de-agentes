"""Publicação da página aprovada, com reconciliação, e o comentário com o link na issue."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Literal
from uuid import UUID

from plataforma.confluence.ports import (
    ARTIFACT_PROPERTY,
    PAYLOAD_PROPERTY,
    Confluence,
    ConfluenceError,
    ConfluenceForbiddenError,
    ConfluenceRejectedError,
    Page,
    PageConflictError,
)
from plataforma.generation.ports import CommentGoneError, IssueComments, PageLink, Workspace
from plataforma.jira.access import JiraError
from plataforma.proposals.ports import WriteForbiddenError
from plataforma.proposals.repository import Proposals
from plataforma.proposals.types import (
    PageProposal,
    Proposal,
    ProposalErrorCode,
    ProposalTransition,
)

logger = logging.getLogger(__name__)

PublishStep = Literal["published", "complete", "expired", "stale", "create", "update"]
WorkspaceFactory = Callable[[UUID], Workspace]
Ending = tuple[ProposalTransition, ProposalErrorCode | None]
ENDING_OF: dict[PublishStep, Ending] = {"expired": ("expire", None), "stale": ("stale", None)}
WRITE_ERRORS: dict[type[ConfluenceError], Ending] = {
    PageConflictError: ("stale", None),
    ConfluenceForbiddenError: ("fail", "confluence_forbidden"),
    ConfluenceRejectedError: ("fail", "confluence_rejected"),
    ConfluenceError: ("fail", "write_unconfirmed"),
}
"""Erro no meio da escrita. Sem motivo claro (5xx, rede), a escrita pode ter chegado."""
COMMENT_ERRORS: dict[type[JiraError], ProposalErrorCode] = {
    WriteForbiddenError: "jira_forbidden",
    JiraError: "jira_error",
}


def marker(artifact_id: str, nonce: str) -> str:
    """A linha que identifica o artefato e a escrita. O nonce só existe no banco até o POST:
    quem comenta na issue não forja a marca de uma escrita antes de ela acontecer."""
    return f"plataforma:{artifact_id}:{nonce}"


def _first(table: dict, exc: Exception):
    return next(table[cls] for cls in type(exc).__mro__ if cls in table)


def next_publish_step(page: Page | None, proposal: PageProposal, now: datetime) -> PublishStep:
    """Reconciliação antes de escrever. A página foi achada pela propriedade do artefato.

    - `published`: ela já tem o `payload_hash` desta proposta (retomada depois de worker
      morto): nada a escrever na página.
    - `complete`: título e corpo já são os da proposta, mas o hash ainda não foi gravado (o
      worker morreu entre a página e os anexos): só faltam anexos e hash.
    - `expired`: venceu antes de escrever.
    - `create`: não existia na proposta e continua não existindo.
    - `update`: a versão é a que a proposta leu.
    - `stale`: a página mudou (ou surgiu, ou sumiu) desde a proposta.
    """
    payload = proposal.payload
    if page is not None and page.payload_hash == proposal.payload_hash:
        return "published"
    if page is not None and (page.title, page.body) == (payload.title, payload.body):
        return "complete"
    if now >= proposal.expires_at:
        return "expired"
    if page is None:
        return "create" if payload.base_version is None else "stale"
    return "update" if page.version == payload.base_version else "stale"


def _write(
    confluence: Confluence, proposal: PageProposal, page: Page | None, step: PublishStep
) -> Page:
    """Página, depois anexos, e o hash por último: a retomada só pula a escrita quando tudo
    chegou."""
    payload = proposal.payload
    if step == "create":
        page = confluence.create(payload.space_key, payload.parent_id, payload.title, payload.body)
    elif step == "update":
        page = confluence.update(page.id, payload.title, payload.body, page.version + 1)
    if step != "update":
        confluence.set_property(page.id, ARTIFACT_PROPERTY, payload.artifact_id)
    for attachment in proposal.attachments:
        confluence.attach(page.id, attachment)
    confluence.set_property(page.id, PAYLOAD_PROPERTY, proposal.payload_hash)
    return page


def publish_comment(
    comments: IssueComments, issue_key: str, link: PageLink, previous_id: str | None
) -> str:
    """Um comentário por artefato, e só um que a plataforma criou: o de `previous_id`, que uma
    publicação anterior gravou, é editado. Sem ele, ou se ele sumiu, a marca com o nonce acha o
    que esta escrita já criou antes de o worker morrer; senão, cria. Devolve o id."""
    if previous_id is not None:
        try:
            comments.update(issue_key, previous_id, link)
            return previous_id
        except CommentGoneError:
            pass
    return comments.find(issue_key, link.marker) or comments.create(issue_key, link)


def publish_approved(
    proposals: Proposals,
    workspaces: WorkspaceFactory,
    proposal_id: UUID,
    clock: Callable[[], datetime],
) -> Proposal:
    """Publica a página aprovada com o acesso de quem aprovou, nunca o de quem pediu.

    Confere o hash do payload e dos anexos antes de tocar no Confluence. Retomada depois de
    worker morto (proposta já em `writing`) segue o mesmo caminho: a propriedade
    `plataforma.payload_hash` diz que a página já foi escrita, e a marca com o nonce da
    proposta evita um segundo comentário.
    """
    proposal, resumed = proposals.begin_write(proposal_id)
    if proposal.status != "writing":
        return proposal
    assert isinstance(proposal, PageProposal)
    payload = proposal.payload
    digests = [attachment.digest() for attachment in proposal.attachments]
    if payload.payload_hash() != proposal.approved_payload_hash or digests != payload.attachments:
        return proposals.finish(proposal_id, "fail", "payload_mismatch")
    workspace = workspaces(proposal.decided_by)
    try:
        page = workspace.confluence.find_artifact(
            payload.parent_id, payload.artifact_id, payload.title
        )
    except ConfluenceError as exc:
        logger.warning("leitura antes da publicação falhou", extra={"error": type(exc).__name__})
        code = "write_unconfirmed" if resumed else "confluence_error"
        return proposals.finish(proposal_id, "fail", code)
    step = next_publish_step(page, proposal, clock())
    if step in ENDING_OF:
        return proposals.finish(proposal_id, *ENDING_OF[step])
    if step != "published":
        try:
            page = _write(workspace.confluence, proposal, page, step)
        except ConfluenceError as exc:
            logger.warning("publicação falhou", extra={"error": type(exc).__name__})
            return proposals.finish(proposal_id, *_first(WRITE_ERRORS, exc))
    slot = proposals.comment_slot(proposal_id)
    link = PageLink(
        title=payload.title, url=page.url, marker=marker(payload.artifact_id, slot.nonce)
    )
    try:
        comment_id = publish_comment(
            workspace.comments, payload.issue_key, link, slot.previous_id
        )
    except JiraError as exc:
        logger.warning("comentário na issue falhou", extra={"error": type(exc).__name__})
        return proposals.finish(proposal_id, "fail", _first(COMMENT_ERRORS, exc), page.url)
    return proposals.finish(proposal_id, "applied", page_url=page.url, comment_id=comment_id)
