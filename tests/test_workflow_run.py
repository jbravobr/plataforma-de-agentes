"""Workflows de agentes de ponta a ponta no modo local (snapshot, Confluence local, avaliador e
geradores fake), pela fila e pelo worker: a condição para ou segue o workflow, a proposta de um
passo pausa o pai e a decisão o retoma, e o artefato de um passo chega ao contexto do seguinte."""

import time
from uuid import UUID

import pytest
import yaml
from builders import FETCHED, user_id
from test_generators_local import LOCAL_CONFIG, fake_render
from workers import worker_settings

from plataforma.confluence.local import ConfluenceLocal
from plataforma.db import make_engine
from plataforma.runs.types import WorkflowRunInput
from plataforma.runtime import open_worker, run_queue
from plataforma.runtime import proposals as proposal_book

pytestmark = pytest.mark.postgres

READY, NOT_READY, MISSING = "PSR-960", "PSR-961", "PSR-999"
ISSUES = {
    READY: {
        "summary": "Migrar banco de pedidos",
        "description": "O Postgres 12 sai de suporte, para que o time não fique sem patches. "
        "Depende da janela de manutenção do DBA.",
        "acceptance_criteria": "Dado o banco migrado, quando o pedido é gravado, então o p95 "
        "fica abaixo de 200 ms.",
    },
    NOT_READY: {
        "summary": "Migrar banco de pedidos",
        "description": "Migrar o banco.",
        "acceptance_criteria": "Funcionar bem.",
    },
}


def step(step_id: str, agent: str, **fields) -> str:
    lines = ["[[steps]]", f'id = "{step_id}"', f'agent = "{agent}"']
    for key, value in fields.items():
        lines.append(f"{key} = {value!r}".replace("'", '"'))
    return "\n".join(lines) + "\n"


def workflow(workflow_id: str, *steps: str) -> str:
    head = (
        f'[workflow]\nid = "{workflow_id}"\nversion = "1.0.0"\nname = "{workflow_id}"\n'
        'description = "Teste."\n\n'
    )
    return head + "\n".join(steps)


class Lab:
    """Issues em YAML, Confluence e Jira locais num diretório do teste, e os workflows dados
    (sem eles, os de workflows/)."""

    def __init__(
        self, db_url, tmp_path, workflows: dict[str, str] | None = None, ttl_hours: float = 24
    ):
        self.settings = worker_settings(
            db_url,
            snapshot_dir=tmp_path / "issues",
            snapshot_write_dir=tmp_path / "jira-local",
            confluence_local_dir=tmp_path / "confluence-local",
        )
        self.settings.snapshot_dir.mkdir(parents=True)
        for key, fields in ISSUES.items():
            snapshot = {
                "issue_key": key,
                "project": "PSR",
                "issue_type": "Story",
                "fields": fields,
                "fetched_at": FETCHED.isoformat(),
            }
            (self.settings.snapshot_dir / f"{key}.yaml").write_text(yaml.safe_dump(snapshot))
        paths = LOCAL_CONFIG.paths
        if workflows is not None:
            directory = tmp_path / "workflows"
            directory.mkdir()
            for workflow_id, text in workflows.items():
                (directory / f"{workflow_id}.toml").write_text(text, "utf-8")
            paths = paths.model_copy(update={"workflows_dir": directory})
        approvals = LOCAL_CONFIG.approvals.model_copy(update={"ttl_hours": ttl_hours})
        self.config = LOCAL_CONFIG.model_copy(update={"paths": paths, "approvals": approvals})
        self.engine = make_engine(db_url)
        self.queue = run_queue(self.settings, self.engine)
        self.book = proposal_book(self.config, self.engine, self.queue)
        self.ana = user_id(self.engine, "ana")
        self.confluence = ConfluenceLocal(self.settings.confluence_local_dir)

    def start(self, workflow_id: str, issue_key: str = READY, **options) -> UUID:
        job = WorkflowRunInput(workflow_id=workflow_id, issue_key=issue_key, options=options)
        run, _ = self.queue.enqueue(self.ana, job, f"{workflow_id}-{issue_key}")
        self.drain()
        return run.id

    def drain(self) -> None:
        with open_worker(self.settings, self.config, {}, render=fake_render) as worker:
            while worker.run_once():
                pass

    def steps(self, run_id: UUID) -> tuple[dict, dict]:
        return self.queue.steps_of(run_id)

    def status(self, run_id: UUID) -> dict[str, tuple]:
        records, children = self.steps(run_id)
        return {
            step_id: (record["status"], record.get("proposal_status"), record.get("reason"))
            for step_id, record in records.items()
        } | {
            step_id: ("em andamento", child.status, None)
            for step_id, child in children.items()
            if step_id not in records
        }

    def approve(self, proposal_id: UUID) -> None:
        proposal = self.book.get(proposal_id)
        self.book.approve(proposal_id, self.ana, proposal.payload_hash)
        self.drain()

    def reject(self, proposal_id: UUID) -> None:
        self.book.reject(proposal_id, self.ana, "não")
        self.drain()

    def node_detail(self, run_id: UUID, node: str) -> dict:
        [event] = [e for e in self.queue.events(run_id) if e.node == node]
        return event.detail


