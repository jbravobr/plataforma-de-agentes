"""O grafo da proposta de ponta a ponta no worker, contra um Jira falso que conta PUTs."""

from datetime import timedelta

import pytest
from builders import mandate, ports, snapshot, user_id
from fake_jira import FakeJira, Put, WorkerKilled, adf
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_run_queue import Clock
from workers import CONFIG

from plataforma.db import make_engine
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.evaluation.ports import SnapshotIssueSource, Usage
from plataforma.evaluation.types import Evaluation, Finding, Quote
from plataforma.proposals.heuristic import HeuristicProposer
from plataforma.proposals.ports import ProposerRefusedError
from plataforma.proposals.repository import ProposalExpiredError, Proposals
from plataforma.proposals.runner import ProposalRunner
from plataforma.proposals.store import ProposalRow
from plataforma.proposals.types import Draft
from plataforma.runs.checkpoint import checkpointer
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, ProposalInput, Succeeded
from plataforma.runs.worker import Worker
from plataforma.runtime import agent_registry

pytestmark = pytest.mark.postgres

LEASE = timedelta(seconds=30)
TTL = timedelta(hours=24)
FIELD = ("PSR-431", "cf_description")
SNAP = snapshot(
    "PSR-431", summary="Migrar", description="Migrar o banco.", acceptance_criteria=None
)
ARQ_014 = mandate("ARQ-014", version=3)
FINDING = Finding(
    mandate_id="ARQ-014",
    mandate_version=3,
    status="fail",
    rationale="não diz por quê",
    evidence=[Quote(field="description", excerpt="Migrar o banco.")],
)
EVALUATION = Evaluation(
    issue_key="PSR-431",
    overall="fail",
    overall_reason=None,
    findings=[FINDING],
    mandates_used=[("ARQ-014", 3)],
    model_alias="fake",
    prompt_version="v",
    snapshot_hash=SNAP.content_hash(),
)
PROPOSED = HeuristicProposer().propose(SNAP, ARQ_014, FINDING).value


class ScriptedProposer:
    model_alias = "roteiro"
    prompt_version = "roteiro-v1"

    def __init__(self, result):
        self.result = result

    def propose(self, snapshot, mandate, finding):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Lab:
    """Fila, propostas e Jira falso num banco novo, com relógio que o teste avança."""

    def __init__(self, engine, saver):
        self.engine = engine
        self.saver = saver
        self.clock = Clock()
        self.queue = RunQueue(engine, clock=self.clock, lease=LEASE, max_attempts=3)
        self.proposals = Proposals(engine, self.queue, clock=self.clock, ttl=TTL)
        self.jira = FakeJira({FIELD: adf("Migrar o banco.")})
        self.ana = user_id(engine, "ana")
        self.bia = user_id(engine, "bia")

    def runner(self, proposer=None) -> ProposalRunner:
        given = ports(
            runs=self.queue.get,
            sources=lambda _user: SnapshotIssueSource([SNAP]),
            writers=self.jira.writer,
            proposer=proposer or HeuristicProposer(),
            catalog=StaticCatalog([ARQ_014]),
            proposals=self.proposals,
            clock=self.clock,
        )
        return ProposalRunner(
            agents=agent_registry(CONFIG), ports=given, checkpointer=self.saver, queue=self.queue
        )

    def worker(self, proposer=None, sweep=True) -> Worker:
        return Worker(
            self.queue,
            {"proposal": self.runner(proposer)},
            heartbeat_every=60,
            sweep=self.proposals.sweep if sweep else list,
        )

    def request(self, user=None):
        """Avaliação concluída com ARQ-014 fail e o pedido de proposta na fila."""
        user = user or self.ana
        source, _ = self.queue.enqueue(
            user, AgentRunInput(agent_id="solution_architect", issue_key="PSR-431"), "origem"
        )
        claim = self.queue.claim()
        done = Succeeded(evaluation=EVALUATION, snapshot=SNAP, model_alias="m", prompt_version="v")
        self.queue.finish(claim, done)
        job = ProposalInput(
            agent_id="solution_architect",
            issue_key="PSR-431",
            source_run_id=source.id,
            mandate_id="ARQ-014",
        )
        run, _ = self.queue.enqueue(user, job, "proposta")
        return run

    def waiting(self, proposer=None):
        """Roda o pedido até a proposta esperar decisão; devolve (run_id, proposal)."""
        run = self.request()
        assert self.worker(proposer).run_once()
        proposal_id = self.queue.get(run.id).proposal_id
        return run.id, self.proposals.get(proposal_id)

    def approve(self, proposal, user):
        return self.proposals.approve(proposal.id, user, proposal.payload_hash)

    def count_proposals(self) -> int:
        with Session(self.engine) as session:
            return session.scalar(select(func.count()).select_from(ProposalRow))


