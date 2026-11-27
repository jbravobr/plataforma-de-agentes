from collections.abc import Mapping

import httpx
from fastapi import APIRouter, FastAPI

from plataforma.api.deps import AppContext, authenticator
from plataforma.api.errors import ErrorBody, install_error_handlers, install_request_context
from plataforma.api.routes import catalog, gabarito, health, identity, jira, runs
from plataforma.auth import OidcVerifier
from plataforma.config import PlatformConfig, load_platform_config
from plataforma.db import make_engine
from plataforma.evaluation.mandates import load_mandates
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.runs.service import RunService
from plataforma.runtime import clock, jira_connections, run_queue
from plataforma.settings import Settings

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings,
    *,
    config: PlatformConfig | None = None,
    env: Mapping[str, str] | None = None,
    verifier: OidcVerifier | None = None,
    atlassian_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    config = config or load_platform_config()
    engine = make_engine(settings.database_url)
    catalog_ = load_mandates(config.paths.mandates_dir)
    gabarito_ = GabaritoService(Store(engine), catalog_)
    app = FastAPI(
        title="Plataforma de agentes",
        version="2",
        description="Avaliação read-only de issues Jira e curadoria de gabaritos.",
        separate_input_output_schemas=False,
    )
    app.state.context = AppContext(
        settings=settings,
        engine=engine,
        authenticate=authenticator(settings, verifier),
        catalog=catalog_,
        gabarito=gabarito_,
        runs=RunService(engine, run_queue(settings, engine), gabarito_, clock),
        jira=jira_connections(settings, engine, atlassian_transport),
        integrations=health.integrations(settings, env or {}),
        clock=clock,
    )
    api = APIRouter(prefix=API_PREFIX, responses={"default": {"model": ErrorBody}})
    for module in (identity, runs, gabarito, catalog, jira, health):
        api.include_router(module.router)
    app.include_router(api)
    install_error_handlers(app)
    install_request_context(app)
    return app
