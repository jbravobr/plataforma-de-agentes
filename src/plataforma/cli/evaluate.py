import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer

from plataforma.cli.common import boundary, jira_client
from plataforma.config import PlatformConfig, load_platform_config
from plataforma.evaluation.graph import run_evaluation
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.llm import build_llm_evaluator
from plataforma.evaluation.mandates import load_mandates
from plataforma.evaluation.ports import Evaluator, IssueSource, SnapshotIssueSource, load_snapshot
from plataforma.jira.fields import load_fields_config, resolve_fields
from plataforma.jira.source import JiraIssueSource


def build_evaluator(config: PlatformConfig, fake: bool) -> Evaluator:
    return HeuristicEvaluator() if fake else build_llm_evaluator(config, os.environ)


def _jira_source(config: PlatformConfig) -> IssueSource:
    jira = jira_client()
    layers = resolve_fields(load_fields_config(config.paths.jira_fields), jira.list_fields())
    return JiraIssueSource(jira, layers, clock=lambda: datetime.now(UTC))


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
            source = _jira_source(config)
        evaluation = run_evaluation(
            issue_key,
            source=source,
            evaluator=build_evaluator(config, fake),
            catalog=load_mandates(config.paths.mandates_dir),
            today=date.today(),
        )
    typer.echo(evaluation.model_dump_json(indent=2))
