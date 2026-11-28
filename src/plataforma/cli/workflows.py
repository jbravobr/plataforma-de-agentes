from pathlib import Path
from typing import Annotated

import typer

from plataforma.cli.common import EXIT_ERROR, boundary
from plataforma.config import load_platform_config
from plataforma.runtime import agent_registry
from plataforma.workflows.definition import check_workflows

workflows_app = typer.Typer(
    no_args_is_help=True, help="Workflows de agentes: os TOML de workflows/."
)


@workflows_app.command("check")
def check(
    directory: Annotated[
        Path | None, typer.Argument(help="Diretório dos TOML; padrão: o da config.")
    ] = None,
) -> None:
    """Valida todos os TOML de workflow sem executar nada: schema, id repetido de passo, agente
    de cada passo, `when` (passo anterior, campo que ele produz e valores), `inputs` (passo
    gerador anterior, agente que recebe páginas) e opções do agente. Sai com 2 se algum é
    inválido."""
    with boundary():
        config = load_platform_config()
        agents = agent_registry(config)
        workflows, problems = check_workflows(directory or config.paths.workflows_dir, agents)
    for problem in problems:
        typer.echo(f"erro: {problem}", err=True)
    if problems:
        raise typer.Exit(EXIT_ERROR)
    for workflow in workflows:
        steps = " -> ".join(step.id for step in workflow.steps)
        typer.echo(f"{workflow.id}: ok ({steps})")
