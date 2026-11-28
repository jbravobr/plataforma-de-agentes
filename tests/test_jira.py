from datetime import UTC, datetime

import httpx
import pytest
from typer.testing import CliRunner

from plataforma.cli import app
from plataforma.config import ConfigError
from plataforma.evaluation.ports import IssueNotFoundError
from plataforma.jira.access import ApiTokenAccess, JiraClient, JiraError
from plataforma.jira.fields import JiraField, parse_fields_config, resolve_fields
from plataforma.jira.scan import draft_toml
from plataforma.jira.source import JiraIssueSource, snapshot_from_issue

NOW = datetime(2026, 11, 27, tzinfo=UTC)
FIELDS = [
    {"id": "summary", "name": "Summary"},
    {"id": "description", "name": "Description"},
    {"id": "customfield_10042", "name": "Critérios de aceite"},
]
ISSUE = {
    "key": "PSR-431",
    "fields": {
        "project": {"key": "PSR"},
        "issuetype": {"name": "Story"},
        "summary": "Migrar banco",
        "description": {
            "type": "doc",
            "version": 1,
            "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": "Precisamos migrar."}]}
            ],
        },
        "customfield_10042": None,
    },
}


def jira_api(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/rest/api/3/mypermissions":
        allowed = request.url.params["issueKey"] != "PSR-403"
        if request.url.params["issueKey"] == "PSR-404":
            return httpx.Response(404, json={"errorMessages": ["não existe"]})
        return httpx.Response(
            200, json={"permissions": {"BROWSE_PROJECTS": {"havePermission": allowed}}}
        )
    if path == "/rest/api/3/field":
        return httpx.Response(200, json=FIELDS)
    if path == "/rest/api/3/issue/PSR-431":
        return httpx.Response(200, json=ISSUE)
    if path == "/rest/api/3/issue/createmeta/PSR/issuetypes":
        return httpx.Response(200, json={"issueTypes": [{"id": "10001", "name": "Story"}]})
    if path == "/rest/api/3/issue/createmeta/PSR/issuetypes/10001":
        return httpx.Response(
            200,
            json={"fields": [{"fieldId": "customfield_10042", "name": "Critérios de aceite"}]},
        )
    return httpx.Response(500, text="rota inesperada")


def no_sleep(seconds: float) -> None:
    pytest.fail(f"a leitura esperou {seconds} s sem precisar")


def access(handler=jira_api, sleep=no_sleep) -> ApiTokenAccess:
    transport = httpx.MockTransport(handler)
    return ApiTokenAccess("https://jira.test/", "ana@x", "tok", transport=transport, sleep=sleep)


def throttled(retry_after: list[str | None]):
    """Um 429 por item de `retry_after` (o header; None, sem header), depois o Jira normal.
    Devolve o handler e a lista das requisições que chegaram."""
    pending = list(retry_after)
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        if not pending:
            return jira_api(request)
        value = pending.pop(0)
        headers = {} if value is None else {"Retry-After": value}
        return httpx.Response(429, headers=headers, text="rate limit")

    return handler, seen


LAYERS = resolve_fields(
    parse_fields_config(
        {
            "defaults": {"summary": "Summary", "description": "Description"},
            "projects": {"PSR": {"acceptance_criteria": "Critérios de aceite"}},
        }
    ),
    [JiraField(**field) for field in FIELDS],
)


def test_api_token_access_sends_basic_auth_and_checks_permission():
    seen = []

    def handler(request):
        seen.append(request.headers["authorization"])
        return jira_api(request)

    jira = access(handler)

    assert jira.can_read("PSR-431") is True
    assert jira.can_read("PSR-403") is False
    assert jira.can_read("PSR-404") is False
    assert seen[0].startswith("Basic ")


def test_from_env_lists_missing_variables():
    with pytest.raises(ConfigError, match="JIRA_EMAIL, JIRA_API_TOKEN"):
        ApiTokenAccess.from_env({"JIRA_BASE_URL": "https://x"})


def test_a_read_that_never_answers_becomes_jira_error():
    def handler(request):
        raise httpx.ReadTimeout("sem resposta", request=request)

    with pytest.raises(JiraError, match="ReadTimeout"):
        JiraClient(access(handler)).get_issue("PSR-431", ["summary"])


def test_client_error_status_becomes_jira_error():
    jira = JiraClient(access(lambda request: httpx.Response(401, text="unauthorized")))

    with pytest.raises(JiraError, match="401"):
        jira.list_fields()


def test_a_read_refused_with_429_waits_the_retry_after_and_reads_again():
    handler, seen = throttled(["7"])
    waits = []

    fields = JiraClient(access(handler, waits.append)).list_fields()

    assert [field.id for field in fields] == ["summary", "description", "customfield_10042"]
    assert waits == [7]
    assert len(seen) == 2


def test_each_wait_stops_at_30_seconds_and_the_third_429_is_a_jira_error():
    handler, seen = throttled(["120", "45", "1"])
    waits = []

    with pytest.raises(JiraError, match="429"):
        JiraClient(access(handler, waits.append)).get_issue("PSR-431", ["summary"])

    assert waits == [30, 30]
    assert len(seen) == 3


def test_the_permission_check_also_waits_out_a_429():
    handler, seen = throttled(["2"])
    waits = []

    assert access(handler, waits.append).can_read("PSR-431") is True
    assert waits == [2]
    assert len(seen) == 2


@pytest.mark.parametrize("retry_after", [None, "Wed, 21 Oct 2026 07:28:00 GMT", "-1", "1.5"])
def test_a_429_without_retry_after_in_seconds_is_not_repeated(retry_after):
    handler, seen = throttled([retry_after])

    with pytest.raises(JiraError, match="429"):
        JiraClient(access(handler)).list_fields()

    assert len(seen) == 1


def test_snapshot_from_issue_converts_adf_and_keeps_mapped_empty_field():
    snap = snapshot_from_issue(ISSUE, LAYERS, NOW)

    assert (snap.project, snap.issue_type) == ("PSR", "Story")
    assert snap.fields == {
        "summary": "Migrar banco",
        "description": "Precisamos migrar.",
        "acceptance_criteria": None,
    }


def test_snapshot_from_issue_omits_fields_unmapped_for_the_project():
    other = {**ISSUE, "fields": {**ISSUE["fields"], "project": {"key": "OPS"}}}

    assert "acceptance_criteria" not in snapshot_from_issue(other, LAYERS, NOW).fields


def test_jira_issue_source_requests_every_mapped_field():
    requested = []

    def handler(request):
        if request.url.path.endswith("/PSR-431"):
            requested.append(request.url.params["fields"])
        return jira_api(request)

    source = JiraIssueSource(JiraClient(access(handler)), LAYERS, clock=lambda: NOW)

    assert source.load("PSR-431").fetched_at == NOW
    assert requested == ["customfield_10042,description,issuetype,project,summary"]


def test_jira_issue_source_refuses_unreadable_issue():
    source = JiraIssueSource(JiraClient(access()), LAYERS, clock=lambda: NOW)

    with pytest.raises(IssueNotFoundError):
        source.load("PSR-403")


def test_draft_toml_maps_builtins_and_comments_custom_fields():
    catalog = [JiraField(**field) for field in FIELDS] + [
        JiraField(id="customfield_1", name="Equipe"),
        JiraField(id="customfield_2", name="Equipe"),
    ]
    by_type = {
        "Story": [JiraField(id="customfield_10042", name="Critérios de aceite")],
        "Bug": [
            JiraField(id="customfield_10042", name="Critérios de aceite"),
            JiraField(id="customfield_2", name="Equipe"),
        ],
    }

    draft = draft_toml("PSR", catalog, by_type)

    assert 'summary = "Summary"' in draft
    expected = '# criterios_de_aceite = "Critérios de aceite"  # customfield_10042; tipos: '
    assert expected + "Bug, Story" in draft
    assert '# equipe = { id = "customfield_2" }' in draft


@pytest.fixture
def mocked_jira(monkeypatch):
    monkeypatch.setattr("plataforma.cli.jira_fields.jira_client", lambda: JiraClient(access()))


def test_cli_scan_prints_draft(mocked_jira):
    result = CliRunner().invoke(app, ["jira-fields", "scan", "--project", "PSR"])

    assert result.exit_code == 0, result.output
    assert "[projects.PSR]" in result.output


def test_cli_check_reports_unresolved_names(mocked_jira, tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "platform.toml").write_text(
        '[models]\nevaluation = "a"\n[paths]\nmandates_dir = "m"\n'
        'jira_fields = "config/jira_fields.toml"\ndatabase = "d"\n',
        encoding="utf-8",
    )
    (tmp_path / "config" / "jira_fields.toml").write_text(
        '[defaults]\nsummary = "Summary"\nacceptance_criteria = "Criterios"\n', encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["jira-fields", "check"])

    assert result.exit_code == 2
    assert "defaults.acceptance_criteria" in result.output
