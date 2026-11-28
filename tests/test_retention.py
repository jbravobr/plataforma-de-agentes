"""Retenção com relógio controlado: o conteúdo de run e de proposta final sai depois de
`payload_days`, a auditoria depois de `audit_days`, e a varredura roda uma vez por dia."""

from datetime import timedelta

import pytest
from builders import as_user, user_id
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from test_api_runs import done_run, start  # noqa: F401
from test_page_proposals import ATTACHMENT, PAYLOAD, waiting
from test_run_queue import LEASE, Clock
from test_workflow_run import Lab, step, workflow

from plataforma.audit import FindingAuditRow, ProposalAuditRow
from plataforma.budget import LlmUsageRow, usage_row
from plataforma.config import RetentionConfig
from plataforma.db import make_engine, sqlalchemy_url
from plataforma.evaluation.ports import Usage
from plataforma.proposals.repository import Proposals
from plataforma.retention import SWEEP_LOCK, Retention
from plataforma.runs.queue import RunQueue
from plataforma.runs.store import RunEventRow, RunRow
from plataforma.runs.types import AgentRunInput
from plataforma.runs.worker import Worker

pytestmark = pytest.mark.postgres

DAY = timedelta(days=1)
CONFIG = RetentionConfig(audit_days=365, payload_days=90)


def count(engine, table, *where) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(table).where(*where))


def checkpoints(engine, thread_id) -> tuple[int, int]:
    """Linhas de checkpoint do thread: todas e só as dos subgrafos (namespace não vazio)."""
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE checkpoint_ns <> '') "
                "FROM checkpoints WHERE thread_id = :thread"
            ),
            {"thread": str(thread_id)},
        ).one()


@pytest.fixture
def evaluated(db_url, tmp_path):
    """Workflow de dois passos de avaliação concluído: o pai, os dois filhos e a auditoria."""
    flow = workflow(
        "avaliacoes",
        step("dor", "definition_of_ready"),
        step("arquitetura", "solution_architect"),
    )
    lab = Lab(db_url, tmp_path, {"avaliacoes": flow})
    parent_id = lab.start("avaliacoes")
    yield lab, parent_id
    lab.engine.dispose()


def test_run_payload_stays_on_day_90_and_goes_on_day_91_while_the_audit_stays(evaluated):
    lab, parent_id = evaluated
    engine = lab.engine
    parent = lab.queue.get(parent_id)
    _, children = lab.steps(parent_id)
    runs = [parent_id, *(child.id for child in children.values())]
    audited = count(engine, FindingAuditRow)
    assert parent.status == "succeeded" and audited > 0
    assert all(child.evaluation is not None for child in children.values())
    assert checkpoints(engine, parent.thread_id)[1] > 0
    finished = [lab.queue.get(run_id).finished_at for run_id in runs]
    first, ended = min(finished), max(finished)
    retention = Retention(engine, CONFIG, lambda: ended)

    assert retention.sweep(first + 90 * DAY).purged_runs == 0
    assert count(engine, RunEventRow, RunEventRow.run_id.in_(runs)) > 0

    report = retention.sweep(ended + 91 * DAY)

    assert report.purged_runs == 3
    for run_id in runs:
        run = lab.queue.get(run_id)
        assert (run.evaluation, run.snapshot) == (None, None)
        assert run.payload_purged_at == ended + 91 * DAY
        assert run.status == "succeeded"
    assert lab.queue.get(parent_id).definition == parent.definition
    assert count(engine, RunEventRow, RunEventRow.run_id.in_(runs)) == 0
    assert checkpoints(engine, parent.thread_id) == (0, 0)
    for child in children.values():
        assert checkpoints(engine, child.thread_id) == (0, 0)
    assert count(engine, FindingAuditRow) == audited
    records, _ = lab.steps(parent_id)
    assert {record["status"] for record in records.values()} == {"succeeded"}


def test_audit_and_usage_rows_stay_on_day_364_and_go_on_day_366(evaluated):
    lab, _ = evaluated
    engine = lab.engine
    with Session(engine) as session, session.begin():
        created = session.scalar(select(func.max(FindingAuditRow.created_at)))
        usage = Usage(input_tokens=10, output_tokens=5)
        session.add(usage_row("solution_architect", "avaliacao-padrao", usage, created))
    audited = count(engine, FindingAuditRow)
    retention = Retention(engine, CONFIG, lambda: created)

    kept = retention.sweep(created + 364 * DAY)
    assert kept.deleted == {"finding_audit": 0, "proposal_audit": 0, "llm_usage": 0}
    assert (count(engine, FindingAuditRow), count(engine, LlmUsageRow)) == (audited, 1)

    gone = retention.sweep(created + 366 * DAY)
    assert gone.deleted == {"finding_audit": audited, "proposal_audit": 0, "llm_usage": 1}
    assert (count(engine, FindingAuditRow), count(engine, LlmUsageRow)) == (0, 0)


