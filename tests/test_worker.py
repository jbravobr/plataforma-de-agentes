import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

import pytest
from builders import user_id
from workers import AGENT_IDS, CONFIG, OAUTH, ROOT, worker_settings

from plataforma.db import make_engine
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.evaluation.types import MandateScope
from plataforma.gabarito.bundle import load_bundle
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.jira.fields import load_fields_config
from plataforma.mandates.repository import Mandates
from plataforma.mandates.types import MandateDraft
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, SuiteEvalInput
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres

NODES = ["load_issue", "select_mandates", "evaluate", "validate"]


@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def queue(engine):
    return RunQueue(
        engine, clock=lambda: datetime.now(UTC), lease=timedelta(seconds=1), max_attempts=3
    )


@pytest.fixture
def ana(engine):
    return user_id(engine, "ana")


def agent_job(issue_key: str) -> AgentRunInput:
    return AgentRunInput(agent_id="solution_architect", issue_key=issue_key)


def timeline(queue, run_id) -> list[tuple[str, str | None, int | None]]:
    return [(e.kind, e.node, e.detail.get("attempt")) for e in queue.events(run_id)]


def test_worker_runs_the_graph_and_records_each_node(db_url, queue, ana):
    run, _ = queue.enqueue(ana, agent_job("PSR-431"), "k1")

    with open_worker(worker_settings(db_url), CONFIG, {}) as worker:
        assert worker.run_once()
        assert not worker.run_once()

    done = queue.get(run.id)
    assert (done.status, done.attempts, done.error_code) == ("succeeded", 1, None)
    assert done.evaluation.overall == "fail"
    assert done.snapshot.issue_key == "PSR-431"
    assert (done.model_alias, done.prompt_version, done.usage) == (
        "fake-heuristica",
        "heuristica-v1",
        None,
    )
    assert timeline(queue, run.id) == [
        ("queued", None, None),
        ("started", None, 1),
        *[("node_finished", node, 1) for node in NODES],
        ("succeeded", None, 1),
    ]


@pytest.mark.parametrize(
    ("overrides", "issue_key", "code"),
    [
        ({}, "PSR-999", "issue_not_found"),
        ({"jira_access": "oauth", **OAUTH}, "PSR-431", "jira_not_connected"),
    ],
)
def test_failures_end_the_run_with_a_stable_code(db_url, queue, ana, overrides, issue_key, code):
    run, _ = queue.enqueue(ana, agent_job(issue_key), "k1")

    with open_worker(worker_settings(db_url, **overrides), CONFIG, {}) as worker:
        worker.run_once()

    failed = queue.get(run.id)
    assert (failed.status, failed.error_code, failed.evaluation) == ("failed", code, None)


@pytest.mark.parametrize(
    ("agent", "cases", "models"),
    [
        ("solution_architect", 16, ("fake-heuristica", "heuristica-v1")),
        ("definition_of_ready", 16, ("fake-heuristica", "heuristica-v1")),
        ("architecture_diagrams", 8, ("fake-gerador", "architecture_diagrams@diagramas-v1-fake")),
        ("adr_writer", 8, ("fake-gerador", "adr_writer@adr-v1-fake")),
        ("dr_planner", 8, ("fake-gerador", "dr_planner@plano-dr-v1-fake")),
    ],
)
def test_suite_eval_job_records_the_eval_run_with_the_run_id(
    db_url, engine, queue, agent, cases, models
):
    service = GabaritoService(Store(engine), StaticCatalog.from_yaml(ROOT / "mandates"))
    service.import_bundle("arquitetura", load_bundle(ROOT / f"eval/seed/{agent}.yaml"))
    owner = user_id(engine, "arquitetura")
    job = SuiteEvalInput(agent_id=agent, suite_id=f"{agent}-smoke")
    run, _ = queue.enqueue(owner, job, None)

    with open_worker(worker_settings(db_url), CONFIG, {}) as worker:
        worker.run_once()

    done = queue.get(run.id)
    assert done.status == "succeeded"
    report = service.get_run(str(run.id))
    assert report.metrics.cases_scored == cases
    assert report.metrics.gate.passed
    assert (done.model_alias, done.prompt_version) == models
    generates = models[0] == "fake-gerador"
    assert report.model_alias == ("fake-gerador+fake-heuristica" if generates else models[0])


