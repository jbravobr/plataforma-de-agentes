import logging
import threading
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from atlassian import (
    API_PREFIX,
    CLIENT,
    CLOUD,
    OTHER_CLOUD,
    READ_ONLY,
    READ_WRITE,
    REDIRECT_URI,
    FakeAtlassian,
    site,
    state_of,
)
from builders import user_id
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session
from workers import CONFIG, OAUTH, worker_settings

from plataforma.db import make_engine
from plataforma.jira.access import (
    JiraClient,
    JiraError,
    JiraNotConnectedError,
    JiraReconnectRequiredError,
)
from plataforma.jira.connection import JiraConnectionRow, JiraConnections
from plataforma.jira.oauth import (
    PAGE_SCOPES,
    PUBLISH_SCOPES,
    SCOPES,
    AtlassianOAuth,
    ConnectionKeys,
    GrantRejectedError,
    InvalidStateError,
    JiraSite,
    SiteNotAllowedError,
    choose_site,
)
from plataforma.logs import JsonFormatter
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput
from plataforma.runtime import OAuthGate, clock, jira_connections, open_worker
from plataforma.settings import AtlassianSettings

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
APP = AtlassianSettings(client_id=CLIENT[0], client_secret=CLIENT[1], redirect_uri=REDIRECT_URI)
KEYS = ConnectionKeys(SecretStr(OAUTH["secret_key"]))


# -- protocolo, sem banco ----------------------------------------------------


APP_SCOPES = {
    "read:jira-work",
    "write:jira-work",
    "offline_access",
    "write:confluence-content",
    "read:confluence-space.summary",
    "write:confluence-file",
    "read:confluence-props",
    "write:confluence-props",
    "read:confluence-content.all",
    "read:confluence-content.summary",
    "search:confluence",
    "read:confluence-content.permission",
    "read:confluence-user",
    "read:confluence-groups",
    "readonly:content.attachment:confluence",
    "read:page:confluence",
    "write:page:confluence",
}
"""Os escopos que o app OAuth real tem marcados (Jira e os clássicos do Confluence, informados
pelo usuário em 2026-11-27, e os dois granulares de página, marcados para a G3). Pedir um que
não está aqui faz a Atlassian recusar o consentimento."""
ASKED = (
    "read:jira-work write:jira-work read:confluence-content.all read:confluence-props "
    "search:confluence write:confluence-file read:page:confluence write:page:confluence "
    "offline_access"
)


def test_the_app_asks_only_for_scopes_the_real_oauth_app_has():
    assert set(SCOPES.split()) <= APP_SCOPES
    assert set(PAGE_SCOPES) <= set(SCOPES.split())
    assert set(SCOPES.split()) >= PUBLISH_SCOPES


def test_authorization_url_asks_for_read_write_and_offline_access_with_consent():
    url = AtlassianOAuth(APP, cloud_id=None).authorization_url("o-state")

    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "auth.atlassian.com", "/authorize")
    assert parse_qs(parts.query) == {
        "audience": ["api.atlassian.com"],
        "client_id": ["app-id"],
        "scope": [ASKED],
        "redirect_uri": [REDIRECT_URI],
        "state": ["o-state"],
        "response_type": ["code"],
        "prompt": ["consent"],
    }
    assert "app-secret" not in url


def test_state_carries_the_subject_and_expires():
    state = KEYS.read_state(KEYS.sign_state("ana", NOW), NOW + timedelta(minutes=9))

    assert state.subject == "ana"
    assert len(state.nonce) >= 16
    assert state.expires_at == NOW + timedelta(minutes=10)
    with pytest.raises(InvalidStateError, match="vencido"):
        KEYS.read_state(KEYS.sign_state("ana", NOW), NOW + timedelta(minutes=10))


