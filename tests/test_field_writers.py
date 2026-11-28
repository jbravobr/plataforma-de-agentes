import json
from pathlib import Path

import httpx
import pytest
from atlassian import ISSUE, TEXTAREA, FakeJiraApi, api_token_transport
from builders import snapshot

from plataforma.config import ConfigError, load_platform_config
from plataforma.evaluation.ports import SnapshotIssueSource, SnapshotOverlay
from plataforma.jira.access import ApiTokenAccess, JiraError
from plataforma.jira.adf import jira_value_to_text, text_to_adf
from plataforma.jira.fields import JiraField, load_fields_config
from plataforma.proposals.ports import WriteForbiddenError, WriteRejectedError
from plataforma.proposals.rules import same_text
from plataforma.proposals.writers import JiraFieldWriter, SnapshotFieldWriter, field_kind
from plataforma.settings import load_settings

ROOT = Path(__file__).resolve().parents[1]
SNAP = snapshot("PSR-431", description="Migrar o banco.", acceptance_criteria=None)


@pytest.fixture
def overlay(tmp_path):
    return SnapshotOverlay(tmp_path / "jira-local")


@pytest.fixture
def writer(overlay):
    return SnapshotFieldWriter(SnapshotIssueSource([SNAP], overlay), overlay)


def test_a_written_field_is_read_back_over_the_snapshot(writer, overlay, tmp_path):
    writer.write("PSR-431", "description", "Migrar o banco porque sai de suporte.")

    source = SnapshotIssueSource([SNAP], overlay)
    assert source.load("PSR-431").fields == {
        "description": "Migrar o banco porque sai de suporte.",
        "acceptance_criteria": None,
    }
    assert writer.read("PSR-431", "description") == "Migrar o banco porque sai de suporte."
    assert SnapshotIssueSource([SNAP]).load("PSR-431") == SNAP
    assert [path.name for path in (tmp_path / "jira-local").iterdir()] == ["PSR-431.yaml"]


def test_writing_two_fields_keeps_both(writer, overlay):
    writer.write("PSR-431", "description", "um")
    writer.write("PSR-431", "acceptance_criteria", "- dois\n- três")

    assert overlay.fields("PSR-431") == {
        "description": "um",
        "acceptance_criteria": "- dois\n- três",
    }


def test_the_jira_field_is_the_logical_one_and_only_mapped_fields_exist(writer):
    assert writer.field(SNAP, "description") == JiraField(id="description", name="description")
    assert writer.field(SNAP, "summary") is None
    assert writer.kind("PSR-431", "acceptance_criteria") == "plain_text"
    assert writer.kind("PSR-431", "summary") is None
    assert writer.read("PSR-431", "acceptance_criteria") is None


def test_an_overlay_edited_by_hand_into_garbage_is_a_config_error(overlay, tmp_path):
    (tmp_path / "jira-local").mkdir()
    (tmp_path / "jira-local" / "PSR-431.yaml").write_text("- só uma lista\n", "utf-8")

    with pytest.raises(ConfigError, match="overlay inválido"):
        overlay.fields("PSR-431")


# -- Jira de verdade, por HTTP ---------------------------------------------------


@pytest.fixture
def jira():
    return FakeJiraApi()


@pytest.fixture
def jira_writer(jira):
    access = ApiTokenAccess("https://org.atlassian.net", "a@b", "t", api_token_transport(jira))
    return JiraFieldWriter(
        access, load_fields_config(ROOT / "tests" / "fixtures" / "jira_fields.toml")
    )


def test_the_logical_field_resolves_through_the_mapping_and_the_catalog(jira_writer, jira):
    story = snapshot("PSR-431", "PSR", "Story")
    epic = snapshot("PSR-431", "PSR", "Epic")
    other = snapshot("OPS-1", "OPS", "Story")

    assert jira_writer.field(story, "description") == JiraField(
        id="description", name="Description"
    )
    assert jira_writer.field(epic, "acceptance_criteria") == JiraField(
        id="customfield_10042", name="Critérios de aceite"
    )
    assert jira_writer.field(other, "acceptance_criteria") is None
    assert [r.url.path for r in jira.requests] == ["/rest/api/3/field"], "catálogo lido uma vez"


def test_read_returns_the_raw_value_as_jira_sends_it(jira_writer, jira):
    assert jira_writer.read("PSR-431", "description") == ISSUE["fields"]["description"]
    assert jira_writer.read("PSR-431", "summary") == "Migrar banco"
    assert jira_writer.read("PSR-431", "customfield_10042") is None
    assert jira.requests[0].url.params["fields"] == "description"