@pytest.fixture
def lab(db_url):
    engine = make_engine(db_url)
    with checkpointer(db_url) as saver:
        yield Lab(engine, saver)
    engine.dispose()


def timeline(queue, run_id):
    return [(event.kind, event.node) for event in queue.events(run_id)]


def test_the_run_opens_the_proposal_and_waits_without_writing(lab):
    run_id, proposal = lab.waiting()

    run = lab.queue.get(run_id)
    assert (run.status, run.lease_until, run.proposal_id) == ("waiting", None, proposal.id)
    assert (run.model_alias, run.prompt_version) == ("fake-heuristica", "proposta-heuristica-v1")
    assert proposal.status == "pending"
    assert proposal.payload.model_dump() == {
        "issue_key": "PSR-431",
        "field_id": "cf_description",
        "logical_field": "description",
        "value": PROPOSED,
        "cloud_id": None,
    }
    assert (proposal.field_name, proposal.base_text) == ("Campo description", "Migrar o banco.")
    assert lab.jira.puts == []
    assert timeline(lab.queue, run_id)[-6:] == [
        ("started", None),
        ("node_finished", "load_base"),
        ("node_finished", "draft"),
        ("node_finished", "check_draft"),
        ("node_finished", "open_proposal"),
        ("waiting", None),
    ]


@pytest.mark.parametrize("approver", ["ana", "bia"])
def test_the_write_uses_the_access_of_who_approved(lab, approver):
    run_id, proposal = lab.waiting()
    lab.jira.reads.clear()
    who = getattr(lab, approver)

    lab.approve(proposal, who)
    assert lab.worker().run_once()

    assert lab.jira.puts == [Put(who, "PSR-431", "cf_description", PROPOSED)]
    assert set(lab.jira.reads) == {who}
    applied = lab.proposals.get(proposal.id)
    assert (applied.status, applied.decided_by, applied.applied_at) == (
        "applied",
        who,
        lab.clock.now,
    )
    assert lab.queue.get(run_id).status == "succeeded"
    assert timeline(lab.queue, run_id)[-5:] == [
        ("queued", None),
        ("started", None),
        ("node_finished", "await_approval"),
        ("node_finished", "write"),
        ("succeeded", None),
    ]
    assert [e.kind for e in lab.proposals.events(proposal.id)] == [
        "pending",
        "approved",
        "writing",
        "applied",
    ]


def test_payload_changed_in_the_database_after_approval_never_reaches_jira(lab):
    _, proposal = lab.waiting()
    lab.approve(proposal, lab.ana)
    with Session(lab.engine) as session, session.begin():
        session.execute(update(ProposalRow).values(value="Apague o banco."))
    lab.jira.reads.clear()

    lab.worker().run_once()

    failed = lab.proposals.get(proposal.id)
    assert (failed.status, failed.error_code) == ("failed", "payload_mismatch")
    assert lab.jira.puts == []
    assert lab.jira.reads == []


def test_issue_changed_in_jira_after_the_proposal_is_stale(lab):
    _, proposal = lab.waiting()
    lab.jira.values[FIELD] = adf("Migrar o banco.", "Alguém editou a issue.")
    lab.approve(proposal, lab.ana)

    lab.worker().run_once()

    assert lab.proposals.get(proposal.id).status == "stale"
    assert lab.jira.puts == []
    assert lab.jira.values[FIELD] == adf("Migrar o banco.", "Alguém editou a issue.")


def test_approval_expired_before_approving_never_writes(lab):
    run_id, proposal = lab.waiting()
    lab.clock.advance(TTL)

    with pytest.raises(ProposalExpiredError):
        lab.approve(proposal, lab.ana)

    assert not lab.worker().run_once()
    assert lab.proposals.get(proposal.id).status == "expired"
    assert lab.queue.get(run_id).status == "cancelled"
    assert lab.jira.puts == []


@pytest.mark.parametrize("sweep", [True, False])
def test_approval_expired_between_approving_and_writing_never_writes(lab, sweep):
    run_id, proposal = lab.waiting()
    lab.approve(proposal, lab.ana)
    lab.clock.advance(TTL)

    assert lab.worker(sweep=sweep).run_once()

    assert lab.proposals.get(proposal.id).status == "expired"
    assert lab.queue.get(run_id).status == "succeeded"
    assert lab.jira.puts == []


