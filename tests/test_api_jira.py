from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from atlassian import CLOUD, OTHER_CLOUD, READ_ONLY, READ_WRITE, FakeAtlassian, site, state_of
from builders import as_user
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session
from workers import CONFIG, OAUTH, worker_settings

from plataforma.api.app import create_app
from plataforma.db import make_engine
from plataforma.jira.connection import JiraConnectionRow
from plataforma.jira.oauth import ConnectionKeys
from plataforma.runtime import clock

pytestmark = pytest.mark.postgres

KEYS = ConnectionKeys(SecretStr(OAUTH["secret_key"]))


@pytest.fixture
def atlassian():
    return FakeAtlassian()


def oauth_client(db_url, atlassian, **overrides) -> TestClient:
    settings = worker_settings(db_url, jira_access="oauth", **OAUTH, **overrides)
    app = create_app(settings, config=CONFIG, atlassian_transport=atlassian.transport)
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def oauth_api(db_url, atlassian):
    with oauth_client(db_url, atlassian) as client:
        yield client


@pytest.fixture
def rows(db_url):
    engine = make_engine(db_url)

    def read() -> list[JiraConnectionRow]:
        with Session(engine) as session:
            return list(session.scalars(select(JiraConnectionRow)))

    yield read
    engine.dispose()


def start(api, user="ana") -> str:
    response = api.get("/api/v1/jira/connect", headers=as_user(user))
    assert response.status_code == 200, response.text
    return state_of(response.json()["authorization_url"])


def atlassian_return(api, state: str, **params: str):
    """O navegador volta da Atlassian para o redirect_uri do app, sem token da API."""
    return api.get("/api/v1/jira/callback", params={"state": state, **params})


def callback(api, state: str, user: str = "ana", **body: str):
    """A página /jira/retorno manda code e state com o token de quem está logado."""
    return api.post("/api/v1/jira/callback", json={"state": state, **body}, headers=as_user(user))


def error_of(response) -> str:
    assert response.status_code in (403, 502), response.text
    return response.json()["code"]


def test_connect_gives_the_atlassian_url_with_a_signed_state(oauth_api):
    response = oauth_api.get("/api/v1/jira/connect", headers=as_user("ana"))

    url = urlsplit(response.json()["authorization_url"])
    query = parse_qs(url.query)
    assert url.netloc == "auth.atlassian.com"
    assert query["scope"] == ["read:jira-work write:jira-work offline_access"]
    assert KEYS.read_state(query["state"][0], clock()).subject == "ana"


def test_the_atlassian_return_only_hands_code_and_state_to_the_web(oauth_api, atlassian, rows):
    state = start(oauth_api)
    code = atlassian.authorize()

    response = atlassian_return(oauth_api, state, code=code)
    declined = atlassian_return(oauth_api, state, error="access_denied")

    assert response.status_code == 302
    location = urlsplit(response.headers["location"])
    assert location.path == "/jira/retorno"
    assert parse_qs(location.query) == {"code": [code], "state": [state]}
    assert parse_qs(urlsplit(declined.headers["location"]).query) == {
        "state": [state],
        "error": ["access_denied"],
    }
    assert rows() == []
    assert atlassian.issued == []
    assert callback(oauth_api, state, code=code).status_code == 200, "o state segue sem uso"


def test_callback_connects_the_person_who_started(oauth_api, atlassian, rows):
    response = callback(oauth_api, start(oauth_api), code=atlassian.authorize())

    assert response.status_code == 200
    assert response.json()["status"] == "connected"
    status = oauth_api.get("/api/v1/jira/connection", headers=as_user("ana")).json()
    assert (status["status"], status["cloud_id"], status["account_id"]) == (
        "connected",
        CLOUD,
        None,
    )
    [row] = rows()
    refresh = atlassian.issued[1]
    assert refresh not in row.refresh_token_cipher
    assert KEYS.decrypt(row.refresh_token_cipher).get_secret_value() == refresh


def test_callback_refuses_a_reused_state(oauth_api, atlassian, rows):
    state = start(oauth_api)
    first = callback(oauth_api, state, code=atlassian.authorize())

    again = callback(oauth_api, state, code=atlassian.authorize())

    assert first.status_code == 200
    assert (again.status_code, error_of(again)) == (403, "invalid_state")
    assert len(atlassian.issued) == 2, "o state reusado não chega à Atlassian"
    assert len(rows()) == 1


def test_callback_refuses_a_tampered_or_expired_state(oauth_api, atlassian, rows):
    valid = start(oauth_api)
    header, payload, signature = valid.split(".")
    expired = KEYS.sign_state("ana", clock() - timedelta(minutes=11))

    for state in (f"{header}.{payload}.{signature[::-1]}", "lixo", expired):
        assert error_of(callback(oauth_api, state, code=atlassian.authorize())) == "invalid_state"

    assert atlassian.issued == []
    assert rows() == []


def test_callback_refuses_the_state_of_another_person(oauth_api, atlassian, rows):
    """bia abre o link de conexão que ana gerou e consente na Atlassian com a conta dela."""
    state_of_ana = start(oauth_api, "ana")
    code_of_bia = atlassian.authorize()

    response = callback(oauth_api, state_of_ana, user="bia", code=code_of_bia)

    assert (response.status_code, response.json()["code"]) == (403, "invalid_state")
    assert rows() == []
    assert atlassian.issued == [], "o code de bia não foi trocado"
    assert callback(oauth_api, state_of_ana, code=atlassian.authorize()).status_code == 200


