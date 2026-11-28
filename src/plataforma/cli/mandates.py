import os
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import TypeAdapter

from plataforma.cli.common import Author, actor_from, boundary
from plataforma.config import PlatformConfig, load_platform_config
from plataforma.db import database_url, open_database
from plataforma.domain import DomainError
from plataforma.evaluation.mandates import FIRST_AGENT, load_mandates
from plataforma.jira.fields import load_fields_config
from plataforma.mandates.repository import Mandates
from plataforma.mandates.types import Loaded, RovoPrompt
from plataforma.runtime import agent_registry, clock

mandates_app = typer.Typer(
    no_args_is_help=True, help="Mandates no banco: carga do catálogo em git e prompts Rovo."
)
RESULT = {"created": "gravado", "unchanged": "já estava igual"}
_PROMPTS = TypeAdapter(list[RovoPrompt])


def _mandates(config: PlatformConfig) -> Mandates:
    engine = open_database(database_url(config, os.environ))
    fields = load_fields_config(config.paths.jira_fields)
    return Mandates(engine, clock=clock, fields=fields, agents=agent_registry(config).ids())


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


def load_rovo_prompts(path: Path) -> list[RovoPrompt]:
    """Lista YAML de {confluence_url, page_title, prompt, captured_at, id?}."""
    try:
        raw = yaml.safe_load(path.read_text("utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise DomainError(f"não consegui ler {path}: {exc}") from exc
    return _PROMPTS.validate_python(raw)


@mandates_app.command("import-rovo")
def import_rovo(
    path: Annotated[Path, typer.Argument(help="YAML com a lista de prompts Rovo.")],
    author: Author = None,
    agent: Annotated[
        str, typer.Option("--agent", help="Agente das regras novas (de agents/).")
    ] = FIRST_AGENT,
) -> None:
    """Cada prompt vira rascunho com a proveniência do Confluence; nunca nasce aprovado.
    Reimportar o mesmo prompt não cria nada. Regra nova vale para --agent; versão nova de uma
    regra existente mantém os agentes dela."""
    with boundary():
        config = load_platform_config()
        agent_id = agent_registry(config).get(agent).id
        prompts = load_rovo_prompts(path)
        loaded = _mandates(config).import_rovo(actor_from(author), prompts, agent_id)
    _report(loaded)