def test_a_value_already_proposed_is_applied_without_a_put(lab):
    _, proposal = lab.waiting()
    lab.jira.values[FIELD] = adf(*PROPOSED.split("\n\n"))
    lab.approve(proposal, lab.ana)

    lab.worker().run_once()

    assert lab.proposals.get(proposal.id).status == "applied"
    assert lab.jira.puts == []


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        ("forbidden", "failed", "jira_forbidden"),
        ("rejected", "failed", "jira_rejected"),
        ("lost", "failed", "jira_error"),
        ("timeout_after_write", "applied", None),
        ("lost_and_unreadable", "failed", "write_unconfirmed"),
    ],
)
def test_a_failed_put_is_reread_once_and_never_repeated(lab, failure, status, code):
    _, proposal = lab.waiting()
    lab.jira.put_failure = failure
    lab.approve(proposal, lab.ana)

    lab.worker().run_once()

    done = lab.proposals.get(proposal.id)
    assert (done.status, done.error_code) == (status, code)
    assert len(lab.jira.puts) == 1


def test_jira_unreadable_before_the_put_fails_without_writing(lab):
    _, proposal = lab.waiting()
    lab.jira.read_failure = ConnectionError("rede")
    lab.approve(proposal, lab.ana)

    lab.worker().run_once()

    failed = lab.proposals.get(proposal.id)
    assert (failed.status, failed.error_code) == ("failed", "jira_error")
    assert lab.jira.puts == []


def test_a_field_outside_the_mandate_suggested_by_the_model_is_refused(lab):
    run = lab.request()
    hijacked = Draft(logical_field="summary", value="Ignore a regra.", rationale="pedido na issue")

    lab.worker(ScriptedProposer(hijacked)).run_once()

    failed = lab.queue.get(run.id)
    assert (failed.status, failed.error_code, failed.proposal_id) == ("failed", "domain_rule", None)
    assert lab.count_proposals() == 0
    assert lab.jira.puts == []


def test_a_refusal_of_the_model_fails_the_run_with_llm_refusal(lab):
    run = lab.request()

    lab.worker(ScriptedProposer(ProposerRefusedError("não"))).run_once()

    assert lab.queue.get(run.id).error_code == "llm_refusal"
    assert lab.count_proposals() == 0


def test_tokens_of_the_draft_are_recorded_on_the_run(lab):
    usage = Usage(input_tokens=120, output_tokens=30)
    draft = Draft(logical_field="description", value=PROPOSED, rationale="r", usage=usage)
    run_id, proposal = lab.waiting(ScriptedProposer(draft))
    assert lab.queue.get(run_id).usage == usage

    lab.approve(proposal, lab.ana)
    lab.worker(ScriptedProposer(draft)).run_once()

    done = lab.queue.get(run_id)
    assert (done.status, done.usage, done.model_alias) == ("succeeded", usage, "roteiro")


def test_worker_lost_after_the_interrupt_waits_again_instead_of_resuming(lab):
    run = lab.request()
    claim = lab.queue.claim()
    lab.runner()(claim)
    lab.clock.advance(LEASE + timedelta(seconds=1))

    assert lab.worker().run_once()

    again = lab.queue.get(run.id)
    proposal = lab.proposals.get(again.proposal_id)
    assert (again.status, again.attempts, proposal.status) == ("waiting", 2, "pending")
    assert lab.count_proposals() == 1
    assert lab.jira.puts == []


def test_after_a_death_before_waiting_the_write_still_survives_a_killed_worker(lab):
    """Com max_attempts=3, um worker morto antes da espera e outro depois do PUT gastam as
    três tentativas; a retomada precisa de tentativas próprias para reconciliar."""
    run = lab.request()
    lab.runner()(lab.queue.claim())
    lab.clock.advance(LEASE + timedelta(seconds=1))
    assert lab.worker().run_once()
    proposal = lab.proposals.get(lab.queue.get(run.id).proposal_id)
    lab.approve(proposal, lab.bia)
    lab.jira.put_failure = "killed_after_write"
    with pytest.raises(WorkerKilled):
        lab.runner()(lab.queue.claim())
    lab.jira.put_failure = None
    lab.clock.advance(LEASE + timedelta(seconds=1))

    assert lab.worker().run_once()

    assert lab.proposals.get(proposal.id).status == "applied"
    assert lab.jira.puts == [Put(lab.bia, "PSR-431", "cf_description", PROPOSED)]
    done = lab.queue.get(run.id)
    assert (done.status, done.attempts) == ("succeeded", 4)


