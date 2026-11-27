"""Raiz de composição: monta avaliador, fontes de issue, fila e worker a partir da config."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

from plataforma.config import PlatformConfig
from plataforma.db import make_engine, sqlalchemy_url, upgrade
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.llm import build_llm_evaluator
from plataforma.evaluation.mandates import load_mandates
from plataforma.evaluation.ports import Evaluator, IssueSource, SnapshotIssueSource
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.jira.access import ApiTokenAccess, JiraClient, JiraNotConnectedError
from plataforma.jira.fields import load_fields_config, resolve_fields
from plataforma.jira.snapshots import load_snapshot_dir
from plataforma.jira.source import JiraIssueSource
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


def _shared(source: IssueSource) -> SourceFactory:
    return lambda _user_id: source


def _oauth_sources(_settings: Settings, _config: PlatformConfig, _env: Env) -> SourceFactory:
    def not_connected(_user_id: UUID) -> IssueSource:
        raise JiraNotConnectedError("conexão OAuth com o Jira ainda não existe (unidade 2B)")

    return not_connected


SOURCES: dict[JiraAccessMode, Callable[[Settings, PlatformConfig, Env], SourceFactory]] = {
    "snapshot": lambda settings, _config, _env: _shared(
        SnapshotIssueSource(load_snapshot_dir(settings.snapshot_dir))
    ),
    "api_token": lambda _settings, config, env: _shared(jira_api_token_source(config, env)),
    "oauth": _oauth_sources,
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
) -> Iterator[Worker]:
    engine = make_engine(settings.database_url)
    queue = run_queue(settings, engine)
    catalog = load_mandates(config.paths.mandates_dir)
    evaluator = evaluator or build_evaluator(config, settings.evaluator == "fake", env)
    sources = SOURCES[settings.jira_access](settings, config, env)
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
