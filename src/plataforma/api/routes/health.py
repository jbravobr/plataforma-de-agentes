from collections.abc import Mapping
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from plataforma.api.deps import Context
from plataforma.config import PlatformConfig
from plataforma.jira.access import ApiTokenAccess
from plataforma.modelo.escolha import provedor_configurado
from plataforma.settings import EvaluatorMode, JiraAccessMode, Settings

router = APIRouter(prefix="/health", tags=["saúde"])

Configured = Literal["configured", "not_configured"]


class Integrations(BaseModel):
    """Só lê a configuração; não chama LiteLLM nem Jira."""

    evaluator: EvaluatorMode
    llm: Configured
    jira_access: JiraAccessMode
    jira: Configured
    budget: Literal["provisional", "measured"] = Field(
        description="provisional enquanto os tetos e os preços de [budget] e [prices] não vêm "
        "da medição da fase 1B."
    )


def integrations(
    settings: Settings, env: Mapping[str, str], config: PlatformConfig
) -> Integrations:
    def present(*names: str) -> Configured:
        filled = all(env.get(name, "").strip() for name in names)
        return "configured" if filled else "not_configured"

    jira: dict[JiraAccessMode, Configured] = {
        "snapshot": "configured",
        "api_token": present(*ApiTokenAccess.ENV),
        "oauth": "configured" if settings.atlassian else "not_configured",
    }
    return Integrations(
        evaluator=settings.evaluator,
        llm="configured" if provedor_configurado(env) else "not_configured",
        jira_access=settings.jira_access,
        jira=jira[settings.jira_access],
        budget="provisional" if config.budget.provisional else "measured",
    )


class Liveness(BaseModel):
    status: Literal["ok"]


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["ok", "unavailable"]
    integrations: Integrations


@router.get("/live")
def live() -> Liveness:
    return Liveness(status="ok")


@router.get("/ready", responses={503: {"model": Readiness, "description": "Banco indisponível"}})
def ready(ctx: Context, response: Response) -> Readiness:
    try:
        with ctx.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database = "ok"
    except SQLAlchemyError:
        database = "unavailable"
    response.status_code = 200 if database == "ok" else 503
    return Readiness(
        status="ready" if database == "ok" else "not_ready",
        database=database,
        integrations=ctx.integrations,
    )
