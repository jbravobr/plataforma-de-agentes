from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from plataforma.agents import AgentRegistry
from plataforma.auth import DEV_USER_HEADER, OidcVerifier, bearer_token, dev_principal
from plataforma.budget import Budget
from plataforma.builder.service import BuilderService
from plataforma.gabarito.service import GabaritoService
from plataforma.identity import Principal, User, ensure_user
from plataforma.jira.connection import JiraConnections
from plataforma.mandates.repository import Mandates
from plataforma.proposals.service import ProposalService
from plataforma.runs.service import RunService
from plataforma.settings import Settings
from plataforma.workflows.definition import WorkflowRegistry

Authenticate = Callable[[Request], Principal]


def authenticator(settings: Settings, verifier: OidcVerifier | None) -> Authenticate:
    if settings.auth_mode == "dev":
        return lambda request: dev_principal(request.headers.get(DEV_USER_HEADER))
    oidc = verifier or OidcVerifier.from_settings(settings.oidc)
    return lambda request: oidc.verify(bearer_token(request.headers.get("Authorization")))


@dataclass(frozen=True)
class AppContext:
    settings: Settings
    engine: Engine
    authenticate: Authenticate
    agents: AgentRegistry
    workflows: WorkflowRegistry
    mandates: Mandates
    gabarito: GabaritoService
    runs: RunService
    proposals: ProposalService
    jira: JiraConnections
    builder: BuilderService
    budget: Budget
    integrations: Any
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)


def context(request: Request) -> AppContext:
    return request.app.state.context


Context = Annotated[AppContext, Depends(context)]

_bearer = HTTPBearer(auto_error=False, description="Token OIDC (JWT) do provedor de identidade.")


def current_user(
    request: Request,
    ctx: Context,
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
) -> User:
    principal = ctx.authenticate(request)
    with Session(ctx.engine) as session, session.begin():
        return ensure_user(session, principal, ctx.clock())


CurrentUser = Annotated[User, Depends(current_user)]
