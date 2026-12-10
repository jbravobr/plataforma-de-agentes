import re
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from plataforma.db import alembic_config, make_engine, metadata, upgrade

TABLES = {
    "suites",
    "cases",
    "labels",
    "critiques",
    "eval_runs",
    "users",
    "runs",
    "run_events",
    "finding_feedback",
    "jira_connections",
    "jira_oauth_nonces",
    "proposals",
    "proposal_events",
    "mandates",
    "mandate_events",
    "builder_requests",
    "finding_audit",
    "proposal_audit",
    "retention_sweeps",
    "llm_usage",
}


_CAST = re.compile(r"::[a-z ]+$")


def _default_differs(_context, _inspected, _column, inspected, _metadata, rendered) -> bool:
    """O comparador do Alembic quebra com default JSON no Postgres (`json = unknown`); aqui
    compara o texto do default, sem o cast que o Postgres acrescenta."""
    found = _CAST.sub("", inspected) if inspected else None
    return found != rendered


def schema_drift(url: str) -> tuple[list, set[str]]:
    engine = make_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": _default_differs}
        )
        drift = compare_metadata(context, metadata())
        tables = set(inspect(connection).get_table_names())
    engine.dispose()
    return drift, tables


def test_migrations_create_every_table_on_sqlite(tmp_path):
    url = f"sqlite:///{(tmp_path / 'var' / 'db.sqlite').as_posix()}"

    upgrade(url)
    upgrade(url)

    drift, tables = schema_drift(url)
    assert drift == []
    assert tables >= TABLES


@pytest.mark.postgres
def test_migrations_create_every_table_on_postgres(pg_url):
    upgrade(pg_url)

    drift, tables = schema_drift(pg_url)
    assert drift == []
    assert tables >= TABLES


def test_migrations_form_a_single_line_from_base_to_head():
    script = ScriptDirectory.from_config(alembic_config("sqlite://"))

    assert len(script.get_heads()) == 1
    assert len(script.get_bases()) == 1


def test_the_8_0m_migration_is_the_head_right_after_the_6c_one():
    script = ScriptDirectory.from_config(alembic_config("sqlite://"))

    assert script.get_heads() == ["0015"]
    assert script.get_revision("0015").down_revision == "0014"
    assert script.get_revision("0014").down_revision == "0013"
    assert script.get_revision("0013").down_revision == "0012"
    assert script.get_revision("0012").down_revision == "0011w3"


@pytest.mark.postgres
def test_migrations_go_up_down_and_up_again_on_postgres(pg_url):
    config = alembic_config(pg_url)

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    _, left = schema_drift(pg_url)
    command.upgrade(config, "head")

    drift, tables = schema_drift(pg_url)
    assert left == {"alembic_version"}
    assert drift == []
    assert tables >= TABLES


@pytest.mark.postgres
def test_each_migration_steps_down_and_back_up_on_postgres(pg_url):
    """Cada degrau desce e sobe sozinho: um downgrade que só funciona em cascata não passa."""
    config = alembic_config(pg_url)
    script = ScriptDirectory.from_config(config)
    revisions = [revision.revision for revision in reversed(list(script.walk_revisions()))]

    for revision in revisions:
        command.upgrade(config, revision)
        command.downgrade(config, "-1")
        command.upgrade(config, revision)

    drift, _ = schema_drift(pg_url)
    assert drift == []


def test_create_all_only_appears_in_tests():
    """O schema de produção sai só das migrações; `create_all` fica nos atalhos dos testes."""
    source = Path(__file__).resolve().parents[1] / "src" / "plataforma"
    found = [
        path.relative_to(source).as_posix()
        for path in source.rglob("*.py")
        if "create_all(" in path.read_text("utf-8")
    ]

    assert found == []
