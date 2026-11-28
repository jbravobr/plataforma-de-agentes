"""Agente gerador de ponta a ponta no modo OAuth: API, worker e a Atlassian falsa (Jira e
Confluence) por httpx.MockTransport. Quem pede lê a issue e as páginas com o próprio token;
a página e o comentário saem com o token de quem aprovou, e só depois da aprovação."""

import pytest
from atlassian import READ_WRITE, FakeAtlassian
from builders import as_user, mandate
from fake_confluence import HOME
from fake_jira import WorkerKilled, adf
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_api_jira import callback, start
from test_worker import wait_for
from workers import GEN_CONFIG, GENERATOR, OAUTH, worker_settings

from plataforma.api.app import create_app
from plataforma.confluence.ports import ARTIFACT_PROPERTY, PAYLOAD_PROPERTY
from plataforma.db import make_engine
from plataforma.generation.comments import JiraComments
from plataforma.mandates.repository import Mandates
from plataforma.proposals.store import ProposalRow
from plataforma.runtime import clock, open_worker

pytestmark = pytest.mark.postgres

ANA, BIA = as_user("ana"), as_user("bia")
READ = (
    "read:jira-work",
    "read:confluence-content.all",
    "read:confluence-props",
    "search:confluence",
)
PUBLISH = (
    *READ_WRITE,
    *READ[1:],
    "write:confluence-file",
    "read:page:confluence",
    "write:page:confluence",
)
VISAO = "https://org.atlassian.net/wiki/spaces/ARQ/pages/1001/Visao"
TITLE = "[PSR-431] Nota — Migrar banco"


@pytest.fixture
def atlassian():
    fake = FakeAtlassian()
    fake.confluence.add_page("1001", "Visão de pedidos", "<p>Pedidos usa Postgres 12.</p>")
    fake.confluence.add_page("1002", "Plano secreto", "<p>Segredo.</p>")
    fake.confluence.hidden["1002"] = {"ana"}
    issue = fake.jira.issues["PSR-431"]["fields"]
    issue["description"] = adf(f"Precisamos migrar. Ver {VISAO}.")
    fake.jira.remote_links["PSR-431"] = [
        {
            "globalId": "appId=x&pageId=1002",
            "object": {"url": "https://org.atlassian.net/wiki/x/Ab"},
        }
    ]
    return fake


@pytest.fixture
def settings(db_url):
    return worker_settings(db_url, jira_access="oauth", **OAUTH)


@pytest.fixture
def api(db_url, settings, atlassian):
    engine = make_engine(db_url)
    rule = mandate("GEN-001", fields=("contexto",), agents=(GENERATOR,))
    Mandates(engine, clock=clock, fields=[], agents={GENERATOR}).load_yaml("arquitetura", [rule])
    engine.dispose()
    app = create_app(settings, config=GEN_CONFIG, atlassian_transport=atlassian.transport)
    with TestClient(app, follow_redirects=False) as client:
        yield client


@pytest.fixture
def drain(settings, atlassian):
    def run() -> None:
        with open_worker(
            settings, GEN_CONFIG, {}, atlassian_transport=atlassian.transport
        ) as worker:
            while worker.run_once():
                pass

    return run


def connect(api, atlassian, user: str, scopes: tuple[str, ...]) -> dict:
    atlassian.consent(scopes)
    response = callback(api, start(api, user), user=user, code=atlassian.authorize(user))
    assert response.status_code == 200, response.text
    return response.json()


def generate(api, drain, key="g1") -> tuple[dict, dict]:
    response = api.post(
        f"/api/v1/agents/{GENERATOR}/runs",
        json={
            "input": {"issue_key": "PSR-431", "options": {"tom": "curto"}},
            "idempotency_key": key,
        },
        headers=ANA,
    )
    assert response.status_code == 202, response.text
    drain()
    run = api.get(f"/api/v1/runs/{response.json()['run_id']}", headers=ANA).json()
    assert (run["kind"], run["status"], run["error"]) == ("generation", "waiting", None), run
    return run, api.get(f"/api/v1/proposals/{run['proposal_id']}", headers=ANA).json()


def approve(api, proposal: dict, who: dict) -> None:
    body = {"payload_hash": proposal["payload_hash"]}
    response = api.post(f"/api/v1/proposals/{proposal['id']}/approve", json=body, headers=who)
    assert (response.status_code, response.json()["status"]) == (200, "approved"), response.text


def status_of(api, proposal: dict) -> tuple[str, str | None]:
    current = api.get(f"/api/v1/proposals/{proposal['id']}", headers=ANA).json()
    return current["status"], current["error_code"]


def published(atlassian) -> list[dict]:
    return [p for p in atlassian.confluence.children(HOME) if p["id"] not in ("1001", "1002")]


