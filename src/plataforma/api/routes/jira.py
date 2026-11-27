"""Conexão de cada pessoa com o Jira por OAuth 2.0 (3LO) da Atlassian."""

import logging
from datetime import datetime
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import ApiError, ErrorBody
from plataforma.domain import Frozen
from plataforma.jira.connection import CALLBACK_ERRORS, CallbackError, callback_error
from plataforma.mandates.types import KnownField

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jira", tags=["jira"])

WEB_RETURN = "/jira/retorno"
NOT_CONFIGURED = {
    503: {"model": ErrorBody, "description": "jira_oauth_not_configured: sem app OAuth."}
}
CALLBACK_REFUSAL: dict[CallbackError, tuple[int, str]] = {
    "invalid_state": (403, "o pedido de conexão venceu, já foi usado ou é de outra pessoa"),
    "access_denied": (403, "a pessoa recusou o acesso na Atlassian"),
    "jira_site_not_allowed": (403, "a conta não tem acesso ao site do Jira da organização"),
    "jira_oauth_failed": (502, "a Atlassian recusou a troca do code ou não respondeu"),
}


class JiraCallbackErrorBody(ErrorBody):
    code: CallbackError


class JiraCallback(Frozen):
    """O que a Atlassian mandou para `GET /jira/callback`: `code`, ou `error` quando a pessoa
    recusou o consentimento."""

    state: str
    code: str | None = None
    error: str | None = None


class JiraConnectStart(BaseModel):
    authorization_url: str


class JiraConnectionStatus(BaseModel):
    """`can_write`: a conexão tem o escopo write:jira-work, que aprovar uma proposta de campo
    exige. `can_publish`: tem os escopos de publicar no Confluence e comentar o link na
    issue, que aprovar uma proposta de página exige."""

    status: Literal["not_connected", "connected", "needs_reconnect"]
    account_id: str | None
    cloud_id: str | None
    can_write: bool
    can_publish: bool
    updated_at: datetime | None


NOT_CONNECTED = JiraConnectionStatus(
    status="not_connected",
    account_id=None,
    cloud_id=None,
    can_write=False,
    can_publish=False,
    updated_at=None,
)


@router.get("/connect", responses=NOT_CONFIGURED)
def connect(user: CurrentUser, ctx: Context) -> JiraConnectStart:
    """Começa o OAuth 3LO. Devolve em JSON a URL de autorização da Atlassian, com `state`
    assinado, de uso único e válido por 10 minutos. O navegador navega até ela: o token da
    API fica em memória e não acompanha uma navegação de página inteira."""
    return JiraConnectStart(authorization_url=ctx.jira.start(user.subject))


@router.get("/callback", status_code=302, response_class=RedirectResponse)
def atlassian_return(
    *, code: str | None = None, state: str, error: str | None = None
) -> RedirectResponse:
    """Volta da Atlassian (o redirect_uri do app). Não grava nada: o navegador chega aqui sem
    o token da API, então nada prova quem está voltando. Só repassa `code`, `state` e
    `error` para a página `/jira/retorno` da web, que os manda em `POST /jira/callback`."""
    sent = {"code": code, "state": state, "error": error}
    query = urlencode({name: value for name, value in sent.items() if value is not None})
    return RedirectResponse(f"{WEB_RETURN}?{query}", status_code=302)


@router.post(
    "/callback",
    responses={
        403: {
            "model": JiraCallbackErrorBody,
            "description": "invalid_state, access_denied ou jira_site_not_allowed",
        },
        502: {"model": JiraCallbackErrorBody, "description": "jira_oauth_failed"},
        **NOT_CONFIGURED,
    },
)
def callback(body: JiraCallback, user: CurrentUser, ctx: Context) -> JiraConnectionStatus:
    """Conclui a conexão com o token de quem está logado. O `state` precisa ser dessa pessoa
    (403 `invalid_state` se for de outra, vencido, adulterado ou já usado). Só então o code
    vira tokens."""
    try:
        connection = ctx.jira.complete(user.subject, body.state, body.code, body.error)
    except tuple(CALLBACK_ERRORS) as exc:
        code = callback_error(exc)
        logger.warning("conexão com o Jira recusada", extra={"error_code": code})
        status, message = CALLBACK_REFUSAL[code]
        raise ApiError(status, code, message) from exc
    logger.info("Jira conectado", extra={"result": "connected"})
    return JiraConnectionStatus.model_validate(connection, from_attributes=True)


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


@router.get("/fields")
def logical_fields(_user: CurrentUser, ctx: Context) -> list[KnownField]:
    """Os campos lógicos de config/jira_fields.toml e os projetos que mapeiam cada um: os que
    uma regra pode citar em `fields` para o submit aceitar."""
    return ctx.mandates.known_fields()
