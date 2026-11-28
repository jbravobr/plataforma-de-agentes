"""O agente gerador de ponta a ponta no modo local (snapshot): worker, contexto do Confluence
local, regras sobre o artefato, proposta, aprovação, página publicada e comentário."""

from datetime import timedelta

import pytest
import yaml
from builders import FETCHED, mandate, user_id
from workers import GEN_CONFIG, GENERATOR, worker_settings

from plataforma.confluence.local import ConfluenceLocal
from plataforma.confluence.ports import ARTIFACT_PROPERTY, PAYLOAD_PROPERTY
from plataforma.confluence.storage import paragraphs
from plataforma.db import make_engine
from plataforma.generation.comments import LocalComments
from plataforma.mandates.repository import Mandates
from plataforma.proposals.repository import Proposals
from plataforma.proposals.types import PageProposal
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import GenerationInput
from plataforma.runtime import clock, open_worker

pytestmark = pytest.mark.postgres

GEN_001 = mandate("GEN-001", fields=("contexto",), agents=(GENERATOR,))


class Local:
    def __init__(self, db_url, tmp_path):
        self.engine = make_engine(db_url)
        self.settings = worker_settings(
            db_url,
            snapshot_dir=tmp_path / "issues",
            snapshot_write_dir=tmp_path / "jira-local",
            confluence_local_dir=tmp_path / "confluence-local",
        )
        self.queue = RunQueue(self.engine, clock=clock, lease=timedelta(seconds=30), max_attempts=3)
        self.proposals = Proposals(self.engine, self.queue, clock=clock, ttl=timedelta(hours=24))
        self.confluence = ConfluenceLocal(self.settings.confluence_local_dir)
        self.comments = LocalComments(self.settings.snapshot_write_dir / "comments")
        self.ana = user_id(self.engine, "ana")
        self.bia = user_id(self.engine, "bia")
        Mandates(self.engine, clock=clock, fields=[], agents={GENERATOR}).load_yaml(
            "arquitetura", [GEN_001]
        )
        self.linked = self.confluence.create(
            "ARQ", None, "Visão do sistema de pedidos", paragraphs("Pedidos usa Postgres 12.")
        )
        self.issue(f"Ver {self.linked.url} e http://confluence.local/wiki/spaces/ARQ/pages/7.")

    def issue(self, description: str) -> None:
        directory = self.settings.snapshot_dir
        directory.mkdir(parents=True, exist_ok=True)
        snapshot = {
            "issue_key": "PSR-900",
            "project": "PSR",
            "issue_type": "Story",
            "fields": {"summary": "Migrar banco de pedidos", "description": description},
            "fetched_at": FETCHED.isoformat(),
        }
        (directory / "PSR-900.yaml").write_text(yaml.safe_dump(snapshot), "utf-8")

    def drain(self) -> None:
        with open_worker(self.settings, GEN_CONFIG, {}) as worker:
            while worker.run_once():
                pass

    def generate(self, key: str) -> tuple:
        job = GenerationInput(agent_id=GENERATOR, issue_key="PSR-900", options={"tom": "curto"})
        run, _ = self.queue.enqueue(self.ana, job, key)
        self.drain()
        run = self.queue.get(run.id)
        return run, self.proposals.get(run.proposal_id) if run.proposal_id else None


@pytest.fixture
def local(db_url, tmp_path):
    lab = Local(db_url, tmp_path)
    yield lab
    lab.engine.dispose()


def test_generation_waits_with_a_page_proposal_and_writes_nothing(local):
    run, proposal = local.generate("g1")

    assert (
        (run.status, run.error, run.model_alias) == ("waiting", None, "fake-gerador")
        if hasattr(run, "error")
        else (run.status, run.error_code, run.model_alias) == ("waiting", None, "fake-gerador")
    )
    assert isinstance(proposal, PageProposal)
    payload = proposal.payload
    assert (payload.title, payload.space_key, payload.parent_id, payload.base_version) == (
        "[PSR-900] Nota — Migrar banco de pedidos",
        "ARQ",
        "426096",
        None,
    )
    assert payload.artifact_id == f"{GENERATOR}:PSR-900:nota"
    assert "Visão do sistema de pedidos: Pedidos usa Postgres 12." in payload.body
    assert [(f.mandate_id, f.status) for f in proposal.findings] == [("GEN-001", "pass")]
    assert [a.name for a in proposal.attachments] == ["PSR-900-nota.md"]
    assert local.confluence.find_artifact("426096", payload.artifact_id, payload.title) is None
    assert local.comments.comments("PSR-900") == []
    loaded = next(e for e in local.queue.events(run.id) if e.node == "load_context")
    assert {k: loaded.detail[k] for k in ("pages", "skipped", "truncated")} == {
        "pages": local.linked.id,
        "skipped": "7:unreadable",
        "truncated": "",
    }
    assert [e.node for e in local.queue.events(run.id) if e.kind == "node_finished"] == [
        "load_context",
        "draft",
        "check_artifact",
        "review_rules",
        "open_proposal",
    ]


def test_approval_publishes_the_page_and_comments_once_then_a_new_version_updates_it(local):
    run, first = local.generate("g1")
    local.proposals.approve(first.id, local.bia, first.payload_hash)
    local.drain()

    done = local.proposals.get(first.id)
    assert (local.queue.get(run.id).status, done.status) == ("succeeded", "applied")
    page = local.confluence.find_artifact("426096", first.payload.artifact_id, "")
    stored = local.confluence.stored(page.id)
    assert (stored.version, stored.properties) == (
        1,
        {ARTIFACT_PROPERTY: first.payload.artifact_id, PAYLOAD_PROPERTY: first.payload_hash},
    )
    assert done.page_url == page.url
    [comment] = local.comments.comments("PSR-900")
    assert page.url in comment["text"]

    linked = local.linked
    local.confluence.update(linked.id, linked.title, paragraphs("Pedidos vai para o 16."), 2)
    _, second = local.generate("g2")
    assert second.payload.base_version == 1
    assert second.page_url == page.url
    assert second.base_text.splitlines()[:4] == [
        "resumo",
        "Migrar banco de pedidos",
        "contexto",
        "Visão do sistema de pedidos: Pedidos usa Postgres 12.",
    ]
    assert "Pedidos vai para o 16." in second.payload.body
    local.proposals.approve(second.id, local.bia, second.payload_hash)
    local.drain()

    assert local.proposals.get(second.id).status == "applied"
    assert local.confluence.stored(page.id).version == 2
    assert len(local.comments.comments("PSR-900")) == 1


def test_an_artifact_that_fails_its_own_checks_ends_the_run_without_a_proposal(local, monkeypatch):
    from plataforma.generation.fake import NoteArtifact

    monkeypatch.setattr(NoteArtifact, "problems", lambda self: ["fontes: nenhuma"])

    run, proposal = local.generate("g1")

    assert (run.status, run.error_code, proposal) == ("failed", "domain_rule", None)
