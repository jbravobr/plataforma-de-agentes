"""Contrato das rotas de conexão OAuth 3LO com o Jira. Stub: respondem 501 até a unidade 2B."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from plataforma.api.deps import CurrentUser
from plataforma.api.errors import ApiError, ErrorBody

router = APIRouter(prefix="/jira", tags=["jira"])

NOT_YET = {501: {"model": ErrorBody, "description": "Ainda não implementado (unidade 2B)."}}


def _not_implemented() -> ApiError:
    return ApiError(501, "not_implemented", "conexão com o Jira por OAuth chega na unidade 2B")


class JiraConnectStart(BaseModel):
    authorization_url: str


class JiraConnectionStatus(BaseModel):
    status: Literal["not_connected", "connected", "needs_reconnect"]
    account_id: str | None
    cloud_id: str | None
    updated_at: datetime | None


@router.get("/connect", responses=NOT_YET)
def connect(_user: CurrentUser) -> JiraConnectStart:
    """Começa o OAuth 3LO. Devolve a URL de autorização da Atlassian (com `state` assinado e
    PKCE) em JSON, e o navegador navega até ela: o token da API fica em memória e não
    acompanha uma navegação de página inteira."""
    raise _not_implemented()


@router.get("/callback", status_code=302, responses=NOT_YET)
def callback(code: str, state: str) -> None:
    """Retorno da Atlassian. Sem token: a pessoa vem do `state` assinado. Redireciona para a
    web com o resultado."""
    raise _not_implemented()


@router.get("/connection", responses=NOT_YET)
def connection(_user: CurrentUser) -> JiraConnectionStatus:
    raise _not_implemented()


@router.delete("/connection", status_code=204, responses=NOT_YET)
def disconnect(_user: CurrentUser) -> None:
    raise _not_implemented()
