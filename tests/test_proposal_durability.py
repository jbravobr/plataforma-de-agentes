"""Worker morto no meio do run de proposta, no padrão do teste de durabilidade da fase 2: um
processo de worker de verdade trava num ponto, é morto, o lease vence e outro worker termina."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from builders import user_id
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_worker import wait_for
from workers import CONFIG, ROOT, counting_write, worker_settings

from plataforma.db import make_engine
from plataforma.evaluation.ports import SnapshotOverlay
from plataforma.proposals.repository import Proposals
from plataforma.proposals.store import ProposalRow
from plataforma.proposals.writers import SnapshotFieldWriter
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, ProposalInput
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres


def now() -> datetime:
    return datetime.now(UTC)


@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def queue(engine):
    return RunQueue(engine, clock=now, lease=timedelta(seconds=1), max_attempts=3)


@pytest.fixture
def book(engine, queue):
    return Proposals(engine, queue, clock=now, ttl=timedelta(hours=24))


@pytest.fixture
def ana(engine):
    return user_id(engine, "ana")


@pytest.fixture
def overlay(tmp_path):
    return tmp_path / "jira-local"


@pytest.fixture
def drain(db_url, overlay):
    def run() -> None:
        with open_worker(worker_settings(db_url, snapshot_write_dir=overlay), CONFIG, {}) as w:
            while w.run_once():
                pass

    return run


@pytest.fixture
def requested(queue, ana, drain):
    """Avaliação de PSR-431 concluída (ARQ-014 fail) e o pedido de proposta na fila."""
    source, _ = queue.enqueue(
        ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-431"), "origem"
    )
    drain()
    job = ProposalInput(
        agent_id="solution_architect",
        issue_key="PSR-431",
        source_run_id=source.id,
        mandate_id="ARQ-014",
    )
    run, _ = queue.enqueue(ana, job, "proposta")
    return run


def kill_at(db_url, overlay, marker, stage: str) -> None:
    doomed = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "tests" / "workers.py"),
            db_url,
            str(marker),
            stage,
            str(overlay),
        ],
        cwd=ROOT,
    )
    try:
        wait_for(marker.exists, 60, f"o worker condenado chegar a {stage}")
    finally:
        doomed.kill()
        doomed.wait()


def survive_until(db_url, overlay, queue, run_id, statuses: set[str]) -> None:
    with open_worker(worker_settings(db_url, snapshot_write_dir=overlay), CONFIG, {}) as survivor:

        def done() -> bool:
            survivor.run_once()
            return queue.get(run_id).status in statuses

        wait_for(done, 30, "o worker sobrevivente terminar o run")


def timeline(queue, run_id):
    return [(e.kind, e.node, e.detail.get("attempt")) for e in queue.events(run_id)]


def test_worker_killed_after_the_put_reconciles_and_never_puts_twice(
    db_url, overlay, queue, book, ana, requested, drain, tmp_path, monkeypatch
):
    drain()
    proposal = book.get(queue.get(requested.id).proposal_id)
    book.approve(proposal.id, ana, proposal.payload_hash)
    puts = tmp_path / "puts.log"

    kill_at(db_url, overlay, tmp_path / "put-done", "write")

    assert puts.read_text("utf-8").splitlines() == ["PUT PSR-431 description"]
    assert book.get(proposal.id).status == "writing"
    monkeypatch.setattr(SnapshotFieldWriter, "write", counting_write(puts))
    survive_until(db_url, overlay, queue, requested.id, {"succeeded", "failed"})

    assert puts.read_text("utf-8").splitlines() == ["PUT PSR-431 description"]
    applied = book.get(proposal.id)
    assert (applied.status, applied.error_code) == ("applied", None)
    assert SnapshotOverlay(overlay).fields("PSR-431") == {"description": proposal.payload.value}
    done = queue.get(requested.id)
    assert (done.status, done.attempts) == ("succeeded", 3)
    assert timeline(queue, requested.id)[-7:] == [
        ("queued", None, 1),
        ("started", None, 2),
        ("node_finished", "await_approval", 2),
        ("requeued", None, 2),
        ("started", None, 3),
        ("node_finished", "write", 3),
        ("succeeded", None, 3),
    ]


def test_worker_killed_before_the_open_checkpoint_keeps_one_proposal(
    db_url, overlay, engine, queue, requested, tmp_path
):
    kill_at(db_url, overlay, tmp_path / "opened", "open")

    with Session(engine) as session:
        first = session.scalars(select(ProposalRow.id).where(ProposalRow.run_id == requested.id))
        assert len(first.all()) == 1
    survive_until(db_url, overlay, queue, requested.id, {"waiting", "failed"})

    with Session(engine) as session:
        rows = session.scalars(select(ProposalRow).where(ProposalRow.run_id == requested.id)).all()
    assert len(rows) == 1
    waiting = queue.get(requested.id)
    assert (waiting.status, waiting.attempts, waiting.proposal_id) == ("waiting", 2, rows[0].id)
    assert timeline(queue, requested.id) == [
        ("queued", None, None),
        ("started", None, 1),
        ("node_finished", "load_base", 1),
        ("node_finished", "draft", 1),
        ("node_finished", "check_draft", 1),
        ("requeued", None, 1),
        ("started", None, 2),
        ("node_finished", "open_proposal", 2),
        ("waiting", None, 2),
    ]
