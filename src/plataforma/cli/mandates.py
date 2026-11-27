import os
from pathlib import Path
from typing import Annotated

import typer

from plataforma.cli.common import Author, actor_from, boundary
from plataforma.config import PlatformConfig, load_platform_config
from plataforma.db import database_url, open_database
from plataforma.evaluation.mandates import load_mandates
from plataforma.jira.fields import load_fields_config
from plataforma.mandates.repository import Mandates
from plataforma.mandates.types import Loaded
from plataforma.runtime import clock

mandates_app = typer.Typer(
    no_args_is_help=True, help="Mandates no banco: carga do catálogo em git e prompts Rovo."
)
RESULT = {"created": "gravado", "unchanged": "já estava igual"}


def _mandates(config: PlatformConfig) -> Mandates:
    engine = open_database(database_url(config, os.environ))
    return Mandates(engine, clock=clock, fields=load_fields_config(config.paths.jira_fields))


def _report(loaded: list[Loaded]) -> None:
    for item in loaded:
        typer.echo(f"{item.mandate_id} v{item.version}: {RESULT[item.result]}")


@mandates_app.command("load-yaml")
def load_yaml(
    author: Author = None,
    directory: Annotated[
        Path | None, typer.Option("--dir", help="Diretório dos YAML; padrão: o da config.")
    ] = None,
) -> None:
    """Grava cada YAML como versão no banco, com o status do arquivo (revisado no git)."""
    with boundary():
        config = load_platform_config()
        mandates = load_mandates(directory or config.paths.mandates_dir)
        loaded = _mandates(config).load_yaml(actor_from(author), mandates)
    _report(loaded)
