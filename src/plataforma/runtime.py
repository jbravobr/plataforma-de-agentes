"""Raiz de composição: monta avaliador, fontes de issue, fila e worker a partir da config."""

import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import TypeVar
from uuid import UUID

import httpx
from sqlalchemy import Engine

from plataforma.agents import AgentDefinition, AgentRegistry
from plataforma.budget import Budget
from plataforma.builder.assistant import build_assistant
from plataforma.builder.github import GitHub
from plataforma.builder.repository import BuilderRequests
from plataforma.builder.runner import BuilderRunner
from plataforma.builder.service import BuilderService
from plataforma.config import PlatformConfig
from plataforma.confluence.client import ConfluenceClient
from plataforma.confluence.local import ConfluenceLocal
from plataforma.db import make_engine, sqlalchemy_url, upgrade
from plataforma.diagrams.model import DiagramModel
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.llm import build_llm_evaluator
from plataforma.evaluation.ports import (
    Evaluator,
    IssueSource,
    SnapshotIssueSource,
    SnapshotOverlay,
)
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.generation.comments import JiraComments, LocalComments, NoRemoteLinks
from plataforma.generation.figures import render_figures
from plataforma.generation.ports import Generator, Workspace
from plataforma.generation.publishing import WorkspaceFactory
from plataforma.generation.runner import GenerationRunner
from plataforma.generators.catalog import build_generator
from plataforma.jira.access import ApiTokenAccess, JiraClient
from plataforma.jira.connection import JiraConnections
from plataforma.jira.fields import FieldLayer, load_fields_config, resolve_fields
from plataforma.jira.oauth import AtlassianOAuth, ConnectionKeys
from plataforma.jira.snapshots import load_snapshot_dir
from plataforma.jira.source import JiraIssueSource, UserJiraIssueSource
from plataforma.mandates.repository import DbCatalog
from plataforma.ports import Ports
from plataforma.proposals.heuristic import HeuristicProposer
from plataforma.proposals.llm import build_llm_proposer
from plataforma.proposals.ports import FieldWriter, Proposer
from plataforma.proposals.repository import Proposals
from plataforma.proposals.runner import ProposalRunner
from plataforma.proposals.service import IssueGate
from plataforma.proposals.writers import JiraFieldWriter, SnapshotFieldWriter
from plataforma.proposals.writing import WriterFactory
from plataforma.retention import Retention
from plataforma.runs.checkpoint import checkpointer, setup_checkpointer
from plataforma.runs.queue import RunQueue
from plataforma.runs.worker import AgentRunner, SourceFactory, SuiteEvalRunner, Worker
from plataforma.settings import JiraAccessMode, Settings
from plataforma.workflows.definition import WorkflowNotFoundError, WorkflowRegistry
from plataforma.workflows.run import WorkflowRunner

Env = Mapping[str, str]
T = TypeVar("T")


def clock() -> datetime:
    return datetime.now(UTC)


def migrate(database_url: str) -> None:
    """Schema da plataforma (Alembic) e, no Postgres, tabelas do checkpointer do LangGraph."""
    upgrade(database_url)
    if sqlalchemy_url(database_url).get_backend_name() == "postgresql":
        setup_checkpointer(database_url)


def build_evaluator(
    config: PlatformConfig, fake: bool, env: Env, agent: AgentDefinition
) -> Evaluator:
    return HeuristicEvaluator() if fake else build_llm_evaluator(config, env, agent)


def agent_registry(config: PlatformConfig) -> AgentRegistry:
    return AgentRegistry.load(config.paths.agents_dir, config.models)


def workflow_registry(config: PlatformConfig, agents: AgentRegistry) -> WorkflowRegistry:
    return WorkflowRegistry.load(config.paths.workflows_dir, agents)


def build_proposer(config: PlatformConfig, fake: bool, env: Env) -> Proposer:
    return HeuristicProposer() if fake else build_llm_proposer(config, env)


def jira_api_token_source(config: PlatformConfig, env: Env) -> IssueSource:
    jira = JiraClient(ApiTokenAccess.from_env(env))
    layers = resolve_fields(load_fields_config(config.paths.jira_fields), jira.list_fields())
    return JiraIssueSource(jira, layers, clock=clock)


def snapshot_source(settings: Settings) -> SnapshotIssueSource:
    """JIRA_ACCESS=snapshot: os YAML de PLATAFORMA_SNAPSHOT_DIR com o overlay das propostas
    aplicadas por cima."""
    overlay = SnapshotOverlay(settings.snapshot_write_dir)
    return SnapshotIssueSource(load_snapshot_dir(settings.snapshot_dir), overlay)


