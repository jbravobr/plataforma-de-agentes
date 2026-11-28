"""Os três agentes geradores de ponta a ponta no modo local (snapshot), pela API: pedir, o
worker gera e para com a proposta de publicação, aprovar, o worker publica a página no
Confluence local com os anexos e comenta o link na issue."""

import pytest
import yaml
from builders import FETCHED, as_user
from fastapi.testclient import TestClient
from test_diagram_svg import AVAILABLE
from workers import CONFIG, ROOT, worker_settings

from plataforma.api.app import create_app
from plataforma.config import load_platform_config
from plataforma.confluence.local import ConfluenceLocal
from plataforma.confluence.ports import ARTIFACT_PROPERTY, PAYLOAD_PROPERTY
from plataforma.confluence.storage import paragraphs
from plataforma.generation.comments import LocalComments
from plataforma.generation.figures import render_figures
from plataforma.generation.types import Attachment
from plataforma.generators.diagrams import KINDS
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres

ANA, BIA = as_user("ana"), as_user("bia")
ISSUE = "PSR-950"
SUMMARY = "Migrar banco de pedidos"
PARENT = "426096"
LOCAL_CONFIG = CONFIG.model_copy(
    update={"generation": load_platform_config(ROOT / "config" / "platform.toml").generation}
)
"""Os agentes de agents/ com os destinos reais do platform.toml (ARQ, página-pai 426096)."""


def fake_render(figures) -> dict[str, str]:
    return {
        name: f'<svg xmlns="http://www.w3.org/2000/svg"><title>{name}</title></svg>'
        for name in figures
    }


class Local:
    def __init__(self, db_url, tmp_path, render):
        self.settings = worker_settings(
            db_url,
            snapshot_dir=tmp_path / "issues",
            snapshot_write_dir=tmp_path / "jira-local",
            confluence_local_dir=tmp_path / "confluence-local",
        )
        self.render = render
        self.confluence = ConfluenceLocal(self.settings.confluence_local_dir)
        self.comments = LocalComments(self.settings.snapshot_write_dir / "comments")
        self.linked = self.confluence.create(
            "ARQ",
            None,
            "Visão do sistema de pedidos",
            paragraphs("Pedidos roda em produção na AWS. Risco: o backup do banco é diário."),
        )
        directory = self.settings.snapshot_dir
        directory.mkdir(parents=True)
        snapshot = {
            "issue_key": ISSUE,
            "project": "PSR",
            "issue_type": "Story",
            "fields": {
                "summary": SUMMARY,
                "description": f"O Postgres 12 sai de suporte. Ver {self.linked.url}.",
            },
            "fetched_at": FETCHED.isoformat(),
        }
        (directory / f"{ISSUE}.yaml").write_text(yaml.safe_dump(snapshot), "utf-8")

    def drain(self) -> None:
        with open_worker(self.settings, LOCAL_CONFIG, {}, render=self.render) as worker:
            while worker.run_once():
                pass

    def generate(
        self, api, agent: str, options: dict | None = None, key: str = "1"
    ) -> tuple[dict, dict]:
        given = {"issue_key": ISSUE, **({"options": options} if options is not None else {})}
        response = api.post(
            f"/api/v1/agents/{agent}/runs",
            json={"input": given, "idempotency_key": f"{agent}-{key}"},
            headers=ANA,
        )
        assert response.status_code == 202, response.text
        self.drain()
        run = api.get(f"/api/v1/runs/{response.json()['run_id']}", headers=ANA).json()
        assert (run["kind"], run["status"], run["error"]) == ("generation", "waiting", None), run
        proposal = api.get(f"/api/v1/proposals/{run['proposal_id']}", headers=ANA).json()
        return run, proposal

    def approve_and_publish(self, api, proposal: dict) -> dict:
        body = {"payload_hash": proposal["payload_hash"]}
        response = api.post(f"/api/v1/proposals/{proposal['id']}/approve", json=body, headers=BIA)
        assert response.status_code == 200, response.text
        self.drain()
        return api.get(f"/api/v1/proposals/{proposal['id']}", headers=ANA).json()


def lab_with(db_url, tmp_path, render):
    lab = Local(db_url, tmp_path, render)
    with TestClient(create_app(lab.settings, config=LOCAL_CONFIG)) as api:
        yield lab, api


@pytest.fixture
def local(db_url, tmp_path):
    yield from lab_with(db_url, tmp_path, fake_render)


AGENTS = {
    "architecture_diagrams": (
        {"diagram_kinds": ["workflow", "c4_context"]},
        "Diagramas de arquitetura",
        "diagramas",
        ["PSR-950-c4_context", "PSR-950-workflow"],
        ["DIA-001", "DIA-002", "DIA-003", "DIA-004"],
    ),
    "adr_writer": (
        None,
        "ADR",
        "adr",
        ["PSR-950-adr-c4_context"],
        ["ADR-001", "ADR-002", "ADR-003", "ADR-004"],
    ),
    "dr_planner": (
        None,
        "Plano de DR",
        "plano_dr",
        ["PSR-950-dr-infra_cloud"],
        ["DRP-001", "DRP-002", "DRP-003", "DRP-004"],
    ),
}


