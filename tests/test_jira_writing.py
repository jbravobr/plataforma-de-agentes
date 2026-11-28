"""Proposta de ponta a ponta no modo OAuth: API, worker e a Atlassian falsa por
httpx.MockTransport. Quem pede lê com o próprio token; o PUT sai com o token de quem aprovou."""

import json

import pytest
from atlassian import READ_WRITE, FakeAtlassian
from builders import as_user
from fake_jira import WorkerKilled
from test_api_jira import callback, oauth_client, start
from test_worker import wait_for
from workers import CONFIG, OAUTH, worker_settings

from plataforma.jira.adf import text_to_adf
from plataforma.proposals.writers import JiraFieldWriter
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres

ANA = as_user("ana")
PSR_431 = "/rest/api/3/issue/PSR-431"


@pytest.fixture
def atlassian():
    return FakeAtlassian()


@pytest.fixture
def settings(db_url):
    return worker_settings(db_url, jira_access="oauth", **OAUTH)


@pytest.fixture
def api(db_url, atlassian):
    with oauth_client(db_url, atlassian) as client:
        yield client


@pytest.fixture
def drain(settings, atlassian):
    def run() -> None:
        with open_worker(settings, CONFIG, {}, atlassian_transport=atlassian.transport) as worker:
            while worker.run_once():
                pass

    return run


def connect(api, atlassian, user: str, scopes: tuple[str, ...]) -> None:
    atlassian.consent(scopes)
    response = callback(api, start(api, user), user=user, code=atlassian.authorize(user))
    assert response.status_code == 200, response.text
    assert response.json()["can_write"] == ("write:jira-work" in scopes)


def waiting_proposal(api, drain) -> tuple[str, dict]:
    """Ana avalia PSR-431 (ARQ-014 fail) e pede a proposta; o run para em waiting."""
    source = api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-431"}, "idempotency_key": "origem"},
        headers=ANA,
    ).json()["run_id"]
    drain()
    run_id = api.post(
        f"/api/v1/runs/{source}/findings/ARQ-014/proposals",
        json={"idempotency_key": "proposta"},
        headers=ANA,
    ).json()["run_id"]
    drain()
    run = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    assert (run["status"], run["error"]) == ("waiting", None), run
    return run_id, api.get(f"/api/v1/proposals/{run['proposal_id']}", headers=ANA).json()


def approve(api, proposal: dict, who: str) -> None:
    body = {"payload_hash": proposal["payload_hash"]}
    response = api.post(
        f"/api/v1/proposals/{proposal['id']}/approve", json=body, headers=as_user(who)
    )
    assert (response.status_code, response.json()["status"]) == (200, "approved"), response.text


def status_of(api, proposal: dict) -> tuple[str, str | None]:
    current = api.get(f"/api/v1/proposals/{proposal['id']}", headers=ANA).json()
    return current["status"], current["error_code"]


@pytest.mark.xfail(strict=True, reason="a proposta de campo não guarda o site do Jira")
def test_the_field_proposal_keeps_the_jira_site_of_the_requester(api, atlassian, drain):
    connect(api, atlassian, "ana", READ_WRITE)

    _, proposal = waiting_proposal(api, drain)

    assert proposal["payload"]["cloud_id"] == atlassian.sites[0]["id"]


@pytest.mark.parametrize("approver", ["bia", "ana"])
def test_the_put_goes_out_with_the_token_of_whoever_approved(api, atlassian, drain, approver):
    connect(api, atlassian, "ana", READ_WRITE if approver == "ana" else ("read:jira-work",))
    if approver == "bia":
        connect(api, atlassian, "bia", READ_WRITE)
    run_id, proposal = waiting_proposal(api, drain)
    before_approval = len(atlassian.jira.requests)

    approve(api, proposal, approver)
    drain()

    assert status_of(api, proposal) == ("applied", None)
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "succeeded"
    [put] = atlassian.jira.puts()
    scheme, _, token = put.headers["Authorization"].partition(" ")
    assert (scheme, atlassian.owner[token]) == ("Bearer", approver)
    assert (put.url.path, put.url.params["notifyUsers"]) == (
        f"/ex/jira/{atlassian.sites[0]['id']}{PSR_431}",
        "true",
    )
    value = proposal["payload"]["value"]
    assert json.loads(put.content) == {"fields": {"description": text_to_adf(value)}}
    assert atlassian.jira.issues["PSR-431"]["fields"]["description"] == text_to_adf(value)
    proposing = atlassian.jira.requests[:before_approval]
    writing = atlassian.jira.requests[before_approval:]
    assert {atlassian.bearer_owner(r) for r in proposing} == {"ana"}
    assert {atlassian.bearer_owner(r) for r in writing if "/issue/" in r.url.path} == {approver}
    assert any(r.url.path.endswith("/editmeta") for r in writing), "o editmeta de quem aprovou"


def test_a_worker_killed_after_the_put_reconciles_and_never_puts_twice(
    api, atlassian, drain, settings, monkeypatch
):
    connect(api, atlassian, "ana", ("read:jira-work",))
    connect(api, atlassian, "bia", READ_WRITE)
    run_id, proposal = waiting_proposal(api, drain)
    approve(api, proposal, "bia")
    put = JiraFieldWriter.write

    def put_then_die(self, *args):
        put(self, *args)
        raise WorkerKilled

    monkeypatch.setattr(JiraFieldWriter, "write", put_then_die)
    with pytest.raises(WorkerKilled):
        drain()
    monkeypatch.setattr(JiraFieldWriter, "write", put)

    assert len(atlassian.jira.puts()) == 1
    assert status_of(api, proposal) == ("writing", None)
    with open_worker(settings, CONFIG, {}, atlassian_transport=atlassian.transport) as survivor:

        def done() -> bool:
            survivor.run_once()
            return api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "succeeded"

        wait_for(done, 30, "o worker sobrevivente reconciliar a escrita")

    assert status_of(api, proposal) == ("applied", None)
    [only] = atlassian.jira.puts()
    assert atlassian.bearer_owner(only) == "bia"


def test_a_put_whose_answer_never_arrives_is_reread_and_applied_once(api, atlassian, drain):
    connect(api, atlassian, "ana", ("read:jira-work",))
    connect(api, atlassian, "bia", READ_WRITE)
    _, proposal = waiting_proposal(api, drain)
    atlassian.jira.timeout_after_put = True

    approve(api, proposal, "bia")
    drain()

    assert status_of(api, proposal) == ("applied", None)
    assert len(atlassian.jira.puts()) == 1


@pytest.mark.parametrize(
    ("status", "code"),
    [(400, "jira_rejected"), (403, "jira_forbidden"), (503, "jira_error")],
)
def test_a_put_refused_by_jira_fails_the_proposal_with_a_stable_code(
    api, atlassian, drain, status, code
):
    connect(api, atlassian, "ana", ("read:jira-work",))
    connect(api, atlassian, "bia", READ_WRITE)
    _, proposal = waiting_proposal(api, drain)
    atlassian.jira.status["PUT /issue/PSR-431"] = status

    approve(api, proposal, "bia")
    drain()

    assert status_of(api, proposal) == ("failed", code)
    assert len(atlassian.jira.puts()) == 1