def test_state_signed_with_another_key_or_tampered_is_refused():
    other = ConnectionKeys(SecretStr(Fernet.generate_key().decode()))
    token = KEYS.sign_state("ana", NOW)
    header, payload, signature = token.split(".")

    for forged in (other.sign_state("ana", NOW), f"{header}.{payload}.{signature[::-1]}", "x"):
        with pytest.raises(InvalidStateError, match="assinatura"):
            KEYS.read_state(forged, NOW)


def test_refresh_token_cipher_hides_the_token_and_needs_the_same_key():
    cipher = KEYS.encrypt(SecretStr("refresh-segredo"))

    assert "refresh-segredo" not in cipher
    assert KEYS.decrypt(cipher).get_secret_value() == "refresh-segredo"
    with pytest.raises(GrantRejectedError, match="PLATAFORMA_SECRET_KEY não decifra"):
        ConnectionKeys(SecretStr(Fernet.generate_key().decode())).decrypt(cipher)


@pytest.mark.parametrize(
    ("sites", "configured", "chosen"),
    [
        ([CLOUD, OTHER_CLOUD], CLOUD, CLOUD),
        ([CLOUD], None, CLOUD),
        ([OTHER_CLOUD], CLOUD, None),
        ([], None, None),
        ([CLOUD, OTHER_CLOUD], None, None),
    ],
)
def test_site_is_the_configured_cloud_or_the_only_one(sites, configured, chosen):
    if chosen is None:
        with pytest.raises(SiteNotAllowedError):
            choose_site(sites, configured)
    else:
        assert choose_site(sites, configured) == chosen


def test_only_sites_with_jira_read_scope_count():
    atlassian = FakeAtlassian(sites=[site(OTHER_CLOUD, ("read:confluence-content.all",))])
    oauth = AtlassianOAuth(APP, cloud_id=None, transport=atlassian.transport)
    grant = oauth.exchange(atlassian.authorize(), NOW)

    with pytest.raises(SiteNotAllowedError, match="vieram 0"):
        oauth.jira_site(grant.access_token)


@pytest.mark.parametrize("scopes", [READ_ONLY, READ_WRITE])
def test_the_site_comes_with_the_scopes_granted_on_it(scopes):
    atlassian = FakeAtlassian(sites=[site(CLOUD, scopes), site(OTHER_CLOUD, READ_WRITE)])
    oauth = AtlassianOAuth(APP, cloud_id=CLOUD, transport=atlassian.transport)
    grant = oauth.exchange(atlassian.authorize(), NOW)

    assert oauth.jira_site(grant.access_token) == JiraSite(cloud_id=CLOUD, scopes=list(scopes))
    assert grant.scopes == ["read:jira-work", "offline_access"]


def test_scopes_of_every_entry_of_the_same_site_add_up():
    """accessible-resources pode trazer o mesmo cloudid uma vez por produto."""
    confluence = ("read:confluence-content.all", "write:confluence-file")
    atlassian = FakeAtlassian(sites=[site(CLOUD, READ_WRITE), site(CLOUD, confluence)])
    oauth = AtlassianOAuth(APP, cloud_id=None, transport=atlassian.transport)
    grant = oauth.exchange(atlassian.authorize(), NOW)

    assert oauth.jira_site(grant.access_token) == JiraSite(
        cloud_id=CLOUD, scopes=sorted((*READ_WRITE, *confluence))
    )


def test_exchange_turns_a_bad_code_into_a_jira_error():
    oauth = AtlassianOAuth(APP, cloud_id=None, transport=FakeAtlassian().transport)

    with pytest.raises(JiraError, match="recusou a concessão"):
        oauth.exchange("code-inventado", NOW)


# -- conexões no Postgres ------------------------------------------------------

postgres = pytest.mark.postgres


@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def atlassian():
    return FakeAtlassian()


@pytest.fixture
def settings(db_url):
    return worker_settings(db_url, jira_access="oauth", **OAUTH)


@pytest.fixture
def connections(settings, engine, atlassian):
    return jira_connections(settings, engine, atlassian.transport)


