from pathlib import Path

import pytest
from builders import snapshot

from plataforma.config import ConfigError, load_platform_config
from plataforma.evaluation.ports import SnapshotIssueSource, SnapshotOverlay
from plataforma.jira.access import ApiTokenAccess, JiraError
from plataforma.jira.fields import JiraField
from plataforma.proposals.writers import JiraFieldWriter, SnapshotFieldWriter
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


@pytest.mark.parametrize("call", ["field", "read", "kind", "write"])
def test_the_jira_writer_is_a_stub_until_3b(call):
    writer = JiraFieldWriter(ApiTokenAccess("https://x.atlassian.net", "a@b", "t"))
    args = {
        "field": (SNAP, "description"),
        "read": ("PSR-431", "description"),
        "kind": ("PSR-431", "description"),
        "write": ("PSR-431", "description", "x"),
    }[call]

    with pytest.raises(JiraError, match="fase 3B"):
        getattr(writer, call)(*args)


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
