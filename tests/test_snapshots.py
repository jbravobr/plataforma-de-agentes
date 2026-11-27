from pathlib import Path

import pytest

from plataforma.config import ConfigError
from plataforma.jira.snapshots import load_snapshot_dir

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = """\
issue_key: ABC-7
project: ABC
issue_type: Story
fields:
  description: {description}
fetched_at: 2026-11-27T12:00:00Z
"""


def test_seed_directory_yields_the_snapshot_of_every_seed_case():
    snapshots = {snapshot.issue_key: snapshot for snapshot in load_snapshot_dir(ROOT / "eval/seed")}

    assert len(snapshots) == 48
    assert snapshots["PSR-724"].fields["description"] is None
    assert snapshots["PSR-431"].fields["description"] == "Precisamos migrar o banco."
    assert snapshots["PSR-607"].issue_type == "Epic"


def test_plain_snapshot_files_are_read_too(tmp_path):
    (tmp_path / "abc.yaml").write_text(SNAPSHOT.format(description="porque sim"), "utf-8")
    (tmp_path / "notes.txt").write_text("ignorado", "utf-8")

    [snapshot] = load_snapshot_dir(tmp_path)

    assert snapshot.issue_key == "ABC-7"


def test_same_key_with_different_content_is_refused(tmp_path):
    (tmp_path / "a.yaml").write_text(SNAPSHOT.format(description="um"), "utf-8")
    (tmp_path / "b.yaml").write_text(SNAPSHOT.format(description="dois"), "utf-8")

    with pytest.raises(ConfigError, match="ABC-7 aparece com conteúdos diferentes"):
        load_snapshot_dir(tmp_path)


def test_missing_directory_and_invalid_file_are_config_errors(tmp_path):
    with pytest.raises(ConfigError, match="diretório de snapshots não encontrado"):
        load_snapshot_dir(tmp_path / "nada")
    (tmp_path / "bad.yaml").write_text("issue_key: X-1\n", "utf-8")
    with pytest.raises(ConfigError, match="bad.yaml: snapshot inválido"):
        load_snapshot_dir(tmp_path)