@pytest.fixture
def ana(engine):
    return user_id(engine, "ana")


def connect(connections: JiraConnections, atlassian: FakeAtlassian, subject: str = "ana"):
    state = state_of(connections.start(subject))
    return connections.complete(subject, state, atlassian.authorize(subject), None)


def stored_refresh_token(engine, ana) -> str:
    with Session(engine) as session:
        cipher = session.get(JiraConnectionRow, ana).refresh_token_cipher
    return KEYS.decrypt(cipher).get_secret_value()


@postgres
def test_callback_stores_the_connection_with_the_refresh_token_encrypted(
    engine, connections, atlassian, ana
):
    connection = connect(connections, atlassian)

    assert (connection.user_id, connection.cloud_id, connection.status) == (ana, CLOUD, "connected")
    assert connection.account_id is None
    [access, refresh] = atlassian.issued
    assert stored_refresh_token(engine, ana) == refresh
    with Session(engine) as session:
        row = session.get(JiraConnectionRow, ana)
        assert refresh not in row.refresh_token_cipher
        assert row.access_token_expires_at > clock()


@postgres
def test_a_state_is_good_for_one_callback_only(connections, atlassian, ana):
    state = state_of(connections.start("ana"))
    connections.complete("ana", state, atlassian.authorize(), None)

    with pytest.raises(InvalidStateError, match="já usado"):
        connections.complete("ana", state, atlassian.authorize(), None)


@postgres
def test_refresh_rotates_the_refresh_token_each_time(engine, connections, atlassian, ana):
    connect(connections, atlassian)
    first_refresh = atlassian.issued[1]

    token = connections.access_token(ana)
    again = connections.access_token(ana)

    assert atlassian.refreshes == [first_refresh, atlassian.issued[3]]
    assert token.value.get_secret_value() in atlassian.live_access
    assert (token.cloud_id, again.cloud_id) == (CLOUD, CLOUD)
    assert stored_refresh_token(engine, ana) == atlassian.issued[-1]
    assert connections.get(ana).status == "connected"


@postgres
@pytest.mark.parametrize(("scopes", "can_write"), [(READ_ONLY, False), (READ_WRITE, True)])
def test_connecting_needs_only_read_and_stores_the_site_scopes(
    settings, engine, ana, scopes, can_write
):
    atlassian = FakeAtlassian(scopes=scopes)
    connections = jira_connections(settings, engine, atlassian.transport)

    connection = connect(connections, atlassian)

    assert connection.scopes == list(scopes)
    assert connections.get(ana).scopes == list(scopes)
    assert (connection.can_write, connections.get(ana).can_write) == (can_write, can_write)


@postgres
def test_refresh_replaces_the_scopes_only_when_the_response_has_them(settings, engine, ana):
    atlassian = FakeAtlassian(scopes=READ_WRITE)
    connections = jira_connections(settings, engine, atlassian.transport)
    connect(connections, atlassian)

    atlassian.token_scope = None
    connections.access_token(ana)
    assert connections.get(ana).scopes == list(READ_WRITE)

    atlassian.token_scope = "read:jira-work offline_access"
    connections.access_token(ana)
    assert connections.get(ana).scopes == ["read:jira-work", "offline_access"]
    assert connections.get(ana).can_write is False


@postgres
def test_invalid_grant_marks_the_connection_for_reconnection(connections, atlassian, ana):
    connect(connections, atlassian)
    atlassian.revoke_refresh_tokens()

    with pytest.raises(JiraReconnectRequiredError):
        connections.access_token(ana)

    assert connections.get(ana).status == "needs_reconnect"
    with pytest.raises(JiraReconnectRequiredError):
        connections.require_usable(ana)
    calls = len(atlassian.refreshes)
    with pytest.raises(JiraReconnectRequiredError):
        connections.access_token(ana)
    assert len(atlassian.refreshes) == calls, "conexão para reconectar não tenta refresh"