@pytest.fixture
def lab(db_url, tmp_path):
    labs = []

    def make(workflows: dict[str, str], ttl_hours: float = 24) -> Lab:
        labs.append(Lab(db_url, tmp_path, workflows, ttl_hours))
        return labs[-1]

    yield make
    for made in labs:
        made.engine.dispose()


def gated(on_fail: str) -> str:
    return workflow(
        "gated",
        step("dor", "definition_of_ready"),
        step("sa", "solution_architect", when="step.dor.overall in [pass]", on_fail=on_fail),
        step("depois", "solution_architect"),
    )


def test_the_workflow_stops_when_the_condition_fails(lab):
    made = lab({"gated": gated("stop")})

    run_id = made.start("gated", NOT_READY)

    assert made.queue.get(run_id).status == "succeeded"
    reason = "step.dor.overall in [pass]: overall de dor é fail"
    assert made.status(run_id) == {
        "dor": ("succeeded", None, None),
        "sa": ("skipped", None, reason),
    }
    records, children = made.steps(run_id)
    assert records["dor"]["overall"] == "fail"
    assert list(children) == ["dor"]
    assert children["dor"].status == "succeeded"
    assert children["dor"].evaluation.overall == "fail"


def test_the_workflow_goes_on_past_a_skipped_step_with_continue(lab):
    made = lab({"gated": gated("continue")})

    run_id = made.start("gated", NOT_READY)

    assert made.queue.get(run_id).status == "succeeded"
    assert made.status(run_id) == {
        "dor": ("succeeded", None, None),
        "sa": ("skipped", None, "step.dor.overall in [pass]: overall de dor é fail"),
        "depois": ("succeeded", None, None),
    }
    _, children = made.steps(run_id)
    assert sorted(children) == ["depois", "dor"]


def test_the_workflow_runs_the_step_when_the_condition_holds(lab):
    made = lab({"gated": gated("stop")})

    run_id = made.start("gated", READY)

    assert made.status(run_id) == {
        "dor": ("succeeded", None, None),
        "sa": ("succeeded", None, None),
        "depois": ("succeeded", None, None),
    }


def test_a_failed_step_with_stop_fails_the_workflow_with_its_error(lab):
    made = lab({"gated": gated("stop")})

    run_id = made.start("gated", MISSING)

    run = made.queue.get(run_id)
    assert (run.status, run.error_code) == ("failed", "issue_not_found")
    records, children = made.steps(run_id)
    assert records == {"dor": {**records["dor"], "status": "failed"}}
    assert records["dor"]["error_code"] == "issue_not_found"
    assert (children["dor"].status, children["dor"].error_code) == ("failed", "issue_not_found")