def test_the_context_is_read_with_the_requester_token_and_skips_what_she_cannot_read(
    api, atlassian, drain
):
    connect(api, atlassian, "ana", READ)

    run, proposal = generate(api, drain)

    reads = [r for r in atlassian.confluence.requests if r.method == "GET"]
    assert {atlassian.bearer_owner(r) for r in reads} == {"ana"}
    events = api.get(f"/api/v1/runs/{run['id']}/events", headers=ANA).json()
    loaded = next(e for e in events if e["node"] == "load_context")["detail"]
    assert (loaded["pages"], loaded["skipped"]) == (
        "1001",
        "https://org.atlassian.net/wiki/x/Ab:unresolved,1002:unreadable",
    )
    assert "Visão de pedidos: Pedidos usa Postgres 12." in proposal["new_text"]
    assert "Segredo" not in proposal["new_text"]


def test_the_proposal_detail_has_what_the_diff_screen_needs(api, atlassian, drain):
    connect(api, atlassian, "ana", READ)

    run, proposal = generate(api, drain)

    assert proposal["kind"] == "page_publish"
    assert proposal["payload"] | {"body": "…", "attachments": "…"} == {
        "issue_key": "PSR-431",
        "artifact_id": f"{GENERATOR}:PSR-431:nota",
        "space_key": "ARQ",
        "parent_id": HOME,
        "title": TITLE,
        "body": "…",
        "attachments": "…",
        "base_version": None,
        "sources": [
            {
                "page_id": "1001",
                "title": "Visão de pedidos",
                "url": "https://org.atlassian.net/wiki/spaces/ARQ/pages/1001",
            }
        ],
    }
    assert (proposal["base_text"], proposal["page_url"]) == (None, None)
    assert proposal["new_text"].splitlines()[:2] == ["resumo", "Migrar banco"]
    [attachment] = proposal["attachments"]
    assert (attachment["name"], attachment["media_type"]) == ("PSR-431-nota.md", "text/markdown")
    assert [(f["mandate_id"], f["status"]) for f in proposal["findings"]] == [("GEN-001", "pass")]
    assert [m["id"] for m in proposal["mandates"]] == ["GEN-001"]
    assert proposal["requested_by"]["display_name"] == "ana"
    listed = api.get("/api/v1/proposals", headers=ANA).json()["items"]
    assert [(p["kind"], p["title"], p["mandate_id"]) for p in listed] == [
        ("page_publish", TITLE, None)
    ]
    job = api.get(f"/api/v1/runs/{run['id']}", headers=ANA).json()
    assert job["agent_id"] == GENERATOR


def test_nothing_reaches_confluence_or_the_issue_without_approval(api, atlassian, drain):
    connect(api, atlassian, "ana", READ)
    _, proposal = generate(api, drain)

    rejected = api.post(
        f"/api/v1/proposals/{proposal['id']}/reject", json={"note": "não"}, headers=ANA
    )
    drain()

    assert rejected.json()["status"] == "rejected"
    assert atlassian.confluence.writes() == []
    assert atlassian.jira.comment_posts() == []
    assert published(atlassian) == []


@pytest.mark.parametrize("approver", ["bia", "ana"])
def test_the_page_and_the_comment_go_out_with_the_token_of_whoever_approved(
    api, atlassian, drain, approver
):
    connect(api, atlassian, "ana", PUBLISH if approver == "ana" else READ)
    if approver == "bia":
        connect(api, atlassian, "bia", PUBLISH)
    run, proposal = generate(api, drain)
    before = len(atlassian.confluence.requests)

    approve(api, proposal, as_user(approver))
    drain()

    assert status_of(api, proposal) == ("applied", None)
    assert api.get(f"/api/v1/runs/{run['id']}", headers=ANA).json()["status"] == "succeeded"
    publishing = atlassian.confluence.requests[before:]
    assert {atlassian.bearer_owner(r) for r in publishing} == {approver}
    [page] = published(atlassian)
    assert (page["title"], page["version"]) == (TITLE, 1)
    assert page["properties"][ARTIFACT_PROPERTY]["value"] == f"{GENERATOR}:PSR-431:nota"
    assert page["properties"][PAYLOAD_PROPERTY]["value"] == proposal["payload_hash"]
    assert list(page["attachments"]) == ["PSR-431-nota.md"]
    [post] = atlassian.jira.comment_posts()
    assert atlassian.bearer_owner(post) == approver
    url = f"https://org.atlassian.net/wiki/spaces/ARQ/pages/{page['id']}"
    detail = api.get(f"/api/v1/proposals/{proposal['id']}", headers=ANA).json()
    assert detail["page_url"] == url
    [comment] = atlassian.jira.comments["PSR-431"]
    assert url in str(comment["body"])


def test_who_cannot_read_a_page_of_the_context_neither_sees_nor_decides(api, atlassian, drain):
    atlassian.confluence.hidden["1001"] = {"bia"}
    connect(api, atlassian, "ana", READ)
    connect(api, atlassian, "bia", PUBLISH)
    _, proposal = generate(api, drain)
    path = f"/api/v1/proposals/{proposal['id']}"

    seen = api.get(path, headers=BIA)
    shown = {"payload_hash": proposal["payload_hash"]}
    approved = api.post(f"{path}/approve", json=shown, headers=BIA)
    rejected = api.post(f"{path}/reject", json={"note": "não"}, headers=BIA)

    assert [r.status_code for r in (seen, approved, rejected)] == [404, 404, 404]
    assert [(p["page_id"], p["title"]) for p in proposal["payload"]["sources"]] == [
        ("1001", "Visão de pedidos")
    ]
    assert status_of(api, proposal) == ("pending", None)