def test_an_approval_after_the_worker_started_enters_the_next_evaluation(
    db_url, engine, queue, ana
):
    mandates = Mandates(
        engine,
        clock=lambda: datetime.now(UTC),
        fields=load_fields_config(CONFIG.paths.jira_fields),
        agents=AGENT_IDS,
    )
    rule = MandateDraft(
        title="Resumo curto",
        text="O resumo cabe numa linha.",
        severity="guidance",
        scope=MandateScope(projects=["PSR"]),
        fields=["summary"],
        agents=["solution_architect"],
        valid_from=datetime(2026, 1, 1).date(),
        source="teste",
        owner="arquitetura",
    )
    before, _ = queue.enqueue(ana, agent_job("PSR-431"), "k1")

    with open_worker(worker_settings(db_url), CONFIG, {}) as worker:
        worker.run_once()
        mandates.create("ana", "ARQ-030", rule, owners=["bia"])
        shown = mandates.transition("ana", "ARQ-030", 1, "submit")
        mandates.transition("bia", "ARQ-030", 1, "approve", shown_updated_at=shown.updated_at)
        after, _ = queue.enqueue(ana, agent_job("PSR-431"), "k2")
        worker.run_once()

    used = [list(pair) for pair in queue.get(before.id).evaluation.mandates_used]
    assert used == [["ARQ-014", 3], ["ARQ-021", 2]]
    used = [list(pair) for pair in queue.get(after.id).evaluation.mandates_used]
    assert used == [["ARQ-014", 3], ["ARQ-021", 2], ["ARQ-030", 1]]


def wait_for(condition, timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"tempo esgotado esperando {what}")
        time.sleep(0.1)


def test_run_survives_a_killed_worker_and_succeeds_once(db_url, queue, ana, tmp_path):
    run, _ = queue.enqueue(ana, agent_job("PSR-431"), "k1")
    marker = tmp_path / "evaluate-started"
    doomed = subprocess.Popen(
        [sys.executable, str(ROOT / "tests" / "workers.py"), db_url, str(marker)],
        cwd=ROOT,
    )
    try:
        wait_for(marker.exists, 60, "o worker condenado entrar no nó evaluate")
    finally:
        doomed.kill()
        doomed.wait()

    with open_worker(worker_settings(db_url), CONFIG, {}) as survivor:

        def finished() -> bool:
            survivor.run_once()
            return queue.get(run.id).status in {"succeeded", "failed"}

        wait_for(finished, 30, "o worker sobrevivente terminar o run")

    done = queue.get(run.id)
    assert (done.status, done.attempts, done.error_code) == ("succeeded", 2, None)
    assert done.evaluation.overall == "fail"
    assert timeline(queue, run.id) == [
        ("queued", None, None),
        ("started", None, 1),
        ("node_finished", "load_issue", 1),
        ("node_finished", "select_mandates", 1),
        ("requeued", None, 1),
        ("started", None, 2),
        ("node_finished", "evaluate", 2),
        ("node_finished", "validate", 2),
        ("succeeded", None, 2),
    ]


def test_run_of_an_agent_missing_from_the_registry_fails_as_domain_rule(db_url, queue, ana):
    job = AgentRunInput(agent_id="agente_removido", issue_key="PSR-431")
    run, _ = queue.enqueue(ana, job, "k1")

    with open_worker(worker_settings(db_url), CONFIG, {}) as worker:
        worker.run_once()

    failed = queue.get(run.id)
    assert (failed.status, failed.error_code) == ("failed", "domain_rule")
