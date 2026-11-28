"""OAuth 2.0 (3LO) da Atlassian: URL de autorização, `state`, troca e refresh de token, site
do Jira e cifra do refresh token. Sem banco: quem guarda a conexão é `JiraConnections`."""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, Field, SecretStr, ValidationError

from plataforma.domain import Frozen
from plataforma.jira.access import JiraError
from plataforma.settings import AtlassianSettings

AUTHORIZE_URL = "https://auth.atlassian.com/authorize"
TOKEN_URL = "https://auth.atlassian.com/oauth/token"
RESOURCES_URL = "https://api.atlassian.com/oauth/token/accessible-resources"
JIRA_API_URL = "https://api.atlassian.com/ex/jira/{cloud_id}"
CONFLUENCE_API_URL = "https://api.atlassian.com/ex/confluence/{cloud_id}"
READ_SCOPE = "read:jira-work"
WRITE_SCOPE = "write:jira-work"
CONFLUENCE_READ_SCOPES = (
    "read:confluence-content.all",
    "read:confluence-props",
    "search:confluence",
)
"""Clássicos: a busca CQL (v1 content/search) com corpo, versão e propriedades expandidos."""
ATTACHMENT_SCOPE = "write:confluence-file"
"""Clássico: anexo pela v1 (PUT content/{id}/child/attachment)."""
PAGE_SCOPES = ("read:page:confluence", "write:page:confluence")
"""Granulares: criar e atualizar página e gravar propriedade só existem na v2, e a v2 não
aceita escopo clássico."""
SCOPES = " ".join(
    (
        READ_SCOPE,
        WRITE_SCOPE,
        *CONFLUENCE_READ_SCOPES,
        ATTACHMENT_SCOPE,
        *PAGE_SCOPES,
        "offline_access",
    )
)
PUBLISH_SCOPES = frozenset((WRITE_SCOPE, ATTACHMENT_SCOPE, *PAGE_SCOPES))
"""Publicar a página e comentar o link na issue."""
STATE_TTL = timedelta(minutes=10)
STATE_AUDIENCE = "plataforma:jira-oauth-state"


class InvalidStateError(Exception):
    """`state` com assinatura errada, vencido, já usado ou de pessoa que não existe."""


class GrantRejectedError(JiraError):
    """A concessão gravada não serve mais: a Atlassian respondeu invalid_grant, ou
    PLATAFORMA_SECRET_KEY mudou e não decifra o refresh token. Só uma nova autorização
    resolve."""


class SiteNotAllowedError(JiraError):
    """A pessoa não autorizou o site Jira da organização (ou autorizou mais de um)."""


class OAuthState(Frozen):
    subject: str
    nonce: str
    expires_at: datetime


class TokenGrant(Frozen):
    """`scopes`: os do campo `scope` da resposta, quando a Atlassian o manda."""

    access_token: SecretStr
    refresh_token: SecretStr
    expires_at: datetime
    scopes: list[str] | None = None


class JiraSite(Frozen):
    """O site Jira da conexão e os escopos que a pessoa concedeu nele."""

    cloud_id: str
    scopes: list[str]


class _TokenResponse(BaseModel):
    access_token: SecretStr
    refresh_token: SecretStr | None = None
    expires_in: int = Field(gt=0)
    scope: str | None = None


class _Resource(BaseModel):
    id: str
    scopes: list[str] = []


class ConnectionKeys:
    """Chaves derivadas de PLATAFORMA_SECRET_KEY: Fernet para o refresh token e HMAC para o
    `state`. Uma chave por uso, para que um valor de um nunca valha no outro."""

    def __init__(self, secret_key: SecretStr):
        raw = secret_key.get_secret_value().encode("ascii")
        self._fernet = Fernet(raw)
        self._state_key = hmac.new(raw, b"jira-oauth-state", hashlib.sha256).digest()

    def encrypt(self, token: SecretStr) -> str:
        return self._fernet.encrypt(token.get_secret_value().encode("utf-8")).decode("ascii")

    def decrypt(self, cipher: str) -> SecretStr:
        try:
            return SecretStr(self._fernet.decrypt(cipher.encode("ascii")).decode("utf-8"))
        except InvalidToken:
            raise GrantRejectedError(
                "PLATAFORMA_SECRET_KEY não decifra o refresh token gravado; a chave mudou?"
            ) from None

    def sign_state(self, subject: str, now: datetime) -> str:
        claims = {
            "sub": subject,
            "nonce": secrets.token_urlsafe(16),
            "exp": int((now + STATE_TTL).timestamp()),
            "aud": STATE_AUDIENCE,
        }
        return jwt.encode(claims, self._state_key, algorithm="HS256")

    def read_state(self, token: str, now: datetime) -> OAuthState:
        try:
            claims = jwt.decode(
                token,
                self._state_key,
                algorithms=["HS256"],
                audience=STATE_AUDIENCE,
                options={"require": ["sub", "nonce", "exp", "aud"], "verify_exp": False},
            )
        except jwt.PyJWTError:
            raise InvalidStateError("state com assinatura inválida") from None
        state = OAuthState(
            subject=claims["sub"],
            nonce=claims["nonce"],
            expires_at=datetime.fromtimestamp(claims["exp"], UTC),
        )
        if state.expires_at <= now:
            raise InvalidStateError("state vencido")
        return state