@pytest.mark.xfail(strict=True, reason="a proposta de página não guarda o site do Jira")
def test_the_page_proposal_keeps_the_jira_site_of_the_requester(api, atlassian, drain):
    connect(api, atlassian, "ana", READ)

    _, proposal = generate(api, drain)

    assert proposal["payload"]["cloud_id"] == atlassian.sites[0]["id"]


def test_approving_a_page_needs_the_publish_scopes(api, atlassian, drain):
    publisher = connect(api, atlassian, "bia", PUBLISH)
    reader = connect(api, atlassian, "ana", (*READ_WRITE, *READ[1:]))
    _, proposal = generate(api, drain)

    refused = api.post(
        f"/api/v1/proposals/{proposal['id']}/approve",
        json={"payload_hash": proposal["payload_hash"]},
        headers=ANA,
    )

    assert (reader["can_write"], reader["can_publish"]) == (True, False)
    assert publisher["can_publish"] is True
    assert (refused.status_code, refused.json()["code"]) == (409, "confluence_scope_missing")
    assert status_of(api, proposal) == ("pending", None)


def test_a_page_edited_after_the_proposal_is_stale_and_nothing_is_written(api, atlassian, drain):
    existing = atlassian.confluence.add_page("2001", TITLE, "<p>v1</p>")
    existing["properties"][ARTIFACT_PROPERTY] = {
        "id": "1",
        "value": f"{GENERATOR}:PSR-431:nota",
        "version": 1,
    }
    connect(api, atlassian, "ana", READ)
    connect(api, atlassian, "bia", PUBLISH)
    _, proposal = generate(api, drain)
    assert (proposal["payload"]["base_version"], proposal["base_text"]) == (1, "v1")
    atlassian.confluence.edit("2001", "<p>v2, editada por uma pessoa</p>")

    approve(api, proposal, BIA)
    drain()

    assert status_of(api, proposal) == ("stale", None)
    assert atlassian.confluence.writes() == []
    assert atlassian.jira.comment_posts() == []
    assert atlassian.confluence.pages["2001"]["body"] == "<p>v2, editada por uma pessoa</p>"


def test_a_payload_changed_after_approval_publishes_nothing(db_url, api, atlassian, drain):
    connect(api, atlassian, "ana", READ)
    connect(api, atlassian, "bia", PUBLISH)
    _, proposal = generate(api, drain)
    approve(api, proposal, BIA)
    engine = make_engine(db_url)
    with Session(engine) as session, session.begin():
        changed = {**proposal["payload"], "body": "<p>Apague tudo.</p>"}
        session.execute(update(ProposalRow).values(page=changed))
    engine.dispose()

    drain()

    assert status_of(api, proposal) == ("failed", "payload_mismatch")
    assert atlassian.confluence.writes() == []
    assert atlassian.jira.comment_posts() == []


def test_a_worker_killed_after_publishing_neither_republishes_nor_comments_twice(
    api, atlassian, drain, settings, monkeypatch
):
    connect(api, atlassian, "ana", READ)
    connect(api, atlassian, "bia", PUBLISH)
    run, proposal = generate(api, drain)
    approve(api, proposal, BIA)
    create = JiraComments.create

    def comment_then_die(self, *args):
        create(self, *args)
        raise WorkerKilled

    monkeypatch.setattr(JiraComments, "create", comment_then_die)
    with pytest.raises(WorkerKilled):
        drain()
    monkeypatch.setattr(JiraComments, "create", create)
    assert status_of(api, proposal) == ("writing", None)
    writes = len(atlassian.confluence.writes())

    with open_worker(settings, GEN_CONFIG, {}, atlassian_transport=atlassian.transport) as survivor:

        def done() -> bool:
            survivor.run_once()
            return api.get(f"/api/v1/runs/{run['id']}", headers=ANA).json()["status"] == "succeeded"

        wait_for(done, 30, "o worker sobrevivente reconciliar a publicação")

    assert status_of(api, proposal) == ("applied", None)
    assert len(atlassian.confluence.writes()) == writes
    assert len(published(atlassian)) == 1
    assert len(atlassian.jira.comment_posts()) == 1
    assert len(atlassian.jira.comments["PSR-431"]) == 1


def test_options_an_evaluation_agent_does_not_take_are_refused(db_url, overlay_dir):
    from workers import CONFIG

    settings = worker_settings(db_url, snapshot_write_dir=overlay_dir)
    with TestClient(create_app(settings, config=CONFIG)) as client:
        response = client.post(
            "/api/v1/agents/solution_architect/runs",
            json={"input": {"issue_key": "PSR-431", "options": {"x": 1}}, "idempotency_key": "k"},
            headers=ANA,
        )
        agents = client.get("/api/v1/agents", headers=ANA).json()

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert {agent["id"]: agent["flow"] for agent in agents}["solution_architect"] == "evaluation"
