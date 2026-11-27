"""Conexão de cada pessoa com o Jira por OAuth 2.0 (3LO) da Atlassian."""

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import ErrorBody
from plataforma.jira.connection import CALLBACK_ERRORS, callback_error

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jira", tags=["jira"])

WEB_PAGE = "/jira"
NOT_CONFIGURED = {
    503: {"model": ErrorBody, "description": "jira_oauth_not_configured: sem app OAuth."}
}


class JiraConnectStart(BaseModel):
    authorization_url: str


class JiraConnectionStatus(BaseModel):
    status: Literal["not_connected", "connected", "needs_reconnect"]
    account_id: str | None
    cloud_id: str | None
    updated_at: datetime | None


NOT_CONNECTED = JiraConnectionStatus(
    status="not_connected", account_id=None, cloud_id=None, updated_at=None
)


@router.get("/connect", responses=NOT_CONFIGURED)
def connect(user: CurrentUser, ctx: Context) -> JiraConnectStart:
    """Começa o OAuth 3LO. Devolve em JSON a URL de autorização da Atlassian, com `state`
    assinado, de uso único e válido por 10 minutos. O navegador navega até ela: o token da
    API fica em memória e não acompanha uma navegação de página inteira."""
    return JiraConnectStart(authorization_url=ctx.jira.start(user.subject))


@router.get(
    "/callback",
    status_code=302,
    response_class=RedirectResponse,
    responses=NOT_CONFIGURED,
)
def callback(
    ctx: Context, *, code: str | None = None, state: str, error: str | None = None
) -> RedirectResponse:
    """Retorno da Atlassian. Sem token: a pessoa vem do `state` assinado. Redireciona para
    `/jira?status=connected` ou para `/jira?error=<código>` na mesma origem. Códigos:
    `invalid_state` (state adulterado, vencido ou já usado), `access_denied` (a pessoa
    recusou), `jira_site_not_allowed` (sem acesso ao site da organização) e
    `jira_oauth_failed` (a Atlassian recusou a troca ou não respondeu)."""
    try:
        ctx.jira.complete(state, code, error)
    except tuple(CALLBACK_ERRORS) as exc:
        code_ = callback_error(exc)
        logger.warning("conexão com o Jira recusada", extra={"error_code": code_})
        return RedirectResponse(f"{WEB_PAGE}?error={code_}", status_code=302)
    logger.info("Jira conectado", extra={"result": "connected"})
    return RedirectResponse(f"{WEB_PAGE}?status=connected", status_code=302)


@router.get("/connection")
def connection(user: CurrentUser, ctx: Context) -> JiraConnectionStatus:
    found = ctx.jira.get(user.id)
    if found is None:
        return NOT_CONNECTED
    return JiraConnectionStatus.model_validate(found, from_attributes=True)


@router.delete("/connection", status_code=204)
def disconnect(user: CurrentUser, ctx: Context) -> None:
    """Apaga a conexão e o refresh token. Responde 204 também sem conexão."""
    ctx.jira.delete(user.id)