@postgres
def test_no_connection_means_not_connected(connections, ana):
    with pytest.raises(JiraNotConnectedError):
        connections.require_usable(ana)
    with pytest.raises(JiraNotConnectedError):
        connections.access_token(ana)


@postgres
def test_concurrent_refreshes_take_turns_on_the_row_lock(settings, engine, ana):
    """Sem o lock, os dois workers leriam o mesmo refresh token; o segundo levaria
    invalid_grant e a conexão viraria needs_reconnect sem motivo."""
    atlassian = FakeAtlassian()
    connections = jira_connections(settings, engine, atlassian.transport)
    connect(connections, atlassian)
    atlassian.token_delay = 0.3
    start = threading.Barrier(2)
    results: list[object] = []

    def worker() -> None:
        start.wait()
        try:
            results.append(connections.access_token(ana))
        except Exception as exc:
            results.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert [type(result).__name__ for result in results] == ["AccessToken", "AccessToken"]
    first, second = atlassian.issued[1], atlassian.issued[3]
    assert atlassian.refreshes == [first, second]
    assert stored_refresh_token(engine, ana) == atlassian.issued[-1]
    assert connections.get(ana).status == "connected"


@postgres
@pytest.mark.parametrize(
    ("cloud", "sites"),
    [(CLOUD, [site(OTHER_CLOUD)]), (None, [site(CLOUD), site(OTHER_CLOUD)])],
)
def test_callback_refuses_a_site_outside_the_allowed_ones(db_url, engine, ana, cloud, sites):
    atlassian = FakeAtlassian(sites=sites)
    settings = worker_settings(db_url, jira_access="oauth", jira_cloud_id=cloud, **OAUTH)
    connections = jira_connections(settings, engine, atlassian.transport)

    with pytest.raises(SiteNotAllowedError):
        connect(connections, atlassian)

    assert connections.get(ana) is None


@postgres
def test_jira_calls_go_to_the_cloud_api_with_the_user_token(connections, atlassian, ana):
    connect(connections, atlassian)
    access = connections.access_for(ana)

    with access.client() as http:
        url = http.build_request("GET", "/rest/api/3/field").url
    fields = JiraClient(access).list_fields()

    assert str(url) == f"https://api.atlassian.com/ex/jira/{CLOUD}/rest/api/3/field"
    assert [field.id for field in fields] == ["summary", "description", "customfield_10042"]
    assert len(atlassian.refreshes) == 1, "o access token fica em memória durante o run"


@postgres
@pytest.mark.parametrize(("status", "readable"), [(403, False), (404, False)])
def test_can_read_respects_jira_403_and_404(connections, atlassian, ana, status, readable):
    connect(connections, atlassian)
    access = connections.access_for(ana)

    assert access.can_read("PSR-431") is True
    assert access.can_read("PSR-1") is False
    atlassian.api_status["/mypermissions"] = status
    assert access.can_read("PSR-431") is readable
    assert connections.get(ana).status == "connected"


@postgres
def test_the_gate_asks_jira_once_per_person_and_issue_every_60_seconds(engine, atlassian, ana):
    now = [NOW]
    oauth = AtlassianOAuth(APP, cloud_id=None, transport=atlassian.transport)
    connections = JiraConnections(engine, lambda: now[0], oauth, KEYS)
    bia = user_id(engine, "bia")
    connect(connections, atlassian)
    connect(connections, atlassian, "bia")
    gate = OAuthGate(connections)

    def asked() -> list[tuple[str, str]]:
        return [
            (atlassian.bearer_owner(r), r.url.params["issueKey"])
            for r in atlassian.jira.requests
            if r.url.path.endswith("/mypermissions")
        ]

    assert gate.can_read(ana, "PSR-431") is True
    now[0] += timedelta(seconds=59)
    assert gate.can_read(ana, "PSR-431") is True
    assert gate.can_read(ana, "PSR-1") is False
    assert gate.can_read(ana, "PSR-1") is False
    assert gate.can_read(bia, "PSR-431") is True
    assert asked() == [
        ("ana", "PSR-431"),
        ("ana", "PSR-1"),
        ("ana", "PSR-1"),
        ("bia", "PSR-431"),
    ], "só o sim fica guardado"

    now[0] += timedelta(seconds=1)
    assert gate.can_read(ana, "PSR-431") is True
    assert asked()[4:] == [("ana", "PSR-431")], "60 s depois da primeira, pergunta de novo"