def jira_connections(
    settings: Settings, engine: Engine, transport: httpx.BaseTransport | None = None
) -> JiraConnections:
    """Conexões OAuth do Jira. Sem o app da Atlassian, só leem e apagam (modos locais)."""
    if settings.atlassian is None or settings.secret_key is None:
        return JiraConnections(engine, clock)
    oauth = AtlassianOAuth(settings.atlassian, settings.jira_cloud_id, transport)
    return JiraConnections(engine, clock, oauth, ConnectionKeys(settings.secret_key))


def _shared(value: T) -> Callable[[UUID], T]:
    return lambda _user_id: value


def _per_user(connections: JiraConnections, fields: list[FieldLayer]) -> SourceFactory:
    def source(user_id: UUID) -> IssueSource:
        return UserJiraIssueSource(connections.access_for(user_id), fields, clock)

    return source


def _oauth_writers(connections: JiraConnections, fields: list[FieldLayer]) -> WriterFactory:
    def writer(user_id: UUID) -> FieldWriter:
        return JiraFieldWriter(connections.access_for(user_id), fields)

    return writer


SourceBuilder = Callable[[Settings, PlatformConfig, Env, JiraConnections], SourceFactory]
SOURCES: dict[JiraAccessMode, SourceBuilder] = {
    "snapshot": lambda settings, _config, _env, _jira: _shared(snapshot_source(settings)),
    "api_token": lambda _settings, config, env, _jira: _shared(jira_api_token_source(config, env)),
    "oauth": lambda _settings, config, _env, jira: _per_user(
        jira, load_fields_config(config.paths.jira_fields)
    ),
}
WriterBuilder = Callable[[Settings, PlatformConfig, Env, JiraConnections], WriterFactory]
WRITERS: dict[JiraAccessMode, WriterBuilder] = {
    "snapshot": lambda settings, _config, _env, _jira: _shared(
        SnapshotFieldWriter(snapshot_source(settings), SnapshotOverlay(settings.snapshot_write_dir))
    ),
    "api_token": lambda _settings, config, env, _jira: _shared(
        JiraFieldWriter(ApiTokenAccess.from_env(env), load_fields_config(config.paths.jira_fields))
    ),
    "oauth": lambda _settings, config, _env, jira: _oauth_writers(
        jira, load_fields_config(config.paths.jira_fields)
    ),
}


def _local_workspace(settings: Settings) -> Workspace:
    """JIRA_ACCESS=snapshot: páginas e comentários em arquivos; sem remote links."""
    return Workspace(
        confluence=ConfluenceLocal(settings.confluence_local_dir),
        links=NoRemoteLinks(),
        comments=LocalComments(settings.snapshot_write_dir / "comments"),
    )


def _api_token_workspace(env: Env) -> Workspace:
    access = ApiTokenAccess.from_env(env)
    return Workspace(
        confluence=ConfluenceClient(access.client),
        links=JiraClient(access),
        comments=JiraComments(access),
    )


def _oauth_workspaces(connections: JiraConnections) -> WorkspaceFactory:
    def workspace(user_id: UUID) -> Workspace:
        access = connections.access_for(user_id)
        return Workspace(
            confluence=ConfluenceClient(access.confluence_client),
            links=JiraClient(access),
            comments=JiraComments(access),
        )

    return workspace


WorkspaceBuilder = Callable[[Settings, Env, JiraConnections], WorkspaceFactory]
WORKSPACES: dict[JiraAccessMode, WorkspaceBuilder] = {
    "snapshot": lambda settings, _env, _jira: _shared(_local_workspace(settings)),
    "api_token": lambda _settings, env, _jira: _shared(_api_token_workspace(env)),
    "oauth": lambda _settings, _env, jira: _oauth_workspaces(jira),
}


def _site_of(connections: JiraConnections) -> Callable[[UUID | None], str | None]:
    def site(user_id: UUID | None) -> str | None:
        connection = connections.get(user_id) if user_id is not None else None
        return connection.cloud_id if connection is not None else None

    return site


SITES: dict[JiraAccessMode, Callable[[JiraConnections], Callable[[UUID | None], str | None]]] = {
    "snapshot": lambda _jira: _shared(None),
    "api_token": lambda _jira: _shared(None),
    "oauth": _site_of,
}
"""O site do Jira que a proposta grava: o da conexão OAuth de quem pediu; nenhum nos outros
modos, que usam um acesso só."""

READ_PERMISSION_TTL = timedelta(seconds=60)


