import os
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from plataforma.cli.common import boundary
from plataforma.config import load_platform_config
from plataforma.evaluation.graph import run_evaluation
from plataforma.evaluation.mandates import load_mandates
from plataforma.evaluation.ports import IssueSource, SnapshotIssueSource, load_snapshot
from plataforma.runtime import build_evaluator, jira_api_token_source


def evaluate(
    issue_key: Annotated[str, typer.Argument(help="Chave da issue, ex.: PSR-431.")],
    snapshot: Annotated[
        Path | None, typer.Option(help="Snapshot YAML no lugar do Jira (sem rede).")
    ] = None,
    fake: Annotated[
        bool, typer.Option("--fake", help="Avaliador heurístico determinístico, sem LLM.")
    ] = False,
) -> None:
    """Avalia uma issue contra os Mandates aplicáveis e imprime a avaliação em JSON."""
    with boundary():
        config = load_platform_config()
        if snapshot:
            source: IssueSource = SnapshotIssueSource([load_snapshot(snapshot)])
        else:
            source = jira_api_token_source(config, os.environ)
        evaluation = run_evaluation(
            issue_key,
            source=source,
            evaluator=build_evaluator(config, fake, os.environ),
            catalog=load_mandates(config.paths.mandates_dir),
            today=date.today(),
        )
    typer.echo(evaluation.model_dump_json(indent=2))
