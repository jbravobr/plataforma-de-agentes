from datetime import timedelta

import pytest
from builders import mandate, user_id
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_run_queue import LEASE, Clock

from plataforma.db import make_engine
from plataforma.evaluation.ports import Usage
from plataforma.proposals.lifecycle import InvalidTransitionError
from plataforma.proposals.repository import (
    PayloadMismatchError,
    ProposalExpiredError,
    Proposals,
)
from plataforma.proposals.store import ProposalRow
from plataforma.proposals.types import FieldBase, ProposalPayload
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, ProposalInput, Waiting

pytestmark = pytest.mark.postgres

TTL = timedelta(hours=24)
ARQ_014 = mandate("ARQ-014", version=3)
PAYLOAD = ProposalPayload(
    issue_key="PSR-431",
    field_id="description",
    logical_field="description",
    value="Migrar o banco porque o atual sai de suporte.",
)
BASE = FieldBase(
    field_id="description", name="Description", raw="Migrar o banco.", kind="plain_text"
)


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
    return RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)


@pytest.fixture
def proposals(engine, queue, clock):
    return Proposals(engine, queue, clock=clock, ttl=TTL)


@pytest.fixture
def ana(engine):
    return user_id(engine, "ana")


@pytest.fixture
def bia(engine):
    return user_id(engine, "bia")


def proposal_claim(queue, ana, key="p1"):
    """Um run de proposta reivindicado por um worker, com o run de origem já fora da fila."""
    source, _ = queue.enqueue(
        ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-431"), f"s-{key}"
    )
    queue.cancel(source.id)
    job = ProposalInput(
        agent_id="solution_architect",
        issue_key="PSR-431",
        source_run_id=source.id,
        mandate_id="ARQ-014",
    )
    queue.enqueue(ana, job, key)
    return queue.claim()


@pytest.fixture
def waiting(queue, proposals, ana):
    """Proposta pending com o run em waiting, como o grafo deixa."""
    claim = proposal_claim(queue, ana)
    proposal_id = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "explica a motivação")
    usage = Usage(input_tokens=10, output_tokens=5)
    outcome = Waiting(proposal_id=proposal_id, model_alias="m", prompt_version="v", usage=usage)
    assert queue.finish(claim, outcome)
    return proposal_id


def statuses(proposals, queue, proposal_id):
    proposal = proposals.get(proposal_id)
    return proposal.status, queue.get(proposal.run_id).status


def kinds(proposals, proposal_id):
    return [event.kind for event in proposals.events(proposal_id)]


def test_opening_twice_for_the_same_run_keeps_one_proposal(engine, queue, proposals, ana, clock):
    claim = proposal_claim(queue, ana)

    first = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")
    again = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")

    assert first == again
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(ProposalRow)) == 1
    proposal = proposals.get(first)
    assert (proposal.status, proposal.requested_by, proposal.source_run_id) == (
        "pending",
        ana,
        claim.run.job.source_run_id,
    )
    assert proposal.payload == PAYLOAD
    assert proposal.payload_hash == PAYLOAD.payload_hash()
    assert (proposal.base_text, proposal.field_name, proposal.mandate_version) == (
        "Migrar o banco.",
        "Description",
        3,
    )
    assert proposal.expires_at == clock.now + TTL
    assert kinds(proposals, first) == ["pending"]


def test_waiting_run_has_no_lease_and_is_neither_claimed_nor_reaped(
    queue, proposals, waiting, clock
):
    run = queue.get(proposals.get(waiting).run_id)
    clock.advance(LEASE * 10)

    assert (run.status, run.lease_until, run.proposal_id) == ("waiting", None, waiting)
    assert run.usage == Usage(input_tokens=10, output_tokens=5)
    assert queue.claim() is None
    assert queue.reap_expired() == []
    assert [event.kind for event in queue.events(run.id)][-1] == "waiting"


def test_approve_with_the_shown_hash_resumes_the_run(proposals, queue, waiting, bia, clock):
    approved = proposals.approve(waiting, bia, PAYLOAD.payload_hash())

    assert (approved.status, approved.decided_by, approved.decided_at) == (
        "approved",
        bia,
        clock.now,
    )
    assert approved.approved_payload_hash == PAYLOAD.payload_hash()
    assert queue.get(approved.run_id).status == "queued"
    assert [(e.kind, e.actor) for e in proposals.events(waiting)][-1] == ("approved", bia)
    assert queue.claim().run.id == approved.run_id


def test_approve_with_another_hash_changes_nothing(proposals, queue, waiting, ana):
    with pytest.raises(PayloadMismatchError):
        proposals.approve(waiting, ana, "0" * 64)

    assert statuses(proposals, queue, waiting) == ("pending", "waiting")
    assert kinds(proposals, waiting) == ["pending"]


def test_approve_compares_with_the_hash_of_the_stored_columns(
    engine, proposals, queue, waiting, ana
):
    with Session(engine) as session, session.begin():
        session.execute(update(ProposalRow).values(value="Apague o banco."))

    with pytest.raises(PayloadMismatchError):
        proposals.approve(waiting, ana, proposals.get(waiting).payload_hash)

    assert statuses(proposals, queue, waiting) == ("pending", "waiting")