class OAuthGate:
    """JIRA_ACCESS=oauth: lê a issue e as páginas com o token de cada pessoa e escreve só com o
    escopo. O "sim" a "esta pessoa lê esta issue (ou esta página)?" vale 60 s no processo,
    porque a tela da proposta repete a leitura enquanto a escrita não termina. Ele só vale
    enquanto a conexão da pessoa segue `connected`; o "não" sempre volta a perguntar."""

    def __init__(self, connections: JiraConnections):
        self._connections = connections
        self._readable: dict[tuple[UUID, str, str], datetime] = {}
        self._lock = threading.Lock()

    def _connected(self, user_id: UUID) -> bool:
        connection = self._connections.get(user_id)
        return connection is not None and connection.status == "connected"

    def _allowed(self, key: tuple[UUID, str, str], ask: Callable[[], bool]) -> bool:
        now = self._connections.clock()
        with self._lock:
            self._readable = {
                seen: at for seen, at in self._readable.items() if now - at < READ_PERMISSION_TTL
            }
            cached = key in self._readable
        if cached and self._connected(key[0]):
            return True
        allowed = ask()
        if allowed:
            with self._lock:
                self._readable[key] = now
        return allowed

    def can_read(self, user_id: UUID, issue_key: str) -> bool:
        access = self._connections.access_for(user_id)
        return self._allowed((user_id, "issue", issue_key), lambda: access.can_read(issue_key))

    def can_read_page(self, user_id: UUID, page_id: str) -> bool:
        confluence = ConfluenceClient(self._connections.access_for(user_id).confluence_client)
        return self._allowed(
            (user_id, "page", page_id), lambda: confluence.page(page_id) is not None
        )

    def site(self, user_id: UUID) -> str | None:
        return _site_of(self._connections)(user_id)

    def can_write(self, user_id: UUID) -> bool:
        connection = self._connections.get(user_id)
        return connection is not None and connection.can_write

    def can_publish(self, user_id: UUID) -> bool:
        connection = self._connections.get(user_id)
        return connection is not None and connection.can_publish


class SharedGate:
    """Modos locais: um acesso só para todos, sem escopo de escrita a conferir. A página que
    quem pediu leu, qualquer pessoa lê, com o mesmo acesso."""

    def __init__(self, can_read: Callable[[str], bool]):
        self._can_read = can_read

    def can_read(self, user_id: UUID, issue_key: str) -> bool:
        return self._can_read(issue_key)

    def can_read_page(self, user_id: UUID, page_id: str) -> bool:
        return True

    def site(self, user_id: UUID) -> str | None:
        return None

    def can_write(self, user_id: UUID) -> bool:
        return True

    def can_publish(self, user_id: UUID) -> bool:
        return True


def _in_snapshots(settings: Settings) -> Callable[[str], bool]:
    return lambda issue_key: any(
        snapshot.issue_key == issue_key for snapshot in load_snapshot_dir(settings.snapshot_dir)
    )


GateBuilder = Callable[[Settings, Env, JiraConnections], IssueGate]
GATES: dict[JiraAccessMode, GateBuilder] = {
    "snapshot": lambda settings, _env, _jira: SharedGate(_in_snapshots(settings)),
    "api_token": lambda _settings, env, _jira: SharedGate(
        lambda issue_key: ApiTokenAccess.from_env(env).can_read(issue_key)
    ),
    "oauth": lambda _settings, _env, jira: OAuthGate(jira),
}


def issue_gate(settings: Settings, env: Env, jira: JiraConnections) -> IssueGate:
    """Quem lê a issue e quem pode aprovar escrita, pelo modo de acesso ao Jira. Nada é lido
    na montagem: o modo snapshot só abre os YAML quando alguém pergunta."""
    return GATES[settings.jira_access](settings, env, jira)


def budget(
    settings: Settings, config: PlatformConfig, engine: Engine, workflows: WorkflowRegistry
) -> Budget:
    """O orçamento da API. Com PLATAFORMA_EVALUATOR=fake nada gasta, então nada reserva."""

    def steps(workflow_id: str) -> list[str]:
        try:
            return [step.agent for step in workflows.get(workflow_id).steps]
        except WorkflowNotFoundError:
            return []

    def cases(suite_id: str) -> int:
        with Store(engine).transaction() as repo:
            return repo.count_cases(suite_id, ("accepted",))

    reserve = {} if settings.evaluator == "fake" else None
    return Budget(engine, config.budget, config.prices, clock, steps, reserve, cases)


def run_queue(settings: Settings, engine) -> RunQueue:
    return RunQueue(
        engine,
        clock=clock,
        lease=timedelta(seconds=settings.run_lease_seconds),
        max_attempts=settings.run_max_attempts,
    )


