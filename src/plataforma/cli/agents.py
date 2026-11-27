from pathlib import Path
from typing import Annotated

import typer
import yaml

from plataforma.agents import check_agents
from plataforma.cli.common import EXIT_ERROR, boundary
from plataforma.config import load_platform_config

PROPOSE_PUBLISH = "confluence.page.propose_publish@1"

agents_app = typer.Typer(no_args_is_help=True, help="Agentes: os TOML de agents/.")
SEED_DIR = Path("eval/seed")


def seed_suites(directory: Path) -> set[str]:
    """Os ids das suites dos gabaritos versionados em `directory`."""
    ids: set[str] = set()
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("suite"), dict):
            ids.add(str(data["suite"].get("id")))
    return ids


@agents_app.command("check")
def check(
    directory: Annotated[
        Path | None, typer.Argument(help="Diretório dos TOML; padrão: o da config.")
    ] = None,
    seed_dir: Annotated[
        Path, typer.Option("--seed-dir", help="Gabaritos versionados, para avisar suite que falta.")
    ] = SEED_DIR,
) -> None:
    """Valida todos os TOML de agente sem executar nada: schema, ids, alias do modelo, as
    Skills e o workflow (registro, permissões, topologia, aprovação antes de escrita e tipos) e,
    para quem propõe publicar no Confluence, o destino no platform.toml. Sai com 2 se algum é
    inválido. Suite que não está nos gabaritos versionados só gera aviso."""
    with boundary():
        config = load_platform_config()
        agents, problems = check_agents(directory or config.paths.agents_dir, config.models)
        suites = seed_suites(seed_dir) if seed_dir.is_dir() else set()
    problems += [
        f"{agent.id}: workflow.nodes: {PROPOSE_PUBLISH} sem destino em "
        f"[generation.destinations.{agent.id}] do platform.toml"
        for agent in agents
        if PROPOSE_PUBLISH in agent.workflow.nodes.values()
        and agent.id not in config.generation.destinations
    ]
    for problem in problems:
        typer.echo(f"erro: {problem}", err=True)
    for agent in agents:
        if agent.suite and agent.suite not in suites:
            typer.echo(
                f"aviso: {agent.id}: suite: {agent.suite!r} não está em {seed_dir}; crie o "
                "gabarito antes de rodar o eval",
                err=True,
            )
    if problems:
        raise typer.Exit(EXIT_ERROR)
    for agent in agents:
        typer.echo(f"{agent.id}: ok ({agent.flow}, suite {agent.suite or '-'})")
