import os
import subprocess
from pathlib import Path
from typing import Annotated, get_args

import typer
import yaml

from plataforma.cli.common import Author, actor_from, boundary
from plataforma.config import PlatformConfig, load_platform_config
from plataforma.db import database_url, open_database
from plataforma.domain import DomainError
from plataforma.evaluation.ports import load_snapshot
from plataforma.evaluation.types import FindingStatus
from plataforma.gabarito.bundle import dump_bundle, load_bundle
from plataforma.gabarito.measure import AgentMeasure
from plataforma.gabarito.report import render_agreement, render_run
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.gabarito.types import (
    CaseEvent,
    CritiqueKind,
    CritiqueStatus,
    CritiqueTarget,
    Suite,
    SuiteStatus,
    Thresholds,
)
from plataforma.mandates.repository import DbCatalog
from plataforma.runtime import agent_registry, build_evaluator, build_generator

EXIT_GATE_FAILED = 1

gabarito_app = typer.Typer(
    no_args_is_help=True, help="Gabaritos: configurar, incrementar, criticar e medir."
)
suite_app = typer.Typer(no_args_is_help=True, help="Configurar suites (owners).")
case_app = typer.Typer(no_args_is_help=True, help="Propor e decidir casos.")
critique_app = typer.Typer(no_args_is_help=True, help="Críticas com ciclo de vida.")
gabarito_app.add_typer(suite_app, name="suite")
gabarito_app.add_typer(case_app, name="case")
gabarito_app.add_typer(critique_app, name="critique")


Verdict = Annotated[FindingStatus, typer.Option()]


def _service() -> tuple[GabaritoService, PlatformConfig]:
    config = load_platform_config()
    engine = open_database(database_url(config, os.environ))
    return GabaritoService(Store(engine), DbCatalog(engine), limits=config.gabarito), config


def _git_sha() -> str | None:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=False
        )
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


# -- suite -----------------------------------------------------------------


@suite_app.command("create")
def suite_create(
    suite_id: Annotated[str, typer.Option("--id", help="Slug, ex.: solution_architect-smoke.")],
    name: Annotated[str, typer.Option()],
    agent: Annotated[str, typer.Option(help="agent_id avaliado pelo gabarito.")],
    owner: Annotated[list[str], typer.Option(help="Owner (repita a opção).")],
    mandate: Annotated[list[str], typer.Option(help="Mandate coberto (repita a opção).")],
    max_false_fail: Annotated[float, typer.Option()],
    max_false_pass: Annotated[float, typer.Option()],
    max_inconclusive: Annotated[float, typer.Option()],
    min_cases: Annotated[int, typer.Option()],
    max_invalid_evidence: Annotated[float, typer.Option()] = 0.0,
    description: Annotated[str, typer.Option()] = "",
    author: Author = None,
) -> None:
    """Cria uma suite em draft."""
    with boundary():
        service, _ = _service()
        suite = Suite(
            id=suite_id,
            name=name,
            agent_id=agent,
            description=description,
            owners=owner,
            mandate_ids=mandate,
            thresholds=Thresholds(
                max_false_fail_rate=max_false_fail,
                max_false_pass_rate=max_false_pass,
                max_inconclusive_rate=max_inconclusive,
                max_invalid_evidence_rate=max_invalid_evidence,
                min_cases=min_cases,
            ),
        )
        service.create_suite(actor_from(author), suite)
    typer.echo(f"suite {suite.id} criada (draft)")


@suite_app.command("update")
def suite_update(
    suite_id: Annotated[str, typer.Argument()],
    name: Annotated[str | None, typer.Option()] = None,
    description: Annotated[str | None, typer.Option()] = None,
    owner: Annotated[list[str] | None, typer.Option()] = None,
    mandate: Annotated[list[str] | None, typer.Option()] = None,
    status: Annotated[SuiteStatus | None, typer.Option()] = None,
    max_false_fail: Annotated[float | None, typer.Option()] = None,
    max_false_pass: Annotated[float | None, typer.Option()] = None,
    max_inconclusive: Annotated[float | None, typer.Option()] = None,
    max_invalid_evidence: Annotated[float | None, typer.Option()] = None,
    min_cases: Annotated[int | None, typer.Option()] = None,
    author: Author = None,
) -> None:
    """Altera campos da suite; status segue draft -> active -> archived."""
    fields = {
        "name": name,
        "description": description,
        "owners": owner,
        "mandate_ids": mandate,
        "status": status,
    }
    limits = {
        "max_false_fail_rate": max_false_fail,
        "max_false_pass_rate": max_false_pass,
        "max_inconclusive_rate": max_inconclusive,
        "max_invalid_evidence_rate": max_invalid_evidence,
        "min_cases": min_cases,
    }
    changes = {key: value for key, value in fields.items() if value is not None}
    changes["thresholds"] = {key: value for key, value in limits.items() if value is not None}
    with boundary():
        service, _ = _service()
        suite = service.update_suite(actor_from(author), suite_id, changes)
    typer.echo(f"suite {suite.id} atualizada ({suite.status})")


