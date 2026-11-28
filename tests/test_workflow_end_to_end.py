"""O workflow de exemplo `issue_completa` de ponta a ponta no modo local, pela API: issue pronta
no snapshot, Confluence e Jira locais, avaliador e geradores fake. DoR e arquitetura passam,
e o ADR, os diagramas e o plano de DR param cada um na proposta de publicação; uma aprovação
por publicação leva o workflow até o fim, com o artefato de cada passo no contexto do seguinte."""

import pytest
from builders import as_user, user_id
from fastapi.testclient import TestClient
from test_workflow_run import ISSUES, READY, Lab

from plataforma.api.app import create_app
from plataforma.generation.comments import LocalComments
from plataforma.runtime import SharedGate

pytestmark = pytest.mark.postgres

ANA, BIA = as_user("ana"), as_user("bia")
PAGES = [
    f"[{READY}] ADR — {ISSUES[READY]['summary']}",
    f"[{READY}] Diagramas de arquitetura — {ISSUES[READY]['summary']}",
    f"[{READY}] Plano de DR — {ISSUES[READY]['summary']}",
]


@pytest.fixture
def local(db_url, tmp_path):
    lab = Lab(db_url, tmp_path)
    with TestClient(create_app(lab.settings, config=lab.config)) as api:
        yield lab, api
    lab.engine.dispose()


def steps(api, run_id: str) -> dict[str, dict]:
    run = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    return {step["id"]: step for step in run["steps"]}


def statuses(api, run_id: str) -> list[tuple[str, str]]:
    return [(step_id, step["status"]) for step_id, step in steps(api, run_id).items()]


def approve(lab: Lab, api, proposal_id: str) -> None:
    proposal = api.get(f"/api/v1/proposals/{proposal_id}", headers=BIA).json()
    body = {"payload_hash": proposal["payload_hash"]}
    response = api.post(f"/api/v1/proposals/{proposal_id}/approve", json=body, headers=BIA)
    assert response.status_code == 200, response.text
    lab.drain()


def context_pages(api, run_id: str) -> str:
    events = api.get(f"/api/v1/runs/{run_id}/events", headers=ANA).json()
    [loaded] = [event for event in events if event["node"] == "load_context"]
    return loaded["detail"]["pages"]


def test_the_example_workflow_runs_end_to_end_with_one_approval_per_page(local):
    lab, api = local
    options = {"diagramas": {"diagram_kinds": ["workflow"]}}
    body = {"input": {"issue_key": READY, "options_by_step": options}, "idempotency_key": "e2e"}
    created = api.post("/api/v1/workflows/issue_completa/runs", json=body, headers=ANA)
    assert created.status_code == 202, created.text
    run_id = created.json()["run_id"]

    lab.drain()

    assert statuses(api, run_id) == [
        ("dor", "succeeded"),
        ("arquitetura", "succeeded"),
        ("adr", "waiting"),
        ("diagramas", "pending"),
        ("dr", "pending"),
    ]
    found = steps(api, run_id)
    assert (found["dor"]["overall"], found["arquitetura"]["overall"]) == ("pass", "pass")
    run = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    assert (run["status"], run["proposal_id"]) == ("waiting", found["adr"]["proposal_id"])

    approve(lab, api, found["adr"]["proposal_id"])
    found = steps(api, run_id)
    assert (found["adr"]["status"], found["diagramas"]["status"]) == ("succeeded", "waiting")
    approve(lab, api, found["diagramas"]["proposal_id"])
    found = steps(api, run_id)
    assert (found["diagramas"]["status"], found["dr"]["status"]) == ("succeeded", "waiting")
    approve(lab, api, found["dr"]["proposal_id"])

    run = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    found = steps(api, run_id)
    assert (run["status"], run["error"]) == ("succeeded", None)
    assert [(s["id"], s["status"], s["proposal_status"]) for s in run["steps"]] == [
        ("dor", "succeeded", None),
        ("arquitetura", "succeeded", None),
        ("adr", "succeeded", "applied"),
        ("diagramas", "succeeded", "applied"),
        ("dr", "succeeded", "applied"),
    ]
    assert sorted(page.title for page in lab.confluence._stored()) == PAGES
    comments = LocalComments(lab.settings.snapshot_write_dir / "comments").comments(READY)
    assert len(comments) == 3
    assert context_pages(api, found["adr"]["run_id"]) == ""
    assert context_pages(api, found["diagramas"]["run_id"]) == f"adr_writer:{READY}:adr"
    assert context_pages(api, found["dr"]["run_id"]) == (
        f"adr_writer:{READY}:adr,architecture_diagrams:{READY}:diagramas"
    )
    diagrams = api.get(f"/api/v1/runs/{found['diagramas']['run_id']}", headers=ANA).json()
    assert (diagrams["kind"], diagrams["parent_run_id"], diagrams["step_id"]) == (
        "generation",
        run_id,
        "diagramas",
    )
    proposal = api.get(f"/api/v1/proposals/{found['diagramas']['proposal_id']}", headers=ANA)
    names = [attachment["name"] for attachment in proposal.json()["attachments"]]
    assert names == [f"{READY}-workflow.{ext}" for ext in ("mmd", "drawio", "svg")]