def test_a_final_proposal_loses_attachments_and_base_text_but_keeps_the_payload(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)
    proposals = Proposals(engine, queue, clock=clock, ttl=LEASE * 1000)
    ana, bia = user_id(engine, "ana"), user_id(engine, "bia")
    applied = waiting(queue, proposals, ana, key="g1")
    pending = waiting(queue, proposals, ana, key="g2")
    proposals.approve(applied, bia, PAYLOAD.payload_hash())
    proposals.begin_write(applied)
    proposals.finish(applied, "applied", page_url="https://confluence/pages/7")
    opened = clock.now
    retention = Retention(engine, CONFIG, clock)

    retention.sweep(opened + 90 * DAY)
    assert proposals.get(applied).attachments == [ATTACHMENT]
    report = retention.sweep(opened + 91 * DAY)

    purged = proposals.get(applied)
    assert report.purged_proposals == 1
    assert (purged.attachments, purged.base_text) == ([], None)
    assert purged.payload_purged_at == opened + 91 * DAY
    assert (purged.payload, purged.payload_hash) == (PAYLOAD, PAYLOAD.payload_hash())
    assert (purged.status, purged.page_url) == ("applied", "https://confluence/pages/7")
    assert proposals.get(pending).attachments == [ATTACHMENT]
    assert proposals.get(pending).payload_purged_at is None
    assert count(engine, ProposalAuditRow) == 1
    engine.dispose()


def test_runs_that_have_not_ended_keep_their_payload(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE * 1000, max_attempts=3)
    ana = user_id(engine, "ana")
    queue.enqueue(ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-1"), "a")
    queue.enqueue(ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-2"), "b")
    queue.claim()

    report = Retention(engine, CONFIG, clock).sweep(clock.now + 400 * DAY)

    assert report.purged_runs == 0
    assert count(engine, RunRow, RunRow.payload_purged_at.is_not(None)) == 0
    engine.dispose()


def test_the_sweep_runs_once_a_day_and_one_worker_at_a_time(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    retention = Retention(engine, CONFIG, clock)
    other = create_engine(sqlalchemy_url(db_url))

    with other.connect() as connection, connection.begin():
        connection.execute(select(func.pg_advisory_xact_lock(SWEEP_LOCK)))
        assert retention.sweep(clock.now) is None

    assert retention.sweep(clock.now) is not None
    assert retention.sweep(clock.now + timedelta(hours=1)) is None
    assert retention.sweep(clock.now + DAY) is not None
    other.dispose()
    engine.dispose()


def test_the_worker_asks_for_the_sweep_at_most_every_ten_minutes(db_url, monkeypatch):
    engine = make_engine(db_url)
    clock = Clock()
    retention = Retention(engine, CONFIG, clock)
    asked = []
    monkeypatch.setattr(retention, "sweep", lambda now: asked.append(now))
    worker = Worker(_EmptyQueue(), {}, heartbeat_every=1, retention=retention)

    worker.run_once()
    clock.advance(timedelta(minutes=9))
    worker.run_once()
    clock.advance(timedelta(minutes=1))
    worker.run_once()

    assert len(asked) == 2
    engine.dispose()


class _EmptyQueue:
    def reap_expired(self):
        return []

    def claim(self):
        return None


def test_the_api_shows_when_the_content_expired_and_refuses_feedback(api, done_run, db_url):  # noqa: F811
    engine = make_engine(db_url)
    with Session(engine) as session:
        ended = session.scalar(select(RunRow.finished_at).where(RunRow.id == done_run))
    Retention(engine, CONFIG, lambda: ended).sweep(ended + 91 * DAY)
    engine.dispose()

    run = api.get(f"/api/v1/runs/{done_run}", headers=as_user("ana")).json()
    listed = api.get("/api/v1/runs", headers=as_user("ana")).json()["items"]
    feedback = api.post(
        f"/api/v1/runs/{done_run}/findings/ARQ-014/feedback",
        json={"agree": True},
        headers=as_user("ana"),
    )

    assert run["payload_purged_at"] is not None
    assert (run["evaluation"], run["snapshot"], run["overall"]) == (None, None, None)
    assert [item["payload_purged_at"] for item in listed] == [run["payload_purged_at"]]
    assert (feedback.status_code, feedback.json()["code"]) == (409, "payload_expired")
    assert api.get(f"/api/v1/runs/{done_run}/events", headers=as_user("ana")).json() == []