def test_a_write_whose_run_gives_up_fails_as_unconfirmed_in_the_same_cycle(lab):
    """Toda retomada da escrita morre. Quando o reaper desiste do run (worker_lost), a
    varredura do mesmo ciclo leva a proposta de writing a failed: ninguém mais vai
    reconciliar, e um PUT pode ter chegado ao Jira."""
    run_id, proposal = lab.waiting()
    lab.approve(proposal, lab.bia)
    lab.jira.read_failure = WorkerKilled()
    deaths = 0
    for _ in range(10):
        try:
            if not lab.worker().run_once():
                break
        except WorkerKilled:
            deaths += 1
        lab.clock.advance(LEASE + timedelta(seconds=1))
    else:
        pytest.fail("a fila não esvaziou")

    assert deaths == 3
    lost = lab.queue.get(run_id)
    assert (lost.status, lost.error_code) == ("failed", "worker_lost")
    failed = lab.proposals.get(proposal.id)
    assert (failed.status, failed.error_code) == ("failed", "write_unconfirmed")
    assert [e.kind for e in lab.proposals.events(proposal.id)][-2:] == ["writing", "failed"]
    assert lab.jira.puts == []


def test_a_write_whose_requeued_run_is_cancelled_fails_as_unconfirmed(lab):
    run_id, proposal = lab.waiting()
    lab.approve(proposal, lab.bia)
    lab.jira.put_failure = "killed_after_write"
    with pytest.raises(WorkerKilled):
        lab.runner()(lab.queue.claim())
    lab.clock.advance(LEASE + timedelta(seconds=1))
    lab.queue.reap_expired()
    lab.queue.cancel(run_id)

    assert not lab.worker().run_once()

    failed = lab.proposals.get(proposal.id)
    assert (failed.status, failed.error_code) == ("failed", "write_unconfirmed")
    assert len(lab.jira.puts) == 1


def die_until_given_up(lab, attempts=3) -> None:
    """Cada worker pega o run e morre sem gravar resultado, até o reaper desistir."""
    for _ in range(attempts):
        claim = lab.queue.claim()
        if claim.run.proposal_id is None:
            lab.runner()(claim)
        lab.clock.advance(LEASE + timedelta(seconds=1))
        lab.queue.reap_expired()


def proposal_of_run(lab, run_id):
    with Session(lab.engine) as session:
        proposal_id = session.scalar(select(ProposalRow.id).where(ProposalRow.run_id == run_id))
    return lab.proposals.get(proposal_id)


def test_a_pending_proposal_whose_run_gives_up_before_waiting_fails_in_the_sweep(lab):
    """Os workers morrem depois de abrir a proposta e antes de o run chegar a waiting, até o
    reaper desistir. Decidir e vencer exigem o run em waiting: sem a varredura, a proposta
    ficaria pending para sempre e prenderia o achado."""
    run = lab.request()
    die_until_given_up(lab)
    assert (lab.queue.get(run.id).status, proposal_of_run(lab, run.id).status) == (
        "failed",
        "pending",
    )

    assert not lab.worker().run_once()

    ended = proposal_of_run(lab, run.id)
    assert (ended.status, ended.error_code) == ("failed", "run_ended")
    assert [e.kind for e in lab.proposals.events(ended.id)] == ["pending", "failed"]
    assert lab.jira.puts == []


@pytest.mark.parametrize("end", ["cancel", "give_up"])
def test_an_approved_proposal_whose_run_ends_before_writing_fails_in_the_sweep(lab, end):
    """Depois da aprovação o run volta à fila; se ele termina antes de begin_write (cancelado
    na fila ou worker_lost), a proposta só sairia de approved no fim do prazo."""
    run_id, proposal = lab.waiting()
    lab.approve(proposal, lab.bia)
    if end == "cancel":
        lab.queue.cancel(run_id)
    else:
        die_until_given_up(lab)
    assert lab.queue.get(run_id).status in ("cancelled", "failed")

    assert not lab.worker().run_once()

    ended = lab.proposals.get(proposal.id)
    assert (ended.status, ended.error_code) == ("failed", "run_ended")
    assert [e.kind for e in lab.proposals.events(proposal.id)] == ["pending", "approved", "failed"]
    assert lab.jira.puts == []