def test_callback_refuses_a_state_of_someone_who_never_logged_in(oauth_api, atlassian, rows):
    state = KEYS.sign_state("fantasma", clock())

    assert error_of(callback(oauth_api, state, code=atlassian.authorize())) == "invalid_state"
    assert rows() == []


def test_callback_when_the_person_declines_consent(oauth_api, atlassian, rows):
    response = callback(oauth_api, start(oauth_api), error="access_denied")

    assert error_of(response) == "access_denied"
    assert atlassian.issued == []
    assert rows() == []


def test_callback_with_a_code_the_atlassian_refuses(oauth_api, rows):
    assert error_of(callback(oauth_api, start(oauth_api), code="inventado")) == "jira_oauth_failed"
    assert rows() == []


def test_callback_refuses_a_cloud_outside_the_configured_one(db_url, rows):
    atlassian = FakeAtlassian(sites=[site(OTHER_CLOUD)])
    with oauth_client(db_url, atlassian, jira_cloud_id=CLOUD) as api:
        response = callback(api, start(api), code=atlassian.authorize())

    assert error_of(response) == "jira_site_not_allowed"
    assert rows() == []


def test_connection_status_and_disconnect(oauth_api, atlassian, rows):
    headers = as_user("ana")
    assert oauth_api.get("/api/v1/jira/connection", headers=headers).json() == {
        "status": "not_connected",
        "account_id": None,
        "cloud_id": None,
        "can_write": False,
        "updated_at": None,
    }
    callback(oauth_api, start(oauth_api), code=atlassian.authorize())

    deleted = oauth_api.delete("/api/v1/jira/connection", headers=headers)
    again = oauth_api.delete("/api/v1/jira/connection", headers=headers)

    assert (deleted.status_code, again.status_code) == (204, 204)
    assert rows() == []
    status = oauth_api.get("/api/v1/jira/connection", headers=headers).json()
    assert status["status"] == "not_connected"


@pytest.mark.parametrize(("scopes", "can_write"), [(READ_ONLY, False), (READ_WRITE, True)])
def test_can_write_follows_the_scopes_granted_on_the_site(db_url, scopes, can_write):
    atlassian = FakeAtlassian(scopes=scopes)
    with oauth_client(db_url, atlassian) as api:
        connected = callback(api, start(api), code=atlassian.authorize()).json()
        status = api.get("/api/v1/jira/connection", headers=as_user("ana")).json()

    assert (connected["status"], connected["can_write"]) == ("connected", can_write)
    assert (status["status"], status["can_write"]) == ("connected", can_write)


def test_each_person_sees_only_their_own_connection(oauth_api, atlassian):
    callback(oauth_api, start(oauth_api, "ana"), code=atlassian.authorize())

    bia = oauth_api.get("/api/v1/jira/connection", headers=as_user("bia")).json()

    assert bia["status"] == "not_connected"


def run_request(api, key="k1"):
    return api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-431"}, "idempotency_key": key},
        headers=as_user("ana"),
    )


def test_runs_need_a_usable_jira_connection_before_queueing(oauth_api, atlassian, db_url):
    without = run_request(oauth_api, "k1")
    callback(oauth_api, start(oauth_api), code=atlassian.authorize())
    connected = run_request(oauth_api, "k2")
    engine = make_engine(db_url)
    with Session(engine) as session, session.begin():
        session.scalar(select(JiraConnectionRow)).status = "needs_reconnect"
    engine.dispose()
    broken = run_request(oauth_api, "k3")

    assert (without.status_code, without.json()["code"]) == (409, "jira_not_connected")
    assert connected.status_code == 202
    assert (broken.status_code, broken.json()["code"]) == (409, "jira_reconnect_required")
    runs = oauth_api.get("/api/v1/runs", headers=as_user("ana")).json()["items"]
    assert [run["id"] for run in runs] == [connected.json()["run_id"]]


def test_a_repeated_run_request_returns_the_run_even_after_disconnecting(oauth_api, atlassian):
    callback(oauth_api, start(oauth_api), code=atlassian.authorize())
    first = run_request(oauth_api, "k1")
    oauth_api.delete("/api/v1/jira/connection", headers=as_user("ana"))

    repeated = run_request(oauth_api, "k1")
    other_issue = oauth_api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-501"}, "idempotency_key": "k1"},
        headers=as_user("ana"),
    )
    fresh = run_request(oauth_api, "k2")

    assert first.status_code == 202
    assert (repeated.status_code, repeated.json()["run_id"]) == (200, first.json()["run_id"])
    assert (other_issue.status_code, other_issue.json()["code"]) == (409, "idempotency_conflict")
    assert (fresh.status_code, fresh.json()["code"]) == (409, "jira_not_connected")


def test_runs_skip_the_jira_check_when_the_worker_reads_snapshots(api):
    assert run_request(api).status_code == 202


def test_connect_without_the_atlassian_app_is_unavailable(api):
    response = api.get("/api/v1/jira/connect", headers=as_user("ana"))

    assert (response.status_code, response.json()["code"]) == (503, "jira_oauth_not_configured")
    assert api.get("/api/v1/jira/connection", headers=as_user("ana")).status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/jira/connect"),
        ("GET", "/api/v1/jira/connection"),
        ("DELETE", "/api/v1/jira/connection"),
        ("POST", "/api/v1/jira/callback"),
    ],
)
def test_jira_routes_need_login_except_the_atlassian_return(oauth_api, method, path):
    assert oauth_api.request(method, path).status_code == 401