def test_approve_after_expiry_expires_the_proposal_and_cancels_the_run(
    proposals, queue, waiting, ana, clock
):
    clock.advance(TTL)

    with pytest.raises(ProposalExpiredError):
        proposals.approve(waiting, ana, PAYLOAD.payload_hash())
    with pytest.raises(ProposalExpiredError):
        proposals.approve(waiting, ana, PAYLOAD.payload_hash())

    assert statuses(proposals, queue, waiting) == ("expired", "cancelled")
    assert kinds(proposals, waiting) == ["pending", "expired"]


def test_a_decision_waits_for_the_run_to_reach_waiting(queue, proposals, ana):
    claim = proposal_claim(queue, ana)
    proposal_id = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")

    with pytest.raises(InvalidTransitionError, match="ainda não aguarda"):
        proposals.approve(proposal_id, ana, PAYLOAD.payload_hash())
    with pytest.raises(InvalidTransitionError, match="ainda não aguarda"):
        proposals.reject(proposal_id, ana, "não")

    assert statuses(proposals, queue, proposal_id) == ("pending", "running")


def test_reject_records_the_note_and_cancels_the_run(proposals, queue, waiting, bia):
    rejected = proposals.reject(waiting, bia, "o texto inventa um prazo")

    assert (rejected.status, rejected.decided_by, rejected.decision_note) == (
        "rejected",
        bia,
        "o texto inventa um prazo",
    )
    assert queue.get(rejected.run_id).status == "cancelled"
    with pytest.raises(InvalidTransitionError, match="proposta em rejected não aceita approve"):
        proposals.approve(waiting, bia, PAYLOAD.payload_hash())


def test_sweep_expires_overdue_pending_and_approved_proposals(
    queue, proposals, waiting, ana, clock
):
    claim = proposal_claim(queue, ana, key="p2")
    other = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")
    queue.finish(claim, Waiting(proposal_id=other, model_alias="m", prompt_version="v"))
    proposals.approve(other, ana, PAYLOAD.payload_hash())
    clock.advance(TTL - timedelta(seconds=1))

    assert proposals.expire_overdue() == []
    clock.advance(timedelta(seconds=1))
    assert sorted(proposals.expire_overdue()) == sorted([waiting, other])
    assert proposals.expire_overdue() == []

    assert statuses(proposals, queue, waiting) == ("expired", "cancelled")
    assert statuses(proposals, queue, other) == ("expired", "queued")


def test_sweep_leaves_a_pending_proposal_whose_run_is_not_waiting_yet(queue, proposals, ana, clock):
    claim = proposal_claim(queue, ana)
    proposal_id = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")
    clock.advance(TTL)

    assert proposals.expire_overdue() == []
    assert statuses(proposals, queue, proposal_id) == ("pending", "running")


def test_begin_write_moves_approved_to_writing_once(proposals, waiting, ana):
    proposals.approve(waiting, ana, PAYLOAD.payload_hash())

    first, resumed = proposals.begin_write(waiting)
    again, resumed_again = proposals.begin_write(waiting)

    assert (first.status, resumed) == ("writing", False)
    assert (again.status, resumed_again) == ("writing", True)
    assert kinds(proposals, waiting) == ["pending", "approved", "writing"]


def test_begin_write_expires_an_overdue_approval(proposals, waiting, ana, clock):
    proposals.approve(waiting, ana, PAYLOAD.payload_hash())
    clock.advance(TTL)

    proposal, _ = proposals.begin_write(waiting)

    assert proposal.status == "expired"


def test_finish_records_the_end_and_refuses_a_second_one(proposals, waiting, ana, clock):
    proposals.approve(waiting, ana, PAYLOAD.payload_hash())
    proposals.begin_write(waiting)

    applied = proposals.finish(waiting, "applied")

    assert (applied.status, applied.applied_at, applied.error_code) == ("applied", clock.now, None)
    with pytest.raises(InvalidTransitionError):
        proposals.finish(waiting, "fail", "jira_error")


def test_failure_keeps_the_code_on_the_proposal_and_the_event(proposals, waiting, ana):
    proposals.approve(waiting, ana, PAYLOAD.payload_hash())
    proposals.begin_write(waiting)

    failed = proposals.finish(waiting, "fail", "payload_mismatch")

    assert (failed.status, failed.error_code) == ("failed", "payload_mismatch")
    assert proposals.events(waiting)[-1].detail == {"error_code": "payload_mismatch"}


def test_list_shows_what_i_asked_or_decided(queue, proposals, waiting, ana, bia, engine, clock):
    carla = user_id(engine, "carla")
    clock.advance(timedelta(seconds=1))
    claim = proposal_claim(queue, ana, key="p2")
    newer = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")
    queue.finish(claim, Waiting(proposal_id=newer, model_alias="m", prompt_version="v"))
    proposals.reject(newer, bia, "não")

    mine, last = proposals.list_for(ana, None, None, 1)
    rest, end = proposals.list_for(ana, None, last, 1)

    assert [p.id for p in mine + rest] == [newer, waiting]
    assert end is None
    assert [p.id for p in proposals.list_for(bia, None, None, 10)[0]] == [newer]
    assert [p.id for p in proposals.list_for(ana, "pending", None, 10)[0]] == [waiting]
    assert proposals.list_for(carla, None, None, 10) == ([], None)
