from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from plataforma.banco import abrir


def criar_app(dados: Path, web: Path | None) -> FastAPI:
    """A API em /api e, quando há `web`, a web compilada na raiz."""
    abrir(dados)
    app = FastAPI(title="Plataforma de agentes", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/api/saude")
    def saude() -> dict[str, bool]:
        return {"ok": True}

    if web is not None:
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app