@pytest.mark.parametrize(
    ("schema", "kind"),
    [
        ({"type": "string", "system": "description"}, "rich_text"),
        ({"type": "string", "system": "environment"}, "rich_text"),
        ({"type": "string", "custom": TEXTAREA}, "rich_text"),
        ({"type": "string", "system": "summary"}, "plain_text"),
        ({"type": "string", "custom": "x.customfieldtypes:textfield"}, "plain_text"),
        ({"type": "array", "items": "string", "system": "labels"}, "unsupported"),
        ({"type": "option", "custom": "x.customfieldtypes:select"}, "unsupported"),
    ],
)
def test_field_kind_follows_the_editmeta_schema(schema, kind):
    assert field_kind({"schema": schema, "operations": ["set"]}) == kind
    assert field_kind(None) is None


def test_kind_asks_the_editmeta_of_whoever_holds_the_access(jira_writer, jira):
    del jira.editmeta["summary"]

    assert jira_writer.kind("PSR-431", "description") == "rich_text"
    assert jira_writer.kind("PSR-431", "customfield_10042") == "rich_text"
    assert jira_writer.kind("PSR-431", "summary") is None
    assert {r.url.path for r in jira.requests} == {"/rest/api/3/issue/PSR-431/editmeta"}


def test_a_rich_field_is_put_as_adf_and_notifies_watchers(jira_writer, jira):
    text = "Migrar o banco.\n\nMotivo:\n- o Oracle 12 sai de suporte"

    jira_writer.write("PSR-431", "description", text)

    [put] = jira.puts()
    assert (put.url.path, put.url.params["notifyUsers"]) == ("/rest/api/3/issue/PSR-431", "true")
    assert json.loads(put.content) == {"fields": {"description": text_to_adf(text)}}
    assert same_text(jira_value_to_text(jira_writer.read("PSR-431", "description")), text)


def test_a_short_text_field_is_put_as_a_string(jira_writer, jira):
    jira_writer.write("PSR-431", "summary", "Migrar o banco Oracle")

    [put] = jira.puts()
    assert json.loads(put.content) == {"fields": {"summary": "Migrar o banco Oracle"}}
    assert jira_writer.read("PSR-431", "summary") == "Migrar o banco Oracle"


def test_a_field_missing_from_the_editmeta_is_forbidden_without_a_put(jira_writer, jira):
    del jira.editmeta["description"]

    with pytest.raises(WriteForbiddenError):
        jira_writer.write("PSR-431", "description", "x")

    assert jira.puts() == []


def test_a_field_of_another_type_is_rejected_without_a_put(jira_writer, jira):
    jira.editmeta["description"]["schema"] = {"type": "array", "items": "string"}

    with pytest.raises(WriteRejectedError):
        jira_writer.write("PSR-431", "description", "x")

    assert jira.puts() == []


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, WriteRejectedError),
        (403, WriteForbiddenError),
        (404, JiraError),
        (429, JiraError),
        (500, JiraError),
        (503, JiraError),
    ],
)
def test_put_status_maps_to_the_error_the_writing_step_expects(jira_writer, jira, status, error):
    jira.status["PUT /issue/PSR-431"] = status

    with pytest.raises(JiraError) as raised:
        jira_writer.write("PSR-431", "description", "x")

    assert type(raised.value) is error
    assert len(jira.puts()) == 1


def test_a_put_that_times_out_raises_for_the_writing_step_to_reread(jira_writer, jira):
    jira.timeout_after_put = True

    with pytest.raises(httpx.TimeoutException):
        jira_writer.write("PSR-431", "description", "Migrar o banco.")

    assert jira_writer.read("PSR-431", "description") == text_to_adf("Migrar o banco.")


def test_approval_ttl_is_24_hours_by_default_and_in_the_repo_config():
    config = load_platform_config(ROOT / "config" / "platform.toml")

    assert config.approvals.ttl_hours == 24
    assert config.models.proposal is None


def test_snapshot_write_dir_comes_from_the_environment():
    base = {
        "PLATAFORMA_ENV": "local",
        "PLATAFORMA_AUTH_MODE": "dev",
        "DATABASE_URL": "postgresql://u@h/d",
    }
    local = {**base, "JIRA_ACCESS": "snapshot"}

    assert load_settings(local).snapshot_write_dir == Path("var/jira-local")
    assert load_settings(
        {**local, "PLATAFORMA_SNAPSHOT_WRITE_DIR": "outro"}
    ).snapshot_write_dir == Path("outro")