@postgres
def test_the_gate_reads_each_page_with_the_person_token_and_keeps_only_the_yes(
    engine, atlassian, ana
):
    now = [NOW]
    oauth = AtlassianOAuth(APP, cloud_id=None, transport=atlassian.transport)
    connections = JiraConnections(engine, lambda: now[0], oauth, KEYS)
    bia = user_id(engine, "bia")
    connect(connections, atlassian)
    connect(connections, atlassian, "bia")
    atlassian.confluence.add_page("1001", "Visão de pedidos", "<p>Pedidos.</p>")
    atlassian.confluence.hidden["1001"] = {"bia"}
    gate = OAuthGate(connections)

    def asked() -> list[str]:
        return [atlassian.bearer_owner(r) for r in atlassian.confluence.requests]

    assert gate.can_read_page(ana, "1001") is True
    assert gate.can_read_page(bia, "1001") is False
    now[0] += timedelta(seconds=59)
    assert gate.can_read_page(ana, "1001") is True
    assert gate.can_read_page(bia, "1001") is False
    assert asked() == ["ana", "bia", "bia"], "só o sim fica guardado, por pessoa"


@postgres
@pytest.mark.parametrize(
    ("cut_off", "refused"),
    [
        (JiraConnections.delete, JiraNotConnectedError),
        (JiraConnections.mark_needs_reconnect, JiraReconnectRequiredError),
    ],
    ids=["desconectada", "needs_reconnect"],
)
def test_a_cached_yes_stops_counting_when_the_connection_stops_being_connected(
    connections, atlassian, ana, cut_off, refused
):
    connect(connections, atlassian)
    gate = OAuthGate(connections)
    assert gate.can_read(ana, "PSR-431") is True

    cut_off(connections, ana)

    with pytest.raises(refused):
        gate.can_read(ana, "PSR-431")


@postgres
def test_jira_401_marks_the_connection_for_reconnection(connections, atlassian, ana):
    connect(connections, atlassian)
    atlassian.api_status["/field"] = 401

    with pytest.raises(JiraReconnectRequiredError):
        JiraClient(connections.access_for(ana)).list_fields()

    assert connections.get(ana).status == "needs_reconnect"


@postgres
def test_jira_429_is_read_three_times_then_a_jira_error_that_keeps_the_connection(
    engine, atlassian, ana
):
    waits = []
    oauth = AtlassianOAuth(APP, cloud_id=None, transport=atlassian.transport)
    connections = JiraConnections(engine, clock, oauth, KEYS, sleep=waits.append)
    connect(connections, atlassian)
    atlassian.api_status["/field"] = 429

    with pytest.raises(JiraError, match="429") as raised:
        JiraClient(connections.access_for(ana)).list_fields()

    assert not isinstance(raised.value, JiraReconnectRequiredError)
    assert connections.get(ana).status == "connected"
    assert [r.url.path for r in atlassian.jira.requests] == [f"{API_PREFIX}/field"] * 3
    assert waits == [5, 5], "o Retry-After do Jira, nas duas esperas entre as três leituras"


# -- worker --------------------------------------------------------------------


def enqueue(engine, owner, issue_key="PSR-431"):
    queue = RunQueue(engine, clock=clock, lease=timedelta(seconds=5), max_attempts=1)
    job = AgentRunInput(agent_id="solution_architect", issue_key=issue_key)
    run, _ = queue.enqueue(owner, job, issue_key)
    return queue, run


