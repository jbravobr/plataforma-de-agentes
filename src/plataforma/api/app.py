from fastapi import APIRouter, FastAPI

from plataforma.api.deps import AppContext, authenticator
from plataforma.api.errors import ErrorBody, install_error_handlers, install_request_id
from plataforma.api.routes import identity
from plataforma.auth import OidcVerifier
from plataforma.db import make_engine
from plataforma.settings import Settings

API_PREFIX = "/api/v1"


def create_app(settings: Settings, *, verifier: OidcVerifier | None = None) -> FastAPI:
    app = FastAPI(
        title="Plataforma de agentes",
        version="2",
        description="Avaliação read-only de issues Jira e curadoria de gabaritos.",
    )
    app.state.context = AppContext(
        settings=settings,
        engine=make_engine(settings.database_url),
        authenticate=authenticator(settings, verifier),
    )
    api = APIRouter(prefix=API_PREFIX, responses={"default": {"model": ErrorBody}})
    api.include_router(identity.router)
    app.include_router(api)
    install_error_handlers(app)
    install_request_id(app)
    return app
