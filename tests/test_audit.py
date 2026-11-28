"""Auditoria só de acréscimo: os achados de uma avaliação concluída e as propostas que chegam a
um status final, gravados na mesma transação que muda o status."""

import pytest
from builders import snapshot, user_id
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_page_proposals import PAYLOAD as PAGE
from test_page_proposals import waiting as page_waiting
from test_proposal_repository import ARQ_014, BASE, PAYLOAD, proposal_claim
from test_run_queue import JOB, LEASE, Clock
from test_workflow_run import READY, Lab, step, workflow

import plataforma.runs.queue as queue_module
from plataforma.audit import FindingAuditRow, ProposalAuditRow
from plataforma.db import make_engine
from plataforma.evaluation.types import Absent, Evaluation, Finding, Quote
from plataforma.proposals.repository import Proposals
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import Failed, Succeeded, Waiting

pytestmark = pytest.mark.postgres

FINDINGS = [
    Finding(
        mandate_id="ARQ-014",
        mandate_version=3,
        status="fail",
        rationale="A descrição não diz por quê.",
        evidence=[Quote(field="description", excerpt="Migrar o banco.")],
    ),
    Finding(
        mandate_id="ARQ-021",
        mandate_version=1,
        status="inconclusive",
        reason="model_inconclusive",
        rationale="Sem critérios de aceite.",
        evidence=[Absent(field="acceptance_criteria")],
    ),
]
EVALUATION = Evaluation(
    issue_key="PSR-431",
    overall="fail",
    overall_reason=None,
    findings=FINDINGS,
    mandates_used=[("ARQ-014", 3), ("ARQ-021", 1)],
    model_alias="avaliacao-padrao",
    prompt_version="v7",
    snapshot_hash="a" * 64,
)
DONE = Succeeded(
    evaluation=EVALUATION,
    snapshot=snapshot("PSR-431", description="Migrar o banco."),
    model_alias="avaliacao-padrao",
    prompt_version="v7",
)


@pytest.fixture
def lab(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)
    yield engine, clock, queue
    engine.dispose()


def rows(engine, table) -> list:
    with Session(engine) as session:
        return list(session.scalars(select(table).order_by(table.created_at)))


def test_a_succeeded_evaluation_writes_one_audit_row_per_finding(lab):
    engine, clock, queue = lab
    ana = user_id(engine, "ana")
    queue.enqueue(ana, JOB, "k")
    claim = queue.claim()

    assert queue.finish(claim, DONE)

    audited = rows(engine, FindingAuditRow)
    run = queue.get(claim.run.id)
    assert [(row.mandate_id, row.mandate_version, row.status, row.reason) for row in audited] == [
        ("ARQ-014", 3, "fail", None),
        ("ARQ-021", 1, "inconclusive", "model_inconclusive"),
    ]
    first = audited[0]
    assert (first.run_id, first.agent_id, first.issue_key, first.requested_by) == (
        run.id,
        "solution_architect",
        "PSR-431",
        ana,
    )
    assert (first.model_alias, first.prompt_version, first.snapshot_hash) == (
        "avaliacao-padrao",
        "v7",
        "a" * 64,
    )
    assert first.rationale == "A descrição não diz por quê."
    quote = {"kind": "quote", "field": "description", "excerpt": "Migrar o banco."}
    assert first.evidence == [quote]
    assert first.created_at == run.finished_at == clock.now


def test_the_audit_and_the_success_commit_together(lab, monkeypatch):
    """Uma linha de auditoria que o banco recusa desfaz o sucesso: o run continua running."""
    engine, _, queue = lab
    ana = user_id(engine, "ana")
    queue.enqueue(ana, JOB, "k")
    claim = queue.claim()

    def broken(run, evaluation, at):
        return [FindingAuditRow(run_id=run.id, agent_id=run.agent_id, created_at=at)]

    monkeypatch.setattr(queue_module, "finding_audit", broken)
    with pytest.raises(IntegrityError):
        queue.finish(claim, DONE)

    assert queue.get(claim.run.id).status == "running"
    assert rows(engine, FindingAuditRow) == []


def test_failed_and_fenced_runs_write_no_audit(lab):
    engine, clock, queue = lab
    ana = user_id(engine, "ana")
    queue.enqueue(ana, JOB, "falha")
    assert queue.finish(queue.claim(), Failed(error_code="llm_error"))
    queue.enqueue(ana, JOB.model_copy(update={"issue_key": "PSR-432"}), "cercado")
    stale = queue.claim()
    clock.advance(LEASE * 2)
    queue.reap_expired()
    queue.claim()

    assert not queue.finish(stale, DONE)
    assert rows(engine, FindingAuditRow) == []


