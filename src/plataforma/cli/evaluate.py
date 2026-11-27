import os
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from plataforma.cli.common import boundary
from plataforma.config import load_platform_config
from plataforma.db import database_url, open_database
from plataforma.evaluation.graph import run_evaluation
from plataforma.evaluation.mandates import MandateCatalog, StaticCatalog
from plataforma.evaluation.ports import IssueSource, SnapshotIssueSource, load_snapshot
from plataforma.mandates.repository import DbCatalog
from plataforma.runtime import agent_registry, build_evaluator, jira_api_token_source


def evaluate(
    issue_key: Annotated[str, typer.Argument(help="Chave da issue, ex.: PSR-431.")],
    snapshot: Annotated[
        Path | None, typer.Option(help="Snapshot YAML no lugar do Jira (sem rede).")
    ] = None,
    fake: Annotated[
        bool, typer.Option("--fake", help="Avaliador heurístico determinístico, sem LLM.")
    ] = False,
    agent_id: Annotated[str, typer.Option("--agent", help="Agente de agents/.")] = (
        "solution_architect"
    ),
) -> None:
    """Avalia uma issue contra os Mandates aplicáveis e imprime a avaliação em JSON.

    Com --snapshot, os Mandates vêm dos YAML de mandates/; sem, do banco."""
    with boundary():
        config = load_platform_config()
        agent = agent_registry(config).get(agent_id)
        if snapshot:
            source: IssueSource = SnapshotIssueSource([load_snapshot(snapshot)])
            catalog: MandateCatalog = StaticCatalog.from_yaml(config.paths.mandates_dir)
        else:
            source = jira_api_token_source(config, os.environ)
            catalog = DbCatalog(open_database(database_url(config, os.environ)))
        today = date.today()
        evaluation = run_evaluation(
            issue_key,
            source=source,
            evaluator=build_evaluator(config, fake, os.environ, agent),
            catalog=catalog.active(today, agent.id),
            today=today,
        )
    typer.echo(evaluation.model_dump_json(indent=2))
