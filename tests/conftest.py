from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from plataforma.runtime import migrate

TEMPLATE = "plataforma_template"


@pytest.fixture(scope="session")
def pg_server(tmp_path_factory):
    """Postgres embutido (pgserver), um por sessão de testes."""
    try:
        import pgserver
    except ImportError as exc:
        pytest.skip(f"pgserver não instalado ({exc}); testes Postgres pulados")
    try:
        server = pgserver.get_server(tmp_path_factory.mktemp("pgdata"), cleanup_mode="stop")
    except Exception as exc:
        pytest.skip(f"pgserver não subiu nesta máquina ({exc}); testes Postgres pulados")
    yield server
    server.cleanup()


def _sqlalchemy_url(uri: str) -> str:
    return uri.replace("postgresql://", "postgresql+psycopg://", 1)


def _admin(server):
    return create_engine(_sqlalchemy_url(server.get_uri()), isolation_level="AUTOCOMMIT")


def _fresh_database(server, template: str | None = None):
    name = f"t_{uuid4().hex[:12]}"
    copy = f' TEMPLATE "{template}"' if template else ""
    admin = _admin(server)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"{copy}'))
    yield _sqlalchemy_url(server.get_uri(name))
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def pg_template(pg_server):
    """Banco migrado uma vez; cada teste copia dele, o que é mais rápido que migrar."""
    admin = _admin(pg_server)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{TEMPLATE}"'))
    admin.dispose()
    migrate(_sqlalchemy_url(pg_server.get_uri(TEMPLATE)))
    return TEMPLATE


@pytest.fixture
def pg_url(pg_server):
    """Banco novo e vazio por teste, apagado no fim."""
    yield from _fresh_database(pg_server)


@pytest.fixture
def db_url(pg_server, pg_template):
    """Banco novo já migrado por teste, apagado no fim."""
    yield from _fresh_database(pg_server, pg_template)
