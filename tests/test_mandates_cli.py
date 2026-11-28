from datetime import UTC, datetime
from pathlib import Path

import pytest
from builders import TODAY
from typer.testing import CliRunner
from workers import AGENT_IDS

from plataforma.cli import app
from plataforma.db import make_engine
from plataforma.mandates.repository import DbCatalog, Mandates

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "platform.toml").write_text(
        '[models]\nevaluation = "avaliacao-padrao"\n'
        "[paths]\n"
        f'mandates_dir = "{(ROOT / "mandates").as_posix()}"\n'
        f'agents_dir = "{(ROOT / "agents").as_posix()}"\n'
        f'jira_fields = "{(ROOT / "tests" / "fixtures" / "jira_fields.toml").as_posix()}"\n'
        'database = "var/plataforma.db"\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLATAFORMA_USER", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    return tmp_path


@pytest.fixture
def engine(workspace):
    engine = make_engine(f"sqlite:///{(workspace / 'var' / 'plataforma.db').as_posix()}")
    yield engine
    engine.dispose()


def reader(engine) -> Mandates:
    return Mandates(engine, clock=lambda: datetime.now(UTC), fields=[], agents=AGENT_IDS)


def cli(*args: str, code: int = 0) -> str:
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == code, result.output
    return result.output


def test_load_yaml_keeps_the_file_status_and_is_idempotent(workspace, engine):
    first = cli("mandates", "load-yaml", "--author", "arquitetura")
    again = cli("mandates", "load-yaml", "--author", "arquitetura")

    def examples(prefix: str) -> list[str]:
        return [f"{prefix}-00{n} v1" for n in range(1, 5)]

    loaded = [
        *examples("ADR"),
        "ARQ-014 v3",
        "ARQ-021 v2",
        *examples("DIA"),
        *examples("DOR"),
        *examples("DRP"),
    ]
    assert first.splitlines() == [f"{item}: gravado" for item in loaded]
    assert again.splitlines() == [f"{item}: já estava igual" for item in loaded]
    active = DbCatalog(engine).active(TODAY, "solution_architect")
    assert [(m.id, m.version, m.status) for m in active] == [
        ("ARQ-014", 3, "approved"),
        ("ARQ-021", 2, "approved"),
    ]
    record = reader(engine).version("ARQ-014", 3)
    assert (record.provenance.kind, record.provenance.imported_by, record.owners) == (
        "yaml",
        "arquitetura",
        ["arquitetura"],
    )


def test_load_yaml_with_a_new_version_retires_the_loaded_one(workspace, engine, tmp_path):
    cli("mandates", "load-yaml", "--author", "arquitetura")
    newer = tmp_path / "novos"
    newer.mkdir()
    text = (ROOT / "mandates" / "ARQ-014.yaml").read_text("utf-8")
    (newer / "ARQ-014.yaml").write_text(
        text.replace("version: 3", "version: 4").replace("contexto e motivação.", "o porquê."),
        encoding="utf-8",
    )

    assert cli("mandates", "load-yaml", "--author", "ana", "--dir", str(newer)) == (
        "ARQ-014 v4: gravado\n"
    )
    versions = reader(engine).versions("ARQ-014")
    assert [(r.version, r.status, r.superseded_by) for r in versions] == [
        (3, "retired", 4),
        (4, "approved", None),
    ]
    assert versions[1].owners == ["arquitetura"]


def test_load_yaml_refuses_a_loaded_version_with_other_content(workspace, tmp_path):
    cli("mandates", "load-yaml", "--author", "arquitetura")
    changed = tmp_path / "mudado"
    changed.mkdir()
    text = (ROOT / "mandates" / "ARQ-014.yaml").read_text("utf-8")
    (changed / "ARQ-014.yaml").write_text(text.replace("motivação.", "o porquê."), "utf-8")

    output = cli("mandates", "load-yaml", "--author", "ana", "--dir", str(changed), code=2)

    assert "outro conteúdo" in output


def test_load_yaml_needs_an_author(workspace):
    assert "PLATAFORMA_USER" in cli("mandates", "load-yaml", code=2)


ROVO = ROOT / "tests" / "fixtures" / "rovo" / "prompts.yaml"


def test_rovo_prompts_become_drafts_with_their_origin_and_reimport_is_a_no_op(workspace, engine):
    cli("mandates", "load-yaml", "--author", "arquitetura")

    first = cli("mandates", "import-rovo", str(ROVO), "--author", "ana")
    again = cli("mandates", "import-rovo", str(ROVO), "--author", "bia")

    assert first.splitlines() == ["ROVO-1 v1: gravado", "ROVO-2 v1: gravado"]
    assert again.splitlines() == ["ROVO-1 v1: já estava igual", "ROVO-2 v1: já estava igual"]
    imported = [r for r in reader(engine).latest() if r.provenance.kind == "rovo"]
    assert [(r.id, r.version, r.status, r.owners) for r in imported] == [
        ("ROVO-1", 1, "draft", ["ana"]),
        ("ROVO-2", 1, "draft", ["ana"]),
    ]
    origin = imported[0].provenance
    assert origin.confluence_url.startswith("https://exemplo.atlassian.net/wiki/")
    assert origin.prompt == imported[0].body.text
    assert (origin.page_title, origin.imported_by) == (imported[0].body.title, "ana")
    active = DbCatalog(engine).active(TODAY, "solution_architect")
    assert [m.id for m in active] == ["ARQ-014", "ARQ-021"]


def test_import_rovo_reports_a_bad_file(workspace, tmp_path):
    broken = tmp_path / "ruim.yaml"
    broken.write_text("- confluence_url: https://exemplo.atlassian.net/wiki/x\n", "utf-8")

    assert "page_title" in cli("mandates", "import-rovo", str(broken), "--author", "ana", code=2)