@suite_app.command("archive")
def suite_archive(suite_id: Annotated[str, typer.Argument()], author: Author = None) -> None:
    """Arquiva a suite; ela deixa de rodar."""
    with boundary():
        service, _ = _service()
        service.archive_suite(actor_from(author), suite_id)
    typer.echo(f"suite {suite_id} arquivada")


@suite_app.command("show")
def suite_show(suite_id: Annotated[str, typer.Argument()]) -> None:
    """Mostra a suite e a contagem de casos por status."""
    with boundary():
        service, _ = _service()
        suite, counts = service.get_suite(suite_id)
    document = {"suite": suite.model_dump(mode="json"), "cases": counts}
    typer.echo(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), nl=False)


@suite_app.command("list")
def suite_list() -> None:
    """Lista as suites."""
    with boundary():
        service, _ = _service()
        suites = service.list_suites()
    for suite in suites:
        mandates = ", ".join(suite.mandate_ids)
        typer.echo(f"{suite.id}  [{suite.status}]  {suite.name}  ({mandates})")


# -- case ------------------------------------------------------------------


@case_app.command("add")
def case_add(
    suite: Annotated[str, typer.Option()],
    snapshot: Annotated[Path, typer.Option(help="Snapshot YAML da issue.")],
    tag: Annotated[list[str] | None, typer.Option(help="Tag (repita a opção).")] = None,
    author: Author = None,
) -> None:
    """Propõe um caso (status proposed)."""
    with boundary():
        service, _ = _service()
        case = service.add_case(actor_from(author), suite, load_snapshot(snapshot), tag or [])
    typer.echo(f"caso {case.id} proposto em {suite}")


def _case_event(event: CaseEvent):
    def command(case_id: Annotated[str, typer.Argument()], author: Author = None) -> None:
        with boundary():
            service, _ = _service()
            case = service.transition_case(actor_from(author), case_id, event)
        typer.echo(f"caso {case.id}: {case.status}")

    command.__doc__ = f"Aplica '{event}' ao caso (owners da suite)."
    return command


for _event in ("accept", "reject", "retire"):
    case_app.command(_event)(_case_event(_event))


# -- label -----------------------------------------------------------------


@gabarito_app.command("label")
def label(
    case_id: Annotated[str, typer.Argument()],
    mandate: Annotated[str, typer.Option()],
    verdict: Verdict,
    rationale: Annotated[str, typer.Option()],
    author: Author = None,
) -> None:
    """Rotula um caso para um Mandate; rotular de novo substitui o seu rótulo anterior."""
    with boundary():
        service, _ = _service()
        created = service.label(actor_from(author), case_id, mandate, verdict, rationale)
    replaced = f" (substitui {created.supersedes})" if created.supersedes else ""
    typer.echo(f"rótulo {created.id}: {case_id} {mandate} = {verdict}{replaced}")


# -- critique --------------------------------------------------------------


@critique_app.command("open")
def critique_open(
    target: Annotated[str, typer.Option(help="Alvo no formato tipo:id, ex.: label:abc123.")],
    kind: Annotated[CritiqueKind, typer.Option()],
    body: Annotated[str, typer.Option()],
    proposed: Annotated[FindingStatus | None, typer.Option()] = None,
    suite: Annotated[str | None, typer.Option(help="Obrigatório se o alvo é mandate.")] = None,
    author: Author = None,
) -> None:
    """Abre uma crítica a uma suite, caso, rótulo ou Mandate."""
    with boundary():
        target_kind, _, target_id = target.partition(":")
        if target_kind not in get_args(CritiqueTarget) or not target_id:
            raise DomainError("--target deve ser suite:ID, case:ID, label:ID ou mandate:ID")
        service, _ = _service()
        critique = service.open_critique(
            actor_from(author), target_kind, target_id, kind, body, proposed, suite
        )
    typer.echo(f"crítica {critique.id} aberta em {critique.suite_id}")


