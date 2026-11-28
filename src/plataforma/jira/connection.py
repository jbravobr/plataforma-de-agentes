import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

import httpx
from pydantic import SecretStr
from sqlalchemy import JSON, Engine, ForeignKey, String, Text, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.domain import Frozen
from plataforma.identity import UserRow
from plataforma.jira.access import (
    JiraError,
    JiraNotConnectedError,
    JiraReconnectRequiredError,
    Sleep,
    can_read_issue,
)
from plataforma.jira.oauth import (
    PUBLISH_SCOPES,
    WRITE_SCOPE,
    AtlassianOAuth,
    ConnectionKeys,
    GrantRejectedError,
    InvalidStateError,
    OAuthState,
    SiteNotAllowedError,
)

ConnectionStatus = Literal["connected", "needs_reconnect"]
CallbackError = Literal[
    "invalid_state", "access_denied", "jira_site_not_allowed", "jira_oauth_failed"
]
EXPIRY_MARGIN = timedelta(minutes=1)


class JiraConnectionRow(Base):
    """Conexão OAuth 3LO de uma pessoa com o Jira; o refresh token fica só cifrado."""

    __tablename__ = "jira_connections"
    user_id: Mapped[UUID] = mapped_column(ForeignKey(UserRow.id), primary_key=True)
    account_id: Mapped[str | None] = mapped_column(String(128))
    cloud_id: Mapped[str] = mapped_column(String(64))
    refresh_token_cipher: Mapped[str] = mapped_column(Text)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    status: Mapped[str] = mapped_column(String(20))
    scopes: Mapped[list[str]] = mapped_column(JSON, server_default=text("'[]'"))
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime())


class JiraOAuthNonceRow(Base):
    """Nonce de `state` já usado no callback. Some depois que o `state` vence."""

    __tablename__ = "jira_oauth_nonces"
    nonce: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


class JiraConnection(Frozen):
    """`scopes` são os escopos que a Atlassian concedeu no site; conexão antiga vem vazia."""

    user_id: UUID
    account_id: str | None
    cloud_id: str
    status: ConnectionStatus
    scopes: list[str] = []
    updated_at: datetime

    @property
    def can_write(self) -> bool:
        return WRITE_SCOPE in self.scopes

    @property
    def can_publish(self) -> bool:
        """Publicar página no Confluence e comentar o link na issue."""
        return set(self.scopes) >= PUBLISH_SCOPES


class AccessToken(Frozen):
    value: SecretStr
    cloud_id: str
    expires_at: datetime


class OAuthNotConfiguredError(Exception):
    """O servidor não tem o app OAuth da Atlassian configurado."""


class AccessDeniedError(Exception):
    """A pessoa recusou o consentimento na tela da Atlassian."""


CALLBACK_ERRORS: dict[type[Exception], CallbackError] = {
    InvalidStateError: "invalid_state",
    AccessDeniedError: "access_denied",
    SiteNotAllowedError: "jira_site_not_allowed",
    JiraError: "jira_oauth_failed",
}


def callback_error(exc: Exception) -> CallbackError:
    return next(CALLBACK_ERRORS[cls] for cls in type(exc).__mro__ if cls in CALLBACK_ERRORS)


def _ensure_usable(status: str | None) -> None:
    if status is None:
        raise JiraNotConnectedError("conecte sua conta do Jira")
    if status == "needs_reconnect":
        raise JiraReconnectRequiredError("reconecte sua conta do Jira")


