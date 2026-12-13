import os
from uuid import uuid4

import pytest
from builders import FETCHED
from fastapi.testclient import TestClient
from roteiro_claude import Roteiro
from sqlalchemy import create_engine, text
from workers import AGENT_IDS, CONFIG, worker_settings

from plataforma.api.app import create_app
from plataforma.db import make_engine, sqlalchemy_url
from plataforma.evaluation.mandates import load_mandates
from plataforma.mandates.repository import Mandates
from plataforma.runtime import migrate, open_worker


@pytest.fixture(scope="session")
def pg_admin():
    """Servidor de TEST_DATABASE_URL. O banco da URL só recebe CREATE e DROP DATABASE."""
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL não definida; testes Postgres pulados")
    admin = create_engine(sqlalchemy_url(url), isolation_level="AUTOCOMMIT")
    yield admin
    admin.dispose()


def _database(admin, template: str | None = None):
    """Banco temporário pt_*, criado vazio ou copiado do modelo, e apagado no fim."""
    name = f"pt_{uuid4().hex[:12]}"
    copy = f' TEMPLATE "{template}"' if template else ""
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"{copy}'))
    try:
        yield name, admin.url.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))


@pytest.fixture(scope="session")
def pg_template(pg_admin):
    """Banco migrado e com os YAML de mandates/ carregados, como depois de `plataforma db
    upgrade` e `plataforma mandates load-yaml`, uma vez por sessão; cada teste copia dele, o
    que é mais rápido que migrar."""
    for name, url in _database(pg_admin):
        migrate(url)
        engine = make_engine(url)
        Mandates(engine, clock=lambda: FETCHED, fields=[], agents=AGENT_IDS).load_yaml(
            "arquitetura", load_mandates(CONFIG.paths.mandates_dir)
        )
        engine.dispose()
        yield name


@pytest.fixture
def pg_url(pg_admin):
    """Banco novo e vazio por teste."""
    for _, url in _database(pg_admin):
        yield url


@pytest.fixture
def db_url(pg_admin, pg_template):
    """Banco novo já migrado por teste."""
    for _, url in _database(pg_admin, pg_template):
        yield url


@pytest.fixture
def overlay_dir(tmp_path):
    """Overlay local do Jira snapshot deste teste: onde as propostas aplicadas escrevem."""
    return tmp_path / "jira-local"


@pytest.fixture
def api(db_url, overlay_dir):
    """API em modo dev (local), com o mesmo banco e o mesmo overlay do worker de teste."""
    settings = worker_settings(db_url, snapshot_write_dir=overlay_dir)
    with TestClient(create_app(settings, config=CONFIG)) as client:
        yield client


@pytest.fixture
def work(db_url, overlay_dir):
    """Roda o worker até a fila esvaziar."""

    def drain() -> None:
        settings = worker_settings(db_url, snapshot_write_dir=overlay_dir)
        with open_worker(settings, CONFIG, {}) as worker:
            while worker.run_once():
                pass

    return drain


@pytest.fixture
def roteiro(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_FALSO", str(tmp_path))
    return Roteiro(tmp_path)
