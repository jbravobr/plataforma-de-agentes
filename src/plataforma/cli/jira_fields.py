from typing import Annotated

import typer

from plataforma.cli.common import boundary, jira_client
from plataforma.config import load_platform_config
from plataforma.jira.fields import load_fields_config, resolve_fields
from plataforma.jira.scan import draft_toml

jira_app = typer.Typer(no_args_is_help=True, help="Mapeamento de campos lógicos para o Jira.")


@jira_app.command()
def scan(project: Annotated[str, typer.Option(help="Chave do projeto, ex.: PSR.")]) -> None:
    """Imprime um rascunho de config/jira_fields.toml a partir dos campos do projeto."""
    with boundary():
        jira = jira_client()
        catalog = jira.list_fields()
        fields_by_type = {
            name: jira.fields_of_type(project, type_id)
            for type_id, name in jira.issue_types(project)
        }
    typer.echo(draft_toml(project, catalog, fields_by_type), nl=False)


@jira_app.command()
def check() -> None:
    """Resolve config/jira_fields.toml contra os campos do Jira; exit 2 se algo não resolve."""
    with boundary():
        config = load_platform_config()
        layers = load_fields_config(config.paths.jira_fields)
        resolved = resolve_fields(layers, jira_client().list_fields())
    for layer in resolved:
        scope = layer.project or "defaults"
        if layer.issue_type:
            scope += f"/{layer.issue_type}"
        for logical, field_id in sorted(layer.field_ids.items()):
            typer.echo(f"{scope}: {logical} -> {field_id}")
    typer.echo("ok: mapeamento resolvido")
