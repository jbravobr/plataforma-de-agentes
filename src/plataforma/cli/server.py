import json
import os
import signal
import threading
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from plataforma.api.app import create_app
from plataforma.cli.common import boundary
from plataforma.config import ConfigError, load_platform_config
from plataforma.logs import configure_logging
from plataforma.runtime import migrate, open_worker
from plataforma.settings import Settings, load_settings

db_app = typer.Typer(no_args_is_help=True, help="Schema do banco.")
OPENAPI_PATH = Path("web/openapi.json")


def api(
    host: Annotated[str, typer.Option(help="Interface de escuta.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Porta HTTP.")] = 8000,
) -> None:
    """Sobe a API HTTP (/api/v1). Recusa subir com configuração inválida."""
    with boundary():
        settings = load_settings(os.environ)
        app = create_app(settings, env=os.environ)
    configure_logging()
    uvicorn.run(app, host=host, port=port, log_config=None, access_log=False)


def worker(
    once: Annotated[
        bool, typer.Option("--once", help="Esvazia a fila e sai, em vez de esperar mais runs.")
    ] = False,
) -> None:
    """Sobe o worker que executa os runs da fila (agentes e gabaritos)."""
    with boundary():
        settings = load_settings(os.environ)
        config = load_platform_config()
    configure_logging()
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    with boundary(), open_worker(settings, config, os.environ) as running:
        if once:
            while running.run_once():
                pass
        else:
            running.run_forever(stop, settings.worker_poll_seconds)


def openapi(
    output: Annotated[Path, typer.Option(help="Arquivo de saída.")] = OPENAPI_PATH,
) -> None:
    """Grava o OpenAPI da API, que a web usa para gerar os tipos (npm run gen:api)."""
    with boundary():
        settings = Settings(
            env="local",
            auth_mode="dev",
            database_url="postgresql://openapi@-/-",
            jira_access="snapshot",
        )
        spec = create_app(settings).openapi()
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
    output.write_text(text, encoding="utf-8", newline="\n")
    typer.echo(f"OpenAPI gravado em {output}")


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Aplica as migrações em DATABASE_URL (e cria as tabelas do checkpointer no Postgres)."""
    with boundary():
        url = os.environ.get("DATABASE_URL", "").strip()
        if not url:
            raise ConfigError("defina DATABASE_URL")
        migrate(url)
    typer.echo("banco no schema atual")
