from collections.abc import Mapping

import httpx
from fastapi import APIRouter, FastAPI

from plataforma.api.body_limit import BodyLimit
from plataforma.api.deps import AppContext, authenticator
from plataforma.api.errors import ErrorBody, install_error_handlers, install_request_context
from plataforma.api.routes import (
    builder,
    gabarito,
    health,
    identity,
    jira,
    mandates,
    metrics,
    proposals,
    runs,
    skills,
    workflows,
)
from plataforma.auth import OidcVerifier
from plataforma.config import PlatformConfig, load_platform_config
from plataforma.db import make_engine
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.generators.catalog import generator_sections
from plataforma.jira.fields import load_fields_config
from plataforma.mandates.repository import DbCatalog, Mandates
from plataforma.proposals.service import ProposalService
from plataforma.runs.service import RunService
from plataforma.runtime import (
    agent_registry,
    budget,
    builder_service,
    clock,
    issue_gate,
    jira_connections,
    run_queue,
    workflow_registry,
)
from plataforma.runtime import proposals as proposal_book
from plataforma.settings import Settings

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings,
    *,
    config: PlatformConfig | None = None,
    env: Mapping[str, str] | None = None,
    verifier: OidcVerifier | None = None,
    atlassian_transport: httpx.BaseTransport | None = None,
    github_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    config = config or load_platform_config()
    agents = agent_registry(config)
    workflows_ = workflow_registry(config, agents)
    engine = make_engine(settings.database_url)
    catalog_ = DbCatalog(engine)
    gabarito_ = GabaritoService(Store(engine), catalog_, limits=config.gabarito)
    queue = run_queue(settings, engine)
    spend = budget(settings, config, engine, workflows_)
    runs_ = RunService(engine, queue, gabarito_, clock, spend)
    jira_ = jira_connections(settings, engine, atlassian_transport)
    gate = issue_gate(settings, env or {}, jira_)
    docs = settings.local
    app = FastAPI(
        title="Plataforma de agentes",
        version="4",
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        description="Avaliação de issues Jira, curadoria de gabaritos e propostas de correção "
        "que só chegam ao Jira com aprovação.",
        separate_input_output_schemas=False,
    )
    app.state.context = AppContext(
        settings=settings,
        engine=engine,
        authenticate=authenticator(settings, verifier),
        agents=agents,
        workflows=workflows_,
        mandates=Mandates(
            engine,
            clock=clock,
            fields=load_fields_config(config.paths.jira_fields),
            agents=agents.ids(),
            sections=generator_sections(agents),
        ),
        gabarito=gabarito_,
        runs=runs_,
        proposals=ProposalService(
            proposal_book(config, engine, queue), runs_, gate, catalog_, agents
        ),
        jira=jira_,
        builder=builder_service(settings, config, env or {}, engine, queue, github_transport),
        budget=spend,
        integrations=health.integrations(settings, env or {}, config),
        clock=clock,
    )
    api = APIRouter(prefix=API_PREFIX, responses={"default": {"model": ErrorBody}})
    modules = (
        identity,
        runs,
        workflows,
        skills,
        builder,
        proposals,
        gabarito,
        mandates,
        jira,
        health,
    )
    for module in modules:
        api.include_router(module.router)
    app.include_router(api)
    app.include_router(metrics.router)
    app.add_middleware(
        BodyLimit,
        default=settings.max_body_bytes,
        routes={f"{API_PREFIX}/mandates/import": mandates.IMPORT_MAX_BYTES},
    )
    install_error_handlers(app)
    install_request_context(app)
    return app