def choose_site(sites: list[str], configured: str | None) -> str:
    """O cloudid da conexão: o de JIRA_CLOUD_ID, se a pessoa tem acesso a ele; sem config,
    o único site Jira que a pessoa autorizou."""
    if configured is not None:
        if configured in sites:
            return configured
        raise SiteNotAllowedError("o site Jira da organização não está entre os autorizados")
    if len(sites) == 1:
        return sites[0]
    raise SiteNotAllowedError(f"autorize um único site Jira; vieram {len(sites)}")


def _oauth_error(response: httpx.Response) -> Any:
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("error") if isinstance(body, dict) else None


class AtlassianOAuth:
    """Fala com auth.atlassian.com e api.atlassian.com em nome do app OAuth da plataforma."""

    def __init__(
        self,
        app: AtlassianSettings,
        cloud_id: str | None,
        transport: httpx.BaseTransport | None = None,
    ):
        self._app = app
        self._cloud_id = cloud_id
        self._transport = transport

    def authorization_url(self, state: str) -> str:
        params = {
            "audience": "api.atlassian.com",
            "client_id": self._app.client_id,
            "scope": SCOPES,
            "redirect_uri": self._app.redirect_uri,
            "state": state,
            "response_type": "code",
            "prompt": "consent",
        }
        return f"{AUTHORIZE_URL}?{urlencode(params, quote_via=quote)}"

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            with httpx.Client(timeout=30.0, transport=self._transport) as http:
                return http.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise JiraError(f"a Atlassian não respondeu ({type(exc).__name__})") from None

    def _grant(self, body: dict[str, str], now: datetime, previous: SecretStr | None) -> TokenGrant:
        credentials = {
            "client_id": self._app.client_id,
            "client_secret": self._app.client_secret.get_secret_value(),
        }
        response = self._send("POST", TOKEN_URL, json={**credentials, **body})
        if response.is_error:
            if _oauth_error(response) == "invalid_grant":
                raise GrantRejectedError("a Atlassian recusou a concessão; autorize de novo")
            raise JiraError(f"a Atlassian respondeu {response.status_code} ao pedido de token")
        try:
            data = _TokenResponse.model_validate_json(response.content)
        except ValidationError:
            raise JiraError("a Atlassian devolveu o token num formato inesperado") from None
        refresh_token = data.refresh_token or previous
        if refresh_token is None:
            raise JiraError("a Atlassian não devolveu refresh token; falta o escopo offline_access")
        return TokenGrant(
            access_token=data.access_token,
            refresh_token=refresh_token,
            expires_at=now + timedelta(seconds=data.expires_in),
            scopes=data.scope.split() if data.scope is not None else None,
        )

    def exchange(self, code: str, now: datetime) -> TokenGrant:
        body = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._app.redirect_uri,
        }
        return self._grant(body, now, previous=None)

    def refresh(self, refresh_token: SecretStr, now: datetime) -> TokenGrant:
        """Rotação: a resposta traz um refresh token novo e o usado deixa de valer."""
        body = {"grant_type": "refresh_token", "refresh_token": refresh_token.get_secret_value()}
        return self._grant(body, now, previous=refresh_token)

    def jira_site(self, access_token: SecretStr) -> JiraSite:
        """Conectar exige só leitura do Jira no site; escrita e Confluence ficam visíveis nos
        escopos devolvidos. O mesmo cloudid pode vir em mais de uma entrada (uma por
        produto): os escopos de todas se somam."""
        response = self._send(
            "GET",
            RESOURCES_URL,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token.get_secret_value()}",
            },
        )
        if response.is_error:
            raise JiraError(f"a Atlassian respondeu {response.status_code} ao listar os sites")
        try:
            resources = [_Resource.model_validate(item) for item in response.json()]
        except (ValueError, TypeError, ValidationError):
            raise JiraError("a Atlassian devolveu os sites num formato inesperado") from None
        readable = [item.id for item in resources if READ_SCOPE in item.scopes]
        cloud_id = choose_site(list(dict.fromkeys(readable)), self._cloud_id)
        granted = {scope for item in resources if item.id == cloud_id for scope in item.scopes}
        return JiraSite(cloud_id=cloud_id, scopes=sorted(granted))

    def jira_client(
        self,
        cloud_id: str,
        access_token: SecretStr,
        on_response: Callable[[httpx.Response], None],
    ) -> httpx.Client:
        return httpx.Client(
            base_url=JIRA_API_URL.format(cloud_id=quote(cloud_id, safe="")),
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token.get_secret_value()}",
            },
            timeout=30.0,
            transport=self._transport,
            event_hooks={"response": [on_response]},
        )

    def confluence_client(self, cloud_id: str, access_token: SecretStr) -> httpx.Client:
        """O Confluence do mesmo site, pelo gateway; os caminhos começam em `/wiki`."""
        return httpx.Client(
            base_url=CONFLUENCE_API_URL.format(cloud_id=quote(cloud_id, safe="")),
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token.get_secret_value()}",
            },
            timeout=30.0,
            transport=self._transport,
        )
