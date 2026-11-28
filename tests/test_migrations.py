import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from plataforma.db import make_engine, metadata, upgrade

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
}


def schema_drift(url: str) -> tuple[list, set[str]]:
    engine = make_engine(url)
    with engine.connect() as connection:
        drift = compare_metadata(MigrationContext.configure(connection), metadata())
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
