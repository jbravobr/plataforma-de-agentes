"""Proposta de publicação de página no banco: mesmo ciclo de vida, aprovação presa ao hash e
varredura das propostas de campo."""

from datetime import timedelta

import pytest
from builders import user_id
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_run_queue import LEASE, Clock

from plataforma.db import make_engine
from plataforma.domain import DomainError
from plataforma.evaluation.types import Finding, Quote
from plataforma.generation.types import Attachment
from plataforma.proposals.repository import PayloadMismatchError, ProposalExpiredError, Proposals
from plataforma.proposals.store import ProposalRow
from plataforma.proposals.types import PagePayload, PageProposal
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import GenerationInput, Waiting

pytestmark = pytest.mark.postgres

TTL = timedelta(hours=24)
ATTACHMENT = Attachment(name="PSR-431-nota.md", media_type="text/markdown", content="# Nota")
PAYLOAD = PagePayload(
    issue_key="PSR-431",
    artifact_id="gerador_teste:PSR-431:nota",
    space_key="ARQ",
    parent_id="100",
    title="[PSR-431] Nota — Migrar banco",
    body="<p>Migrar banco</p>",
    attachments=[ATTACHMENT.digest()],
    base_version=None,
)
FINDING = Finding(
    mandate_id="GEN-001",
    mandate_version=1,
    status="fail",
    rationale="sem motivação",
    evidence=[Quote(field="resumo", excerpt="Migrar banco")],
)


@pytest.fixture
def lab(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)
    yield engine, clock, queue, Proposals(engine, queue, clock=clock, ttl=TTL)
    engine.dispose()


def waiting(queue, proposals, who, payload=PAYLOAD, key="g1"):
    job = GenerationInput(agent_id="gerador_teste", issue_key="PSR-431", options={"x": [1]})
    queue.enqueue(who, job, key)
    claim = queue.claim()
    assert claim.run.job == job
    proposal_id = proposals.open_page(claim.run, payload, [ATTACHMENT], [FINDING], None, "r")
    assert queue.finish(
        claim, Waiting(proposal_id=proposal_id, model_alias="m", prompt_version="v")
    )
    return proposal_id


def test_a_page_proposal_round_trips_with_its_kind_payload_and_findings(lab):
    engine, _, queue, proposals = lab
    ana = user_id(engine, "ana")

    proposal_id = waiting(queue, proposals, ana)

    proposal = proposals.get(proposal_id)
    assert isinstance(proposal, PageProposal)
    assert (proposal.kind, proposal.status, proposal.page_url) == ("page_publish", "pending", None)
    assert proposal.payload == PAYLOAD
    assert proposal.payload_hash == PAYLOAD.payload_hash()
    assert (proposal.attachments, proposal.findings, proposal.base_text) == (
        [ATTACHMENT],
        [FINDING],
        None,
    )
    [listed], _ = proposals.list_for(ana, None, None, 10)
    assert listed == proposal


def test_opening_refuses_attachments_that_do_not_match_the_payload_hashes(lab):
    engine, _, queue, proposals = lab
    ana = user_id(engine, "ana")
    queue.enqueue(ana, GenerationInput(agent_id="gerador_teste", issue_key="PSR-431"), "g1")
    claim = queue.claim()
    other = ATTACHMENT.model_copy(update={"content": "outro"})

    with pytest.raises(DomainError, match="anexos"):
        proposals.open_page(claim.run, PAYLOAD, [other], [], None, "r")


def test_approval_is_bound_to_the_hash_of_the_page_payload(lab):
    engine, _, queue, proposals = lab
    ana, bia = user_id(engine, "ana"), user_id(engine, "bia")
    proposal_id = waiting(queue, proposals, ana)
    with Session(engine) as session, session.begin():
        changed = {**PAYLOAD.model_dump(mode="json"), "body": "<p>Apague tudo</p>"}
        session.execute(update(ProposalRow).values(page=changed))

    with pytest.raises(PayloadMismatchError):
        proposals.approve(proposal_id, bia, PAYLOAD.payload_hash())

    approved = proposals.approve(proposal_id, bia, PagePayload(**changed).payload_hash())
    assert (approved.status, approved.decided_by) == ("approved", bia)
    assert queue.get(approved.run_id).status == "queued"


def test_a_page_proposal_expires_and_is_swept_like_a_field_proposal(lab):
    engine, clock, queue, proposals = lab
    ana = user_id(engine, "ana")
    proposal_id = waiting(queue, proposals, ana)
    clock.advance(TTL)

    with pytest.raises(ProposalExpiredError):
        proposals.approve(proposal_id, ana, PAYLOAD.payload_hash())
    assert proposals.get(proposal_id).status == "expired"

    other = waiting(queue, proposals, ana, PAYLOAD.model_copy(update={"title": "x"}), "g2")
    assert other != proposal_id
    clock.advance(TTL)
    assert proposals.sweep() == [other]
    assert queue.get(proposals.get(other).run_id).status == "cancelled"


def test_finish_records_the_url_of_the_published_page(lab):
    engine, _, queue, proposals = lab
    ana = user_id(engine, "ana")
    proposal_id = waiting(queue, proposals, ana)
    proposals.approve(proposal_id, ana, PAYLOAD.payload_hash())
    proposal, resumed = proposals.begin_write(proposal_id)
    assert (proposal.status, resumed) == ("writing", False)

    done = proposals.finish(proposal_id, "applied", page_url="https://org/wiki/spaces/ARQ/pages/7")

    assert (done.status, done.page_url) == ("applied", "https://org/wiki/spaces/ARQ/pages/7")
    assert [event.kind for event in proposals.events(proposal_id)] == [
        "pending",
        "approved",
        "writing",
        "applied",
    ]