class JiraConnections:
    """Conexões OAuth 3LO de cada pessoa com o Jira.

    O refresh token existe só cifrado no banco, e o access token só em memória, dentro de
    `UserOAuthAccess`. Cada refresh grava o refresh token novo (rotação) na transação que
    trava a linha da conexão, então dois workers da mesma pessoa nunca usam o mesmo token.
    """

    def __init__(
        self,
        engine: Engine,
        clock: Callable[[], datetime],
        oauth: AtlassianOAuth | None = None,
        keys: ConnectionKeys | None = None,
        sleep: Sleep = time.sleep,
    ):
        self._engine = engine
        self.clock = clock
        self.sleep = sleep
        self._oauth = oauth
        self._keys = keys

    def _app(self) -> tuple[AtlassianOAuth, ConnectionKeys]:
        if self._oauth is None or self._keys is None:
            raise OAuthNotConfiguredError("o app OAuth da Atlassian não está configurado")
        return self._oauth, self._keys

    # -- leitura -----------------------------------------------------------

    def get(self, user_id: UUID) -> JiraConnection | None:
        with Session(self._engine) as session:
            row = session.get(JiraConnectionRow, user_id)
            return JiraConnection.model_validate(row, from_attributes=True) if row else None

    def require_usable(self, user_id: UUID) -> None:
        connection = self.get(user_id)
        _ensure_usable(connection.status if connection else None)

    # -- conectar e desconectar --------------------------------------------

    def start(self, subject: str) -> str:
        oauth, keys = self._app()
        return oauth.authorization_url(keys.sign_state(subject, self.clock()))

    def _consume(self, state: OAuthState, now: datetime) -> UUID:
        """O `state` vale uma vez: o nonce entra na tabela ou o callback é recusado."""
        with Session(self._engine) as session, session.begin():
            session.execute(delete(JiraOAuthNonceRow).where(JiraOAuthNonceRow.expires_at < now))
            fresh = session.scalar(
                insert(JiraOAuthNonceRow)
                .values(nonce=state.nonce, expires_at=state.expires_at)
                .on_conflict_do_nothing(index_elements=["nonce"])
                .returning(JiraOAuthNonceRow.nonce)
            )
            user_id = session.scalar(select(UserRow.id).where(UserRow.subject == state.subject))
        if fresh is None:
            raise InvalidStateError("state já usado")
        if user_id is None:
            raise InvalidStateError("state de uma pessoa que não existe")
        return user_id

    def complete(
        self, subject: str, state: str, code: str | None, error: str | None
    ) -> JiraConnection:
        """Volta da Atlassian, mandada pela pessoa logada. O `state` precisa ser dela: o de
        outra pessoa é recusado antes de gastar o nonce e de trocar o code, senão quem abrisse
        o link de conexão de outra pessoa gravaria o próprio Jira na conta dela. Depois troca
        o code por tokens, escolhe o site e grava a conexão. O access token da troca é
        descartado aqui."""
        oauth, keys = self._app()
        now = self.clock()
        claims = keys.read_state(state, now)
        if claims.subject != subject:
            raise InvalidStateError("state de outra pessoa")
        user_id = self._consume(claims, now)
        if error is not None:
            raise AccessDeniedError("a pessoa recusou o acesso ao Jira")
        if not code:
            raise JiraError("a Atlassian voltou sem code")
        grant = oauth.exchange(code, now)
        site = oauth.jira_site(grant.access_token)
        connection = JiraConnection(
            user_id=user_id,
            account_id=None,
            cloud_id=site.cloud_id,
            status="connected",
            scopes=site.scopes,
            updated_at=now,
        )
        values = {
            **connection.model_dump(),
            "refresh_token_cipher": keys.encrypt(grant.refresh_token),
            "access_token_expires_at": grant.expires_at,
        }
        upsert = insert(JiraConnectionRow).values(**values)
        upsert = upsert.on_conflict_do_update(
            index_elements=["user_id"],
            set_={name: upsert.excluded[name] for name in values if name != "user_id"},
        )
        with Session(self._engine) as session, session.begin():
            session.execute(upsert)
        return connection

    def delete(self, user_id: UUID) -> None:
        """Apaga a conexão e, com ela, o refresh token."""
        with Session(self._engine) as session, session.begin():
            session.execute(delete(JiraConnectionRow).where(JiraConnectionRow.user_id == user_id))

    # -- uso pelo worker ---------------------------------------------------

    def access_token(self, user_id: UUID) -> AccessToken:
        """Troca o refresh token por um access token e grava o refresh token novo, com a linha
        travada do começo ao fim. invalid_grant, ou um refresh token que a chave da plataforma
        não decifra mais, marca a conexão como needs_reconnect. Os escopos que vierem na
        resposta substituem os gravados; sem eles, ficam os de antes."""
        oauth, keys = self._app()
        with Session(self._engine) as session, session.begin():
            row = session.scalar(
                select(JiraConnectionRow)
                .where(JiraConnectionRow.user_id == user_id)
                .with_for_update()
            )
            _ensure_usable(row.status if row else None)
            now = self.clock()
            row.updated_at = now
            try:
                grant = oauth.refresh(keys.decrypt(row.refresh_token_cipher), now)
            except GrantRejectedError:
                row.status = "needs_reconnect"
                grant = None
            else:
                row.refresh_token_cipher = keys.encrypt(grant.refresh_token)
                row.access_token_expires_at = grant.expires_at
                row.scopes = grant.scopes if grant.scopes is not None else row.scopes
            cloud_id = row.cloud_id
        if grant is None:
            raise JiraReconnectRequiredError("a concessão do Jira não vale mais; reconecte")
        return AccessToken(value=grant.access_token, cloud_id=cloud_id, expires_at=grant.expires_at)

    def mark_needs_reconnect(self, user_id: UUID) -> None:
        with Session(self._engine) as session, session.begin():
            session.execute(
                update(JiraConnectionRow)
                .where(JiraConnectionRow.user_id == user_id)
                .values(status="needs_reconnect", updated_at=self.clock())
            )

    def jira_client(
        self, token: AccessToken, on_response: Callable[[httpx.Response], None]
    ) -> httpx.Client:
        oauth, _ = self._app()
        return oauth.jira_client(token.cloud_id, token.value, on_response)

    def confluence_client(self, token: AccessToken) -> httpx.Client:
        oauth, _ = self._app()
        return oauth.confluence_client(token.cloud_id, token.value)

    def access_for(self, user_id: UUID) -> "UserOAuthAccess":
        return UserOAuthAccess(self, user_id)


class UserOAuthAccess:
    """`JiraAccess` de uma pessoa, com o token dela. O access token vive só nesta instância e
    é renovado quando vence. Um 401 do Jira marca a conexão para reconectar."""

    def __init__(self, connections: JiraConnections, user_id: UUID):
        self._connections = connections
        self._user_id = user_id
        self._token: AccessToken | None = None
        self.sleep = connections.sleep

    def _current(self) -> AccessToken:
        now = self._connections.clock()
        if self._token is None or self._token.expires_at - EXPIRY_MARGIN <= now:
            self._token = self._connections.access_token(self._user_id)
        return self._token

    def _reject_unauthorized(self, response: httpx.Response) -> None:
        if response.status_code == 401:
            self._connections.mark_needs_reconnect(self._user_id)
            raise JiraReconnectRequiredError("o Jira recusou o token; reconecte sua conta")

    def client(self) -> httpx.Client:
        return self._connections.jira_client(self._current(), self._reject_unauthorized)

    def confluence_client(self) -> httpx.Client:
        """O Confluence com o mesmo token. Um 401 ali pode ser só escopo que falta, então não
        marca a conexão para reconectar."""
        return self._connections.confluence_client(self._current())

    def can_read(self, issue_key: str) -> bool:
        with self.client() as http:
            return can_read_issue(http, issue_key, self.sleep)