@critique_app.command("resolve")
def critique_resolve(
    critique_id: Annotated[str, typer.Argument()],
    accept: Annotated[bool, typer.Option("--accept/--reject")],
    note: Annotated[str, typer.Option()],
    author: Author = None,
) -> None:
    """Aceita ou rejeita uma crítica (owners da suite; nota obrigatória)."""
    with boundary():
        service, _ = _service()
        critique = service.resolve_critique(actor_from(author), critique_id, accept, note)
    typer.echo(f"crítica {critique.id}: {critique.status}")


@critique_app.command("list")
def critique_list(
    suite: Annotated[str | None, typer.Option()] = None,
    status: Annotated[CritiqueStatus | None, typer.Option()] = None,
) -> None:
    """Lista críticas, com filtro por suite e status."""
    with boundary():
        service, _ = _service()
        critiques = service.list_critiques(suite, status)
    for item in critiques:
        proposed = f" -> {item.proposed_verdict}" if item.proposed_verdict else ""
        typer.echo(
            f"{item.id} [{item.status}] {item.kind}{proposed} {item.target}:{item.target_id} "
            f"por {item.author}: {item.body}"
        )


# -- medir -----------------------------------------------------------------


@gabarito_app.command("agreement")
def agreement_command(suite: Annotated[str, typer.Option()]) -> None:
    """Concordância entre autores nos casos aceitos."""
    with boundary():
        service, _ = _service()
        report = service.agreement(suite)
    typer.echo(render_agreement(report))


@gabarito_app.command("run")
def run_command(
    suite: Annotated[str, typer.Option()],
    fake: Annotated[
        bool,
        typer.Option(
            "--fake",
            help="Avaliador heurístico e, em agente gerador, o gerador fake: sem LLM.",
        ),
    ] = False,
) -> None:
    """Roda o workflow do agente da suite em cada caso aceito, até antes de abrir proposta, e
    compara os achados com os rótulos (agente gerador: as regras sobre o artefato gerado);
    grava o EvalRun e sai com 1 se o gate falhar."""
    with boundary():
        service, config = _service()
        agent = agent_registry(config).get(service.get_suite(suite)[0].agent_id)
        evaluator = build_evaluator(config, fake, os.environ, agent)
        generator = (
            build_generator(config, fake, os.environ, agent) if agent.flow == "generation" else None
        )
        measure = AgentMeasure(agent, evaluator, generator, config.generation)
        run = service.run_suite(suite, measure, _git_sha())
    typer.echo(render_run(run))
    if not run.metrics.gate.passed:
        raise typer.Exit(EXIT_GATE_FAILED)


@gabarito_app.command("report")
def report_command(
    run_id: Annotated[str | None, typer.Argument()] = None,
    suite: Annotated[str | None, typer.Option()] = None,
    last: Annotated[bool, typer.Option("--last")] = False,
) -> None:
    """Mostra um run: por id, ou o último da suite com --suite S --last."""
    with boundary():
        if bool(run_id) == bool(suite and last):
            raise DomainError("use RUN_ID ou --suite S --last")
        service, _ = _service()
        run = service.get_run(run_id) if run_id else service.last_run(suite)
    typer.echo(render_run(run))


# -- YAML ------------------------------------------------------------------


@gabarito_app.command("import")
def import_command(
    path: Annotated[Path, typer.Argument(help="Arquivo YAML do gabarito.")],
    author: Author = None,
) -> None:
    """Importa suite, casos, rótulos e críticas; só insere o que falta.

    Owner da suite restaura o arquivo como veio. Não-owner propõe, rotula e critica em nome
    próprio, como nos comandos case add, label e critique open.
    """
    with boundary():
        actor = actor_from(author)
        service, _ = _service()
        summary = service.import_bundle(actor, load_bundle(path))
    created = "criada" if summary.suite_created else "já existia"
    typer.echo(
        f"suite {created}; inseridos: {summary.cases} caso(s), {summary.labels} rótulo(s), "
        f"{summary.critiques} crítica(s); já existentes: {summary.skipped}"
    )


@gabarito_app.command("export")
def export_command(suite: Annotated[str, typer.Option()]) -> None:
    """Imprime o gabarito em YAML (redirecione para um arquivo)."""
    with boundary():
        service, _ = _service()
        bundle = service.export_bundle(suite)
    typer.echo(dump_bundle(bundle), nl=False)