@pytest.mark.parametrize("agent", AGENTS)
def test_each_generator_publishes_its_page_with_attachments_only_after_approval(local, agent):
    lab, api = local
    options, label, kind, figures, rules = AGENTS[agent]

    run, proposal = lab.generate(api, agent, options)

    payload = proposal["payload"]
    title = f"[{ISSUE}] {label} — {SUMMARY}"
    artifact_id = f"{agent}:{ISSUE}:{kind}"
    assert (run["model_alias"], run["prompt_version"].split("@")[0]) == ("fake-gerador", agent)
    assert (proposal["kind"], proposal["status"]) == ("page_publish", "pending")
    assert (payload["title"], payload["space_key"], payload["parent_id"]) == (title, "ARQ", PARENT)
    assert payload["artifact_id"] == artifact_id
    files = [f"{name}.{ext}" for name in figures for ext in ("mmd", "drawio", "svg")]
    assert [a["name"] for a in proposal["attachments"]] == files
    assert payload["body"].count("<ac:image") == len(figures)
    assert sorted(f["mandate_id"] for f in proposal["findings"]) == rules
    assert sorted(m["id"] for m in proposal["mandates"]) == rules
    assert lab.linked.url in proposal["new_text"]
    assert lab.confluence.find_artifact(PARENT, artifact_id, title) is None
    assert lab.comments.comments(ISSUE) == []

    done = lab.approve_and_publish(api, proposal)

    assert done["status"] == "applied"
    page = lab.confluence.find_artifact(PARENT, artifact_id, title)
    stored = lab.confluence.stored(page.id)
    assert (stored.title, stored.version, stored.body) == (title, 1, payload["body"])
    assert stored.properties == {
        ARTIFACT_PROPERTY: artifact_id,
        PAYLOAD_PROPERTY: proposal["payload_hash"],
    }
    for attachment in proposal["attachments"]:
        assert lab.confluence.attachment(page.id, attachment["name"]) == attachment["content"]
    assert done["page_url"] == page.url
    [comment] = lab.comments.comments(ISSUE)
    assert page.url in comment["text"]
    assert f"plataforma:{artifact_id}" in comment["text"]


def test_the_adr_rules_quote_the_artifact_sections_not_the_issue_fields(local):
    lab, api = local

    _, proposal = lab.generate(api, "adr_writer")

    findings = {f["mandate_id"]: f for f in proposal["findings"]}
    assert {rule: f["status"] for rule, f in findings.items()} == dict.fromkeys(
        ["ADR-001", "ADR-002", "ADR-003", "ADR-004"], "pass"
    )
    assert [e["field"] for f in findings.values() for e in f["evidence"]] == [
        "contexto",
        "opcoes",
        "consequencias",
        "diagrama",
    ]
    assert "Data: 2026-11-01" in proposal["new_text"]


def test_a_failing_rule_shows_on_the_proposal_and_does_not_block_the_publication(local):
    lab, api = local

    _, proposal = lab.generate(api, "dr_planner")

    assert "Risco: o backup do banco é diário." in proposal["new_text"]
    findings = {f["mandate_id"]: f for f in proposal["findings"]}
    assert {rule: f["status"] for rule, f in findings.items()} == {
        "DRP-001": "fail",
        "DRP-002": "pass",
        "DRP-003": "pass",
        "DRP-004": "pass",
    }
    assert findings["DRP-001"]["evidence"][0]["excerpt"] == "O Postgres 12 sai de suporte."
    assert lab.approve_and_publish(api, proposal)["status"] == "applied"


@pytest.fixture
def six(db_url, tmp_path):
    yield from lab_with(db_url, tmp_path, render_figures if AVAILABLE else fake_render)


def test_one_run_draws_the_six_diagram_kinds_on_one_page(six):
    lab, api = six

    _, proposal = lab.generate(api, "architecture_diagrams", {"diagram_kinds": list(KINDS)})

    names = [f"{ISSUE}-{kind}" for kind in KINDS]
    attachments = {a["name"]: a for a in proposal["attachments"]}
    assert list(attachments) == [f"{n}.{ext}" for n in names for ext in ("mmd", "drawio", "svg")]
    assert all(attachments[f"{n}.svg"]["content"].startswith("<svg") for n in names)
    assert all(attachments[f"{n}.drawio"]["content"].startswith("<mxfile") for n in names)
    assert proposal["payload"]["body"].count("<ac:image") == 6
    statuses = {f["mandate_id"]: f["status"] for f in proposal["findings"]}
    assert statuses == {"DIA-001": "pass", "DIA-002": "pass", "DIA-003": "pass", "DIA-004": "fail"}
    done = lab.approve_and_publish(api, proposal)
    page = lab.confluence.find_artifact(PARENT, f"architecture_diagrams:{ISSUE}:diagramas", "")
    assert done["status"] == "applied"
    assert all(lab.confluence.attachment(page.id, name) for name in attachments)


def test_a_version_with_fewer_kinds_lists_the_old_attachments_it_leaves_and_deletes_none(local):
    lab, api = local
    agent = "architecture_diagrams"
    _, first = lab.generate(api, agent, {"diagram_kinds": ["workflow", "c4_context"]})
    lab.approve_and_publish(api, first)
    page = lab.confluence.find_artifact(PARENT, first["payload"]["artifact_id"], "")
    manual = Attachment(name="quadro.png", media_type="image/png", content="x")
    lab.confluence.attach(page.id, manual)

    _, second = lab.generate(api, agent, {"diagram_kinds": ["workflow"]}, key="2")

    old = [f"{ISSUE}-c4_context.{ext}" for ext in ("mmd", "drawio", "svg")]
    assert second["payload"]["orphan_attachments"] == old
    assert f"{ISSUE}-c4_context" not in second["payload"]["body"]
    assert lab.approve_and_publish(api, second)["status"] == "applied"
    assert all(lab.confluence.attachment(page.id, name) for name in [*old, "quadro.png"])
