import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from builders import snapshot, user_id
from sqlalchemy import select
from sqlalchemy.orm import Session

from plataforma.db import make_engine
from plataforma.domain import DomainError
from plataforma.evaluation.types import Evaluation
from plataforma.runs.queue import IdempotencyConflictError, RunQueue
from plataforma.runs.store import RunRow
from plataforma.runs.types import (
    AgentRunInput,
    Failed,
    ProposalInput,
    Succeeded,
    Waiting,
    request_hash,
)

pytestmark = pytest.mark.postgres

JOB = AgentRunInput(agent_id="solution_architect", issue_key="PSR-431")
LEASE = timedelta(seconds=30)
EVALUATION = Evaluation(
    issue_key="PSR-431",
    overall="pass",
    overall_reason=None,
    findings=[],
    mandates_used=[],
    model_alias="fake",
    prompt_version="v",
    snapshot_hash="h",
)
DONE = Succeeded(
    evaluation=EVALUATION,
    snapshot=snapshot("PSR-431", description="x"),
    model_alias="fake",
    prompt_version="v",
)


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 27, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def queue(engine, clock):
    return RunQueue(engine, clock=clock, lease=LEASE, max_attempts=2)


@pytest.fixture
def ana(engine):
    return user_id(engine, "ana")


def kinds(queue, run_id):
    return [event.kind for event in queue.events(run_id)]


def test_same_key_and_request_returns_the_same_run(queue, ana):
    first, created = queue.enqueue(ana, JOB, "k1")
    again, created_again = queue.enqueue(ana, JOB, "k1")

    assert (created, created_again) == (True, False)
    assert again == first
    assert (first.status, first.attempts, first.thread_id != first.id) == ("queued", 0, True)
    assert kinds(queue, first.id) == ["queued"]


def test_same_key_with_another_request_is_a_conflict(queue, ana):
    queue.enqueue(ana, JOB, "k1")

    with pytest.raises(IdempotencyConflictError, match="k1 já foi usada com outro pedido"):
        queue.enqueue(ana, JOB.model_copy(update={"issue_key": "PSR-1"}), "k1")


def test_idempotency_key_is_per_user_and_optional(queue, engine, ana):
    bia = user_id(engine, "bia")

    mine, _ = queue.enqueue(ana, JOB, "k1")
    hers, created = queue.enqueue(bia, JOB, "k1")
    loose = {queue.enqueue(ana, JOB, None)[0].id for _ in range(2)}

    assert created and hers.id != mine.id
    assert len(loose) == 2


def test_claim_takes_the_oldest_queued_run_once(queue, clock, ana):
    first, _ = queue.enqueue(ana, JOB, "k1")
    clock.advance(timedelta(seconds=1))
    second, _ = queue.enqueue(ana, JOB, "k2")

    claims = [queue.claim(), queue.claim(), queue.claim()]

    assert [claim.run.id for claim in claims[:2]] == [first.id, second.id]
    assert claims[2] is None
    run = claims[0].run
    assert (run.status, run.attempts, claims[0].attempt) == ("running", 1, 1)
    assert run.lease_until == clock.now + LEASE
    assert run.started_at == clock.now


def test_heartbeat_extends_the_lease(queue, clock, ana):
    queue.enqueue(ana, JOB, "k1")
    claim = queue.claim()
    clock.advance(timedelta(seconds=20))

    assert queue.heartbeat(claim)
    clock.advance(timedelta(seconds=20))

    assert queue.reap_expired() == []
    assert queue.get(claim.run.id).lease_until == clock.now - timedelta(seconds=20) + LEASE


def test_expired_lease_requeues_then_gives_up_as_worker_lost(queue, clock, ana):
    run, _ = queue.enqueue(ana, JOB, "k1")
    queue.claim()
    clock.advance(LEASE + timedelta(seconds=1))

    assert queue.reap_expired() == [(run.id, "queued")]
    retry = queue.claim()
    assert retry.attempt == 2
    clock.advance(LEASE + timedelta(seconds=1))

    assert queue.reap_expired() == [(run.id, "failed")]
    lost = queue.get(run.id)
    assert (lost.status, lost.error_code, lost.finished_at) == ("failed", "worker_lost", clock.now)
    assert kinds(queue, run.id) == ["queued", "started", "requeued", "started", "failed"]


