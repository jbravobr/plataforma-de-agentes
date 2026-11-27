"""Raiz de composição: monta avaliador, fontes de issue, fila e worker a partir da config."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
from sqlalchemy import Engine

from plataforma.config import PlatformConfig
from plataforma.db import make_engine, sqlalchemy_url, upgrade
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.llm import build_llm_evaluator
from plataforma.evaluation.mandates import load_mandates
from plataforma.evaluation.ports import Evaluator, IssueSource, SnapshotIssueSource
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.jira.access import ApiTokenAccess, JiraClient
from plataforma.jira.connection import JiraConnections
from plataforma.jira.fields import FieldLayer, load_fields_config, resolve_fields
from plataforma.jira.oauth import AtlassianOAuth, ConnectionKeys
from plataforma.jira.snapshots import load_snapshot_dir
from plataforma.jira.source import JiraIssueSource, UserJiraIssueSource
from plataforma.runs.checkpoint import checkpointer, setup_checkpointer
from plataforma.runs.queue import RunQueue
from plataforma.runs.worker import AgentRunner, SourceFactory, SuiteEvalRunner, Worker
from plataforma.settings import JiraAccessMode, Settings

Env = Mapping[str, str]


def clock() -> datetime:
    return datetime.now(UTC)


def migrate(database_url: str) -> None:
    """Schema da plataforma (Alembic) e, no Postgres, tabelas do checkpointer do LangGraph."""
    upgrade(database_url)
    if sqlalchemy_url(database_url).get_backend_name() == "postgresql":
        setup_checkpointer(database_url)


def build_evaluator(config: PlatformConfig, fake: bool, env: Env) -> Evaluator:
    return HeuristicEvaluator() if fake else build_llm_evaluator(config, env)


def jira_api_token_source(config: PlatformConfig, env: Env) -> IssueSource:
    jira = JiraClient(ApiTokenAccess.from_env(env))
    layers = resolve_fields(load_fields_config(config.paths.jira_fields), jira.list_fields())
    return JiraIssueSource(jira, layers, clock=clock)


def jira_connections(
    settings: Settings, engine: Engine, transport: httpx.BaseTransport | None = None
) -> JiraConnections:
    """Conexões OAuth do Jira. Sem o app da Atlassian, só leem e apagam (modos locais)."""
    if settings.atlassian is None or settings.secret_key is None:
        return JiraConnections(engine, clock)
    oauth = AtlassianOAuth(settings.atlassian, settings.jira_cloud_id, transport)
    return JiraConnections(engine, clock, oauth, ConnectionKeys(settings.secret_key))


def _shared(source: IssueSource) -> SourceFactory:
    return lambda _user_id: source


def _per_user(connections: JiraConnections, fields: list[FieldLayer]) -> SourceFactory:
    def source(user_id: UUID) -> IssueSource:
        return UserJiraIssueSource(connections.access_for(user_id), fields, clock)

    return source


SourceBuilder = Callable[[Settings, PlatformConfig, Env, JiraConnections], SourceFactory]
SOURCES: dict[JiraAccessMode, SourceBuilder] = {
    "snapshot": lambda settings, _config, _env, _jira: _shared(
        SnapshotIssueSource(load_snapshot_dir(settings.snapshot_dir))
    ),
    "api_token": lambda _settings, config, env, _jira: _shared(jira_api_token_source(config, env)),
    "oauth": lambda _settings, config, _env, jira: _per_user(
        jira, load_fields_config(config.paths.jira_fields)
    ),
}


def run_queue(settings: Settings, engine) -> RunQueue:
    return RunQueue(
        engine,
        clock=clock,
        lease=timedelta(seconds=settings.run_lease_seconds),
        max_attempts=settings.run_max_attempts,
    )


@contextmanager
def open_worker(
    settings: Settings,
    config: PlatformConfig,
    env: Env,
    evaluator: Evaluator | None = None,
    atlassian_transport: httpx.BaseTransport | None = None,
) -> Iterator[Worker]:
    engine = make_engine(settings.database_url)
    queue = run_queue(settings, engine)
    catalog = load_mandates(config.paths.mandates_dir)
    evaluator = evaluator or build_evaluator(config, settings.evaluator == "fake", env)
    jira = jira_connections(settings, engine, atlassian_transport)
    sources = SOURCES[settings.jira_access](settings, config, env, jira)
    try:
        with checkpointer(settings.database_url) as saver:
            handlers = {
                "agent_run": AgentRunner(
                    sources=sources,
                    evaluator=evaluator,
                    catalog=catalog,
                    checkpointer=saver,
                    queue=queue,
                    today=lambda: clock().date(),
                ),
                "suite_eval": SuiteEvalRunner(GabaritoService(Store(engine), catalog), evaluator),
            }
            yield Worker(queue, handlers, heartbeat_every=settings.run_lease_seconds / 3)
    finally:
        engine.dispose()