def test_evaluation_steps_of_a_workflow_write_the_audit_with_the_step_run(db_url, tmp_path):
    flow = workflow(
        "avaliacoes",
        step("dor", "definition_of_ready"),
        step("arquitetura", "solution_architect"),
    )
    lab = Lab(db_url, tmp_path, {"avaliacoes": flow})

    run_id = lab.start("avaliacoes")

    _, children = lab.steps(run_id)
    audited = rows(lab.engine, FindingAuditRow)
    lab.engine.dispose()
    assert {child.status for child in children.values()} == {"succeeded"}
    by_run = {row.run_id for row in audited}
    assert by_run == {children["dor"].id, children["arquitetura"].id}
    assert {row.agent_id for row in audited} == {"definition_of_ready", "solution_architect"}
    assert {row.issue_key for row in audited} == {READY}
    expected = {
        (child.id, finding.mandate_id)
        for child in children.values()
        for finding in child.evaluation.findings
    }
    assert {(row.run_id, row.mandate_id) for row in audited} == expected


def test_a_field_proposal_is_audited_once_when_it_reaches_a_final_status(lab):
    engine, clock, queue = lab
    proposals = Proposals(engine, queue, clock=clock, ttl=LEASE * 1000)
    ana, bia = user_id(engine, "ana"), user_id(engine, "bia")
    claim = proposal_claim(queue, ana)
    proposal_id = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")
    assert queue.finish(claim, Waiting(proposal_id=proposal_id))
    approved = proposals.approve(proposal_id, bia, PAYLOAD.payload_hash())
    assert rows(engine, ProposalAuditRow) == []

    proposals.begin_write(proposal_id)
    clock.advance(LEASE)
    proposals.finish(proposal_id, "applied")

    [row] = rows(engine, ProposalAuditRow)
    assert (row.proposal_id, row.kind, row.issue_key, row.status) == (
        proposal_id,
        "field_update",
        "PSR-431",
        "applied",
    )
    assert (row.field_id, row.payload_hash, row.base_hash) == (
        "description",
        PAYLOAD.payload_hash(),
        approved.base_hash,
    )
    assert (row.artifact_id, row.base_version, row.page_url) == (None, None, None)
    assert (row.requested_by, row.decided_by, row.decided_at) == (ana, bia, approved.decided_at)
    assert row.applied_at == row.created_at == clock.now


def test_a_rejected_proposal_is_audited_with_who_decided(lab):
    engine, clock, queue = lab
    proposals = Proposals(engine, queue, clock=clock, ttl=LEASE * 1000)
    ana, bia = user_id(engine, "ana"), user_id(engine, "bia")
    claim = proposal_claim(queue, ana)
    proposal_id = proposals.open(claim.run, ARQ_014, PAYLOAD, BASE, "r")
    assert queue.finish(claim, Waiting(proposal_id=proposal_id))

    proposals.reject(proposal_id, bia, "não")

    [row] = rows(engine, ProposalAuditRow)
    assert (row.status, row.decided_by, row.decided_at, row.applied_at) == (
        "rejected",
        bia,
        clock.now,
        None,
    )


def test_a_published_page_is_audited_with_the_artifact_and_the_page(lab):
    engine, clock, queue = lab
    proposals = Proposals(engine, queue, clock=clock, ttl=LEASE * 1000)
    ana, bia = user_id(engine, "ana"), user_id(engine, "bia")
    proposal_id = page_waiting(queue, proposals, ana)
    proposals.approve(proposal_id, bia, PAGE.payload_hash())
    proposals.begin_write(proposal_id)

    proposals.finish(proposal_id, "applied", page_url="https://confluence/pages/7")

    [row] = rows(engine, ProposalAuditRow)
    assert (row.kind, row.status, row.issue_key) == ("page_publish", "applied", "PSR-431")
    assert (row.artifact_id, row.base_version, row.page_url) == (
        "gerador_teste:PSR-431:nota",
        None,
        "https://confluence/pages/7",
    )
    assert (row.field_id, row.base_hash, row.payload_hash) == (None, None, PAGE.payload_hash())
    assert row.decided_by == bia