ADR_THEN_DIAGRAMS = workflow(
    "adr_diagramas",
    step("adr", "adr_writer"),
    step("diagramas", "architecture_diagrams", inputs=["adr"]),
)


def test_a_step_with_a_proposal_pauses_the_workflow_and_the_approval_resumes_it(lab):
    made = lab({"adr_diagramas": ADR_THEN_DIAGRAMS})

    run_id = made.start("adr_diagramas")

    parent = made.queue.get(run_id)
    _, children = made.steps(run_id)
    adr = children["adr"]
    assert (parent.status, adr.status) == ("waiting", "waiting")
    assert parent.proposal_id == adr.proposal_id is not None
    assert list(children) == ["adr"]

    made.approve(adr.proposal_id)

    assert made.book.get(adr.proposal_id).status == "applied"
    parent = made.queue.get(run_id)
    _, children = made.steps(run_id)
    diagrams = children["diagramas"]
    assert (children["adr"].status, diagrams.status, parent.status) == (
        "succeeded",
        "waiting",
        "waiting",
    )
    assert parent.proposal_id == diagrams.proposal_id

    made.approve(diagrams.proposal_id)

    assert made.queue.get(run_id).status == "succeeded"
    assert made.status(run_id) == {
        "adr": ("succeeded", "applied", None),
        "diagramas": ("succeeded", "applied", None),
    }


def test_the_adr_artifact_reaches_the_context_of_the_diagrams_agent(lab):
    made = lab({"adr_diagramas": ADR_THEN_DIAGRAMS})
    run_id = made.start("adr_diagramas")
    made.approve(made.queue.get(run_id).proposal_id)

    _, children = made.steps(run_id)
    adr_context = made.node_detail(children["adr"].id, "load_context")
    diagrams_context = made.node_detail(children["diagramas"].id, "load_context")

    assert adr_context["pages"] == ""
    assert diagrams_context["pages"] == f"adr_writer:{READY}:adr"
    assert diagrams_context["chars"] > 0
    proposal = made.book.get(children["diagramas"].proposal_id)
    assert "1 página(s)" in proposal.rationale


@pytest.mark.parametrize("on_fail", ["stop", "continue"])
def test_a_rejected_proposal_follows_on_fail(lab, on_fail):
    made = lab(
        {
            "adr_dr": workflow(
                "adr_dr",
                step("adr", "adr_writer", on_fail=on_fail),
                step("dr", "dr_planner", inputs=["adr"]),
            )
        }
    )
    run_id = made.start("adr_dr")
    adr = made.steps(run_id)[1]["adr"]

    made.reject(adr.proposal_id)

    records, children = made.steps(run_id)
    assert records["adr"]["status"] == "not_applied"
    assert records["adr"]["proposal_status"] == "rejected"
    assert children["adr"].status == "cancelled"
    if on_fail == "stop":
        assert made.queue.get(run_id).status == "succeeded"
        assert "dr" not in children
    else:
        assert made.queue.get(run_id).status == "waiting"
        assert children["dr"].status == "waiting"
        assert made.node_detail(children["dr"].id, "load_context")["pages"] == ""


def test_an_expired_proposal_ends_the_step_like_a_rejection(lab):
    made = lab(
        {"adr_dr": workflow("adr_dr", step("adr", "adr_writer"), step("dr", "dr_planner"))},
        ttl_hours=0.5 / 3600,
    )
    run_id = made.start("adr_dr")
    adr = made.steps(run_id)[1]["adr"]

    time.sleep(0.6)
    made.drain()

    records, children = made.steps(run_id)
    assert (records["adr"]["status"], records["adr"]["proposal_status"]) == (
        "not_applied",
        "expired",
    )
    assert made.book.get(adr.proposal_id).status == "expired"
    assert made.queue.get(run_id).status == "succeeded"
    assert "dr" not in children
