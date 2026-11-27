import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from plataforma.cli import app

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = """\
issue_key: PSR-431
project: PSR
issue_type: Story
fields:
  description: Precisamos migrar o banco.
  acceptance_criteria: null
fetched_at: 2026-11-27T12:00:00Z
"""


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "platform.toml").write_text(
        '[models]\nevaluation = "avaliacao-padrao"\n'
        "[paths]\n"
        f'mandates_dir = "{(ROOT / "mandates").as_posix()}"\n'
        'jira_fields = "config/jira_fields.toml"\n'
        'database = "var/plataforma.db"\n',
        encoding="utf-8",
    )
    (tmp_path / "psr-431.yaml").write_text(SNAPSHOT, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLATAFORMA_USER", raising=False)
    return tmp_path


def cli(*args: str, code: int = 0) -> str:
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == code, result.output
    return result.output


def created_id(output: str) -> str:
    return re.search(r"(?:caso|rótulo|crítica) (\w+)", output).group(1)


def test_full_flow_configure_increment_critique_measure(workspace):
    cli(
        "gabarito", "suite", "create", "--id", "sa", "--name", "SA",
        "--agent", "solution_architect", "--owner", "ana",
        "--mandate", "ARQ-014", "--mandate", "ARQ-021",
        "--max-false-fail", "0", "--max-false-pass", "0", "--max-inconclusive", "0",
        "--min-cases", "1", "--author", "ana",
    )
    cli("gabarito", "suite", "update", "sa", "--status", "active", "--author", "ana")
    case_id = created_id(
        cli("gabarito", "case", "add", "--suite", "sa", "--snapshot", "psr-431.yaml",
            "--tag", "pdf", "--author", "bia")
    )
    cli("gabarito", "case", "accept", case_id, "--author", "bia", code=2)
    cli("gabarito", "case", "accept", case_id, "--author", "ana")
    label_id = created_id(
        cli("gabarito", "label", case_id, "--mandate", "ARQ-014", "--verdict", "pass",
            "--rationale", "errado de propósito", "--author", "bia")
    )
    cli("gabarito", "label", case_id, "--mandate", "ARQ-021", "--verdict", "fail",
        "--rationale", "sem critérios", "--author", "bia")

    failed = cli("gabarito", "run", "--suite", "sa", "--fake", code=1)
    assert "gate: FALHOU" in failed
    assert "false_fail" in failed

    critique_id = created_id(
        cli("gabarito", "critique", "open", "--target", f"label:{label_id}", "--kind",
            "label_wrong", "--proposed", "fail", "--body", "não há motivação", "--author", "caio")
    )
    assert critique_id in cli("gabarito", "critique", "list", "--suite", "sa", "--status", "open")
    cli("gabarito", "critique", "resolve", critique_id, "--accept", "--note", "procede",
        "--author", "ana")

    passed = cli("gabarito", "run", "--suite", "sa", "--fake")
    assert "gate: PASSOU" in passed
    assert "regressões vs run anterior:\n  nenhuma" in passed
    assert "gate: PASSOU" in cli("gabarito", "report", "--suite", "sa", "--last")
    assert "ARQ-014: 0 caso(s)" in cli("gabarito", "agreement", "--suite", "sa")

    exported = cli("gabarito", "export", "--suite", "sa")
    assert "acceptance_criteria: null" in exported
    (workspace / "sa.yaml").write_text(exported, encoding="utf-8")
    assert "já existentes: 5" in cli("gabarito", "import", "sa.yaml", "--author", "ana")
    assert "[active]" in cli("gabarito", "suite", "list")


def test_author_is_required(workspace):
    output = cli(
        "gabarito", "suite", "create", "--id", "x", "--name", "X", "--agent", "a",
        "--owner", "ana", "--mandate", "ARQ-014", "--max-false-fail", "0",
        "--max-false-pass", "0", "--max-inconclusive", "0", "--min-cases", "1", code=2,
    )

    assert "PLATAFORMA_USER" in output


def test_author_from_env(workspace, monkeypatch):
    monkeypatch.setenv("PLATAFORMA_USER", "ana")

    cli(
        "gabarito", "suite", "create", "--id", "x", "--name", "X", "--agent", "a",
        "--owner", "ana", "--mandate", "ARQ-014", "--max-false-fail", "0",
        "--max-false-pass", "0", "--max-inconclusive", "0", "--min-cases", "1",
    )


def test_invalid_slug_and_bad_target_are_clean_errors(workspace):
    assert "erro:" in cli(
        "gabarito", "suite", "create", "--id", "Com Espaço", "--name", "X", "--agent", "a",
        "--owner", "ana", "--mandate", "ARQ-014", "--max-false-fail", "0",
        "--max-false-pass", "0", "--max-inconclusive", "0", "--min-cases", "1",
        "--author", "ana", code=2,
    )
    assert "--target" in cli(
        "gabarito", "critique", "open", "--target", "issue:1", "--kind", "other",
        "--body", "x", "--author", "ana", code=2,
    )
    assert "RUN_ID" in cli("gabarito", "report", code=2)


def test_import_requires_author_who_owns_the_suite(workspace):
    seed = str(ROOT / "eval" / "seed" / "solution_architect.yaml")

    assert "PLATAFORMA_USER" in cli("gabarito", "import", seed, code=2)
    assert "não é owner" in cli("gabarito", "import", seed, "--author", "bia", code=2)
    assert "suite criada" in cli("gabarito", "import", seed, "--author", "arquitetura")
    assert "gate: PASSOU" in cli("gabarito", "run", "--suite", "solution_architect-smoke", "--fake")
