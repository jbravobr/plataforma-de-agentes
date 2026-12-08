import sys

import typer

from plataforma.cli.agents import agents_app
from plataforma.cli.evaluate import evaluate
from plataforma.cli.gabarito import gabarito_app
from plataforma.cli.jira_fields import jira_app
from plataforma.cli.llm import llm_app
from plataforma.cli.mandates import mandates_app
from plataforma.cli.server import api, db_app, openapi, worker
from plataforma.cli.workflows import workflows_app

app = typer.Typer(
    no_args_is_help=True,
    help="Plataforma de agentes: avaliação de issues, Mandates e gabaritos.",
)


@app.callback()
def main() -> None:
    """Plataforma de agentes."""
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


app.command()(evaluate)
app.command()(api)
app.command()(worker)
app.command()(openapi)
app.add_typer(db_app, name="db")
app.add_typer(jira_app, name="jira-fields")
app.add_typer(gabarito_app, name="gabarito")
app.add_typer(mandates_app, name="mandates")
app.add_typer(agents_app, name="agents")
app.add_typer(workflows_app, name="workflows")
app.add_typer(llm_app, name="llm")
