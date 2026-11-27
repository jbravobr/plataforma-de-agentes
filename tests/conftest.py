from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text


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


@pytest.fixture
def pg_url(pg_server):
    """Banco novo e vazio por teste, apagado no fim."""
    name = f"t_{uuid4().hex[:12]}"
    admin = create_engine(_sqlalchemy_url(pg_server.get_uri()), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    yield _sqlalchemy_url(pg_server.get_uri(name))
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
