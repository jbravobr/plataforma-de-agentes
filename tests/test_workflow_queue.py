"""O run de workflow e os runs dos passos na fila: o passo nunca entra na fila nem tem lease,
é idempotente por (pai, passo), o orçamento de tentativas é o do pai, e o pai que termina não
deixa passo vivo."""

from datetime import timedelta

import pytest
from builders import user_id
from test_run_queue import LEASE, Clock

from plataforma.db import make_engine
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, Failed, Waiting, WorkflowRunInput

pytestmark = pytest.mark.postgres

WORKFLOW = WorkflowRunInput(workflow_id="w", issue_key="PSR-1", options={"adr": {}})
STEP = AgentRunInput(agent_id="definition_of_ready", issue_key="PSR-1")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def queue(db_url, clock):
    engine = make_engine(db_url)
    yield RunQueue(engine, clock=clock, lease=LEASE, max_attempts=2)
    engine.dispose()


@pytest.fixture
def parent(queue, db_url):
    engine = make_engine(db_url)
    ana = user_id(engine, "ana")
    engine.dispose()
    queue.enqueue(ana, WORKFLOW, "w-1")
    return queue.claim()


def test_a_step_is_created_running_once_and_is_never_claimed_nor_leased(queue, parent):
    first = queue.start_step(parent.run, "dor", STEP)
    again = queue.start_step(parent.run, "dor", STEP)

    assert again.id == first.id
    assert (first.status, first.lease_until, first.parent_run_id, first.step_id) == (
        "running",
        None,
        parent.run.id,
        "dor",
    )
    assert first.requested_by == parent.run.requested_by
    assert queue.claim() is None
    assert queue.get(parent.run.id).job == WORKFLOW


def test_the_attempt_budget_is_the_workflow_one_and_a_lost_workflow_ends_its_steps(
    queue, parent, clock
):
    step = queue.start_step(parent.run, "dor", STEP)

    clock.advance(LEASE + timedelta(seconds=1))
    assert queue.reap_expired() == [(parent.run.id, "queued")]
    assert queue.get(step.id).status == "running"
    again = queue.claim()
    clock.advance(LEASE + timedelta(seconds=1))

    assert queue.reap_expired() == [(parent.run.id, "failed")]
    lost = queue.get(step.id)
    assert (again.attempt, lost.status, lost.error_code) == (2, "failed", "worker_lost")


def test_a_workflow_that_fails_fails_its_running_step_with_its_error(queue, parent):
    step = queue.start_step(parent.run, "dor", STEP)

    queue.finish(parent, Failed(error_code="internal_error"))

    ended = queue.get(step.id)
    assert (ended.status, ended.error_code) == ("failed", "internal_error")


def test_a_finished_step_stays_as_it_is_when_the_step_runs_again(queue, parent):
    step = queue.start_step(parent.run, "dor", STEP)
    queue.finish_step(step.id, Failed(error_code="issue_not_found"))

    queue.finish_step(step.id, Waiting(proposal_id=step.id))

    ended = queue.get(step.id)
    assert (ended.status, ended.error_code, ended.proposal_id) == (
        "failed",
        "issue_not_found",
        None,
    )


def test_the_step_records_merge_on_the_workflow_run(queue, parent):
    queue.record_step(parent.run.id, "dor", {"status": "succeeded"})
    queue.record_step(parent.run.id, "sa", {"status": "skipped", "reason": "x"})
    queue.record_step(parent.run.id, "dor", {"status": "succeeded"})

    records, children = queue.steps_of(parent.run.id)
    assert records == {"dor": {"status": "succeeded"}, "sa": {"status": "skipped", "reason": "x"}}
    assert children == {}