def proposals(config: PlatformConfig, engine: Engine, queue: RunQueue) -> Proposals:
    return Proposals(engine, queue, clock=clock, ttl=timedelta(hours=config.approvals.ttl_hours))


def builder_github(
    settings: Settings, config: PlatformConfig, transport: httpx.BaseTransport | None = None
) -> GitHub | None:
    """O repositório de [builder] com o token de GITHUB_TOKEN; sem um dos dois, nenhum."""
    if config.builder is None or settings.github_token is None:
        return None
    return GitHub(config.builder.repo, settings.github_token.get_secret_value(), transport)


def builder_service(
    settings: Settings,
    config: PlatformConfig,
    env: Env,
    engine: Engine,
    queue: RunQueue,
    transport: httpx.BaseTransport | None = None,
) -> BuilderService:
    """O Builder da API. Com PLATAFORMA_EVALUATOR=fake, o assistente fake; sem [builder] ou
    sem token, ele responde que está indisponível."""
    fake = settings.evaluator == "fake"
    github = builder_github(settings, config, transport)
    assistant = build_assistant(config, fake, env) if github is not None else None
    requests = BuilderRequests(engine, queue, clock=clock)
    spend = budget(settings, config, engine, workflow_registry(config, agent_registry(config)))
    return BuilderService(requests, assistant, github, config, clock, spend)


@contextmanager
def open_worker(
    settings: Settings,
    config: PlatformConfig,
    env: Env,
    evaluator: Evaluator | None = None,
    atlassian_transport: httpx.BaseTransport | None = None,
    generator: Generator | None = None,
    render: Callable[[Mapping[str, DiagramModel]], dict[str, str]] = render_figures,
    github_transport: httpx.BaseTransport | None = None,
    github_sleep: Callable[[float], None] = time.sleep,
) -> Iterator[Worker]:
    """`evaluator` e `generator`, quando dados, substituem o avaliador de todos os agentes e
    o gerador de todos os geradores; `render`, o mermaid-cli que renderiza o SVG das figuras;
    `github_transport`, o GitHub do Builder, e `github_sleep`, a espera dele antes de repetir
    uma chamada ao GitHub (testes)."""
    agents = agent_registry(config)
    workflows = workflow_registry(config, agents)
    engine = make_engine(settings.database_url)
    queue = run_queue(settings, engine)
    catalog = DbCatalog(engine)
    fake = settings.evaluator == "fake"
    evaluators = {
        agent.id: evaluator or build_evaluator(config, fake, env, agent) for agent in agents
    }
    generators = {
        agent.id: generator or build_generator(config, fake, env, agent)
        for agent in agents
        if agent.flow == "generation"
    }
    jira = jira_connections(settings, engine, atlassian_transport)
    book = proposals(config, engine, queue)
    builder = BuilderRequests(engine, queue, clock=clock)
    ports = Ports(
        sources=SOURCES[settings.jira_access](settings, config, env, jira),
        workspaces=WORKSPACES[settings.jira_access](settings, env, jira),
        writers=WRITERS[settings.jira_access](settings, config, env, jira),
        evaluators=evaluators,
        generators=generators,
        proposer=build_proposer(config, fake, env),
        catalog=catalog,
        proposals=book,
        runs=queue.get,
        config=config.generation,
        clock=clock,
        render=render
        if render is not render_figures
        else lambda figures: render_figures(figures, local=settings.local),
        site=SITES[settings.jira_access](jira),
    )
    try:
        with checkpointer(settings.database_url) as saver:
            running = {"agents": agents, "ports": ports, "checkpointer": saver, "queue": queue}
            handlers = {
                "agent_run": AgentRunner(**running),
                "suite_eval": SuiteEvalRunner(
                    GabaritoService(Store(engine), catalog, limits=config.gabarito),
                    agents,
                    ports,
                    budget(settings, config, engine, workflows),
                ),
                "proposal": ProposalRunner(**running),
                "generation": GenerationRunner(**running),
                "workflow": WorkflowRunner(workflows=workflows, **running),
                "builder": BuilderRunner(
                    builder,
                    builder_github(settings, config, github_transport),
                    clock,
                    retry=config.builder and config.builder.retry,
                    sleep=github_sleep,
                ),
            }
            yield Worker(
                queue,
                handlers,
                heartbeat_every=settings.run_lease_seconds / 3,
                sweep=lambda: book.sweep() + builder.fail_abandoned(),
                retention=Retention(engine, config.retention, clock),
            )
    finally:
        engine.dispose()