def test_a_resumed_run_gets_the_whole_attempt_budget_again(queue, engine, clock, ana):
    """Um run de proposta gasta tentativas antes de esperar a decisão, inclusive por worker
    morto; depois de retomado, a escrita tem de novo max_attempts claims até worker_lost."""
    run, _ = queue.enqueue(ana, JOB, "k1")
    queue.claim()
    clock.advance(LEASE + timedelta(seconds=1))
    queue.reap_expired()
    before_wait = queue.claim()
    queue.finish(before_wait, Waiting(proposal_id=uuid4(), model_alias="m", prompt_version="v"))
    with Session(engine) as session, session.begin():
        assert queue.settle_waiting(session, run.id, "resume")

    for attempt, status in ((3, "queued"), (4, "failed")):
        assert queue.claim().attempt == attempt
        clock.advance(LEASE + timedelta(seconds=1))
        assert queue.reap_expired() == [(run.id, status)]

    assert queue.get(run.id).error_code == "worker_lost"


def test_late_worker_cannot_overwrite_the_new_owner(queue, clock, ana):
    run, _ = queue.enqueue(ana, JOB, "k1")
    stale = queue.claim()
    clock.advance(LEASE + timedelta(seconds=1))
    queue.reap_expired()
    current = queue.claim()

    assert not queue.heartbeat(stale)
    assert not queue.record_node(stale, "load_issue", 5)
    assert not queue.finish(stale, Failed(error_code="internal_error"))
    assert queue.finish(current, DONE)
    assert not queue.finish(current, DONE)

    done = queue.get(run.id)
    assert (done.status, done.error_code, done.evaluation) == ("succeeded", None, EVALUATION)
    assert kinds(queue, run.id).count("succeeded") == 1


def test_finish_records_failure_code(queue, ana):
    run, _ = queue.enqueue(ana, JOB, "k1")
    claim = queue.claim()

    queue.finish(claim, Failed(error_code="issue_not_found"))

    failed = queue.get(run.id)
    assert (failed.status, failed.error_code, failed.lease_until) == (
        "failed",
        "issue_not_found",
        None,
    )
    assert queue.events(run.id)[-1].detail == {"attempt": 1, "error_code": "issue_not_found"}


def test_only_queued_runs_can_be_cancelled(queue, ana):
    run, _ = queue.enqueue(ana, JOB, "k1")
    other, _ = queue.enqueue(ana, JOB, "k2")

    assert queue.cancel(run.id).status == "cancelled"
    assert queue.claim().run.id == other.id
    with pytest.raises(DomainError, match="execução em running não aceita cancel"):
        queue.cancel(other.id)


def proposal_job(source_id, mandate_id="ARQ-014") -> ProposalInput:
    return ProposalInput(
        agent_id="solution_architect",
        issue_key="PSR-431",
        source_run_id=source_id,
        mandate_id=mandate_id,
    )


def test_a_finding_has_at_most_one_live_proposal_run(queue, ana):
    source, _ = queue.enqueue(ana, JOB, "origem")
    first, _ = queue.enqueue(ana, proposal_job(source.id), "p1")

    twin, created = queue.enqueue(ana, proposal_job(source.id), "p2")
    other, other_created = queue.enqueue(ana, proposal_job(source.id, "ARQ-021"), "p3")
    queue.cancel(first.id)
    after, after_created = queue.enqueue(ana, proposal_job(source.id), "p4")

    assert (twin, created) == (first, False)
    assert other_created and other.id != first.id
    assert after_created and after.id not in (first.id, other.id)


def test_a_request_waits_for_another_one_on_the_same_finding(queue, engine, ana):
    """O pedido trava o run de origem: enquanto outro pedido para o mesmo achado não termina,
    este espera, e depois acha o run que o outro abriu em vez de abrir um segundo."""
    source, _ = queue.enqueue(ana, JOB, "origem")
    job = proposal_job(source.id)
    first_id = uuid4()
    with ThreadPoolExecutor(1) as pool:
        with Session(engine) as session, session.begin():
            session.execute(
                select(RunRow.id).where(RunRow.id == source.id).with_for_update(key_share=True)
            )
            later = pool.submit(queue.enqueue, ana, job, "p2")
            time.sleep(0.3)
            assert not later.done()
            session.add(
                RunRow(
                    id=first_id,
                    thread_id=uuid4(),
                    requested_by=ana,
                    idempotency_key="p1",
                    request_hash=request_hash(job),
                    status="queued",
                    attempts=0,
                    created_at=datetime.now(UTC),
                    **job.model_dump(),
                )
            )
        run, created = later.result(timeout=10)

    assert (run.id, created) == (first_id, False)
