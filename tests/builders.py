from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from plataforma.agents import PROPOSE_UPDATE, AgentDefinition
from plataforma.config import GenerationConfig
from plataforma.db import make_engine, metadata
from plataforma.evaluation.graph import EVALUATION
from plataforma.evaluation.types import IssueSnapshot, Mandate, MandateScope
from plataforma.identity import Principal, ensure_user
from plataforma.ports import Ports

FETCHED = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
TODAY = date(2026, 11, 27)


def snapshot(
    issue_key: str = "PSR-1",
    project: str = "PSR",
    issue_type: str = "Story",
    **fields: str | None,
) -> IssueSnapshot:
    return IssueSnapshot(
        issue_key=issue_key,
        project=project,
        issue_type=issue_type,
        fields=fields,
        fetched_at=FETCHED,
    )


def mandate(
    mandate_id: str = "ARQ-014",
    *,
    fields: tuple[str, ...] = ("description",),
    severity: str = "mandatory",
    version: int = 1,
    status: str = "approved",
    projects: list[str] | None = None,
    issue_types: list[str] | None = None,
    valid_from: date = date(2026, 1, 1),
    valid_to: date | None = None,
    agents: tuple[str, ...] = ("solution_architect",),
) -> Mandate:
    return Mandate(
        id=mandate_id,
        version=version,
        title=f"título {mandate_id}",
        text=f"texto {mandate_id}",
        severity=severity,
        scope=MandateScope(projects=projects, issue_types=issue_types),
        fields=list(fields),
        agents=list(agents),
        status=status,
        valid_from=valid_from,
        valid_to=valid_to,
        source="teste",
        owner="arquitetura",
    )


def sqlite_engine(path: Path) -> Engine:
    """Schema por create_all, rápido; test_migrations prova que é o mesmo das migrações."""
    engine = make_engine(f"sqlite:///{path.as_posix()}")
    metadata().create_all(engine)
    return engine


def user_id(engine: Engine, subject: str) -> UUID:
    with Session(engine) as session, session.begin():
        principal = Principal(subject=subject, display_name=subject)
        return ensure_user(session, principal, FETCHED).id


def as_user(subject: str) -> dict[str, str]:
    """Header do modo dev: a API trata a requisição como dessa pessoa."""
    return {"X-Dev-User": subject}


def _unused(*_args, **_kwargs):
    raise AssertionError("porta que o teste não monta")


def ports(**given) -> Ports:
    """Portas de teste: só as dadas; as outras falham se alguém as usa."""
    defaults = {
        "sources": _unused,
        "workspaces": _unused,
        "writers": _unused,
        "evaluators": {},
        "generators": {},
        "proposer": None,
        "catalog": None,
        "proposals": None,
        "runs": _unused,
        "config": GenerationConfig(),
        "clock": lambda: datetime(2026, 11, 27, 12, tzinfo=UTC),
        "render": _unused,
    }
    return Ports(**(defaults | given))


def evaluation_agent(
    agent_id: str, *, proposals: bool = True, role: str = "Você avalia.", model=None
) -> AgentDefinition:
    """Agente de avaliação com o workflow dos agentes de avaliação de agents/."""
    skills = [*EVALUATION.nodes.values(), *([PROPOSE_UPDATE] if proposals else [])]
    return AgentDefinition.model_validate(
        {
            "agent": {"id": agent_id, "version": "1.0.0", "name": agent_id, "description": "teste"},
            "model": model or {},
            "permissions": {"skills": skills},
            "prompt": {"role": role},
            "workflow": EVALUATION.model_dump(),
        }
    )