@pytest.mark.xfail(
    strict=True, reason="a página que só o ADR leu não entra nas fontes dos diagramas"
)
def test_a_page_only_the_adr_read_still_guards_the_diagrams_proposal(db_url, tmp_path, monkeypatch):
    """O ADR lê a página restrita P; nos diagramas, o ADR dado pronto ocupa todo o contexto e
    P fica fora (context_full). Quem não lê P não vê nem aprova a proposta dos diagramas."""
    lab = Lab(db_url, tmp_path)
    limits = lab.config.generation.model_copy(
        update={"max_page_chars": 300, "max_context_chars": 300}
    )
    lab.config = lab.config.model_copy(update={"generation": limits})
    secret = lab.confluence.create("ARQ", None, "Plano restrito", "<p>Senha do banco.</p>")
    issue = (lab.settings.snapshot_dir / f"{READY}.yaml").read_text("utf-8")
    link = f" Ver {secret.url}."
    (lab.settings.snapshot_dir / f"{READY}.yaml").write_text(
        issue.replace("do DBA.", "do DBA." + link), "utf-8"
    )
    bia = user_id(lab.engine, "bia")
    monkeypatch.setattr(
        SharedGate, "can_read_page", lambda _self, user, page: (user, page) != (bia, secret.id)
    )
    with TestClient(create_app(lab.settings, config=lab.config)) as api:
        body = {"input": {"issue_key": READY}, "idempotency_key": "restrita"}
        run_id = api.post("/api/v1/workflows/issue_completa/runs", json=body, headers=ANA)
        lab.drain()
        adr = steps(api, run_id.json()["run_id"])["adr"]["proposal_id"]
        shown = api.get(f"/api/v1/proposals/{adr}", headers=ANA).json()
        api.post(
            f"/api/v1/proposals/{adr}/approve",
            json={"payload_hash": shown["payload_hash"]},
            headers=ANA,
        )
        lab.drain()
        found = steps(api, run_id.json()["run_id"])
        diagrams = found["diagramas"]["proposal_id"]
        path = f"/api/v1/proposals/{diagrams}"
        seen = api.get(path, headers=BIA)
        approved = api.post(f"{path}/approve", json={"payload_hash": "0" * 64}, headers=BIA)
        mine = api.get(path, headers=ANA).json()
    lab.engine.dispose()

    assert context_pages(api, found["diagramas"]["run_id"]) == f"adr_writer:{READY}:adr"
    assert [(seen.status_code), approved.status_code] == [404, 404]
    assert [source["page_id"] for source in mine["payload"]["sources"]] == [secret.id]