def drain(settings, atlassian):
    with open_worker(settings, CONFIG, {}, atlassian_transport=atlassian.transport) as worker:
        while worker.run_once():
            pass


@postgres
def test_worker_reads_the_issue_with_the_requester_token(
    settings, engine, connections, atlassian, ana
):
    connect(connections, atlassian)
    queue, run = enqueue(engine, ana)

    drain(settings, atlassian)

    done = queue.get(run.id)
    assert (done.status, done.error_code) == ("succeeded", None)
    assert done.snapshot.fields["summary"] == "Migrar banco"
    assert done.snapshot.fields["description"] == "Precisamos migrar."


@postgres
@pytest.mark.parametrize(
    ("issue_key", "break_it", "code"),
    [
        ("PSR-431", lambda atlassian: atlassian.revoke_refresh_tokens(), "jira_reconnect_required"),
        ("PSR-77", lambda atlassian: None, "issue_not_found"),
        ("PSR-431", lambda atlassian: atlassian.jira.throttle("/field"), "jira_error"),
        ("PSR-431", lambda atlassian: atlassian.jira.timeouts.add("/mypermissions"), "jira_error"),
        ("PSR-431", lambda atlassian: atlassian.jira.timeouts.add("/field"), "jira_error"),
        ("PSR-431", lambda atlassian: atlassian.jira.timeouts.add("/issue/PSR-431"), "jira_error"),
    ],
)
def test_worker_failures_from_oauth_have_stable_codes(
    settings, engine, connections, atlassian, ana, issue_key, break_it, code
):
    connect(connections, atlassian)
    break_it(atlassian)
    queue, run = enqueue(engine, ana, issue_key)

    drain(settings, atlassian)

    failed = queue.get(run.id)
    assert (failed.status, failed.error_code) == ("failed", code)


@postgres
def test_a_new_secret_key_asks_the_person_to_reconnect(db_url, engine, connections, atlassian, ana):
    connect(connections, atlassian)
    queue, run = enqueue(engine, ana)
    rotated = {**OAUTH, "secret_key": Fernet.generate_key().decode()}

    drain(worker_settings(db_url, jira_access="oauth", **rotated), atlassian)

    failed = queue.get(run.id)
    assert (failed.status, failed.error_code) == ("failed", "jira_reconnect_required")
    assert connections.get(ana).status == "needs_reconnect"
    assert atlassian.refreshes == [], "sem decifrar o refresh token, nada vai à Atlassian"


# -- segredos ------------------------------------------------------------------


def database_dump(engine) -> str:
    with engine.connect() as connection:
        tables = inspect(connection).get_table_names()
        rows = [
            value
            for table in tables
            for value in connection.execute(text(f'SELECT t::text FROM "{table}" t')).scalars()
        ]
    return "\n".join(rows)


@postgres
def test_tokens_never_reach_the_database_or_the_logs_in_clear(
    settings, engine, connections, atlassian, ana, caplog
):
    caplog.set_level(logging.DEBUG)
    connect(connections, atlassian)
    queue, run = enqueue(engine, ana)
    drain(settings, atlassian)
    atlassian.revoke_refresh_tokens()
    queue, failed = enqueue(engine, ana, "PSR-432")
    drain(settings, atlassian)

    assert queue.get(failed.id).error_code == "jira_reconnect_required"
    dump = database_dump(engine)
    formatter = JsonFormatter()
    logs = "\n".join(formatter.format(r) + repr(r.__dict__) for r in caplog.records)
    assert len(atlassian.issued) == 4
    for token in atlassian.issued:
        for encoded in (token, token.encode().hex()):
            assert encoded not in dump
            assert encoded not in logs
    with Session(engine) as session:
        assert session.scalar(select(JiraConnectionRow.refresh_token_cipher))
