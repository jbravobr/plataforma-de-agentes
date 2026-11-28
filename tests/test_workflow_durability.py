"""Worker morto no meio de um workflow, no padrão de test_proposal_durability: um processo de
worker de verdade trava no segundo passo, é morto, o lease vence e outro worker termina sem
repetir o passo concluído nem os nós já salvos do passo interrompido."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from builders import user_id
from test_worker import wait_for
from workers import CONFIG, ROOT, with_workflows, worker_settings

from plataforma.db import make_engine
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import WorkflowRunInput
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres

TWO_EVALUATIONS = """[workflow]
id = "duas"
version = "1.0.0"
name = "Duas avaliações"
description = "DoR e, se pronta, arquitetura."

[[steps]]
id = "dor"
agent = "definition_of_ready"

[[steps]]
id = "sa"
agent = "solution_architect"
when = "step.dor.overall in [pass]"
"""
READY = "PSR-601"
"""Issue do snapshot de eval/seed que passa na DoR e no Arquiteto de Soluções."""


@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


def timeline(queue, run_id):
    return [(e.kind, e.node, e.detail.get("attempt")) for e in queue.events(run_id)]


def test_a_killed_worker_resumes_the_workflow_without_repeating_a_finished_step(
    db_url, engine, tmp_path
):
    directory = tmp_path / "workflows"
    directory.mkdir()
    (directory / "duas.toml").write_text(TWO_EVALUATIONS, "utf-8")
    queue = RunQueue(
        engine, clock=lambda: datetime.now(UTC), lease=timedelta(seconds=1), max_attempts=3
    )
    job = WorkflowRunInput(workflow_id="duas", issue_key=READY)
    run, _ = queue.enqueue(user_id(engine, "ana"), job, "duas-1")
    marker = tmp_path / "architecture"
    doomed = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "tests" / "workers.py"),
            db_url,
            str(marker),
            "architecture",
            "",
            str(directory),
        ],
        cwd=ROOT,
    )
    try:
        wait_for(marker.exists, 60, "o worker condenado chegar à avaliação de arquitetura")
    finally:
        doomed.kill()
        doomed.wait()

    _, children = queue.steps_of(run.id)
    assert (children["dor"].status, children["sa"].status) == ("succeeded", "running")
    config = with_workflows(CONFIG, directory)
    with open_worker(worker_settings(db_url), config, {}) as survivor:

        def done() -> bool:
            survivor.run_once()
            return queue.get(run.id).status in {"succeeded", "failed"}

        wait_for(done, 30, "o worker sobrevivente terminar o workflow")

    finished = queue.get(run.id)
    assert (finished.status, finished.attempts) == ("succeeded", 2)
    records, children = queue.steps_of(run.id)
    assert {step: record["status"] for step, record in records.items()} == {
        "dor": "succeeded",
        "sa": "succeeded",
    }
    assert timeline(queue, run.id) == [
        ("queued", None, None),
        ("started", None, 1),
        ("node_finished", "dor", 1),
        ("requeued", None, 1),
        ("started", None, 2),
        ("node_finished", "sa", 2),
        ("succeeded", None, 2),
    ]
    assert [
        (node, attempt)
        for kind, node, attempt in timeline(queue, children["dor"].id)
        if kind == "node_finished"
    ] == [("load_issue", 1), ("select_mandates", 1), ("evaluate", 1), ("validate", 1)]
    assert [
        (node, attempt)
        for kind, node, attempt in timeline(queue, children["sa"].id)
        if kind == "node_finished"
    ] == [
        ("load_issue", 1),
        ("select_mandates", 1),
        ("evaluate", 2),
        ("validate", 2),
    ]
    assert children["sa"].evaluation.overall == "pass"
