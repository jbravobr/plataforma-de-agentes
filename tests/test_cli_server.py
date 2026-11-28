import json
import logging
from datetime import timedelta
from pathlib import Path

import pytest
from builders import user_id
from typer.testing import CliRunner
from workers import ROOT

from plataforma.cli import app
from plataforma.db import make_engine
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput
from plataforma.runtime import clock

SETTINGS_ENV = (
    "PLATAFORMA_ENV",
    "PLATAFORMA_AUTH_MODE",
    "PLATAFORMA_EVALUATOR",
    "JIRA_ACCESS",
    "DATABASE_URL",
    "OIDC_ISSUER",
    "OIDC_AUDIENCE",
    "OIDC_JWKS_URL",
    "PLATAFORMA_SECRET_KEY",
    "ATLASSIAN_CLIENT_ID",
    "ATLASSIAN_CLIENT_SECRET",
    "ATLASSIAN_REDIRECT_URI",
    "JIRA_CLOUD_ID",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in SETTINGS_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(ROOT)


@pytest.fixture(autouse=True)
def restore_logging():
    """Os comandos trocam o handler do logger raiz pelo stderr do CliRunner, que fecha."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = False


def invoke(*args: str, env: dict[str, str] | None = None):
    return CliRunner().invoke(app, list(args), env=env)


def test_api_refuses_to_start_in_dev_mode_outside_local(monkeypatch):
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("a API não deveria subir"))
    env = {"PLATAFORMA_AUTH_MODE": "dev", "DATABASE_URL": "postgresql://u@h/db"}

    result = invoke("api", env={**env, "PLATAFORMA_ENV": "production"})

    assert result.exit_code == 2
    assert "PLATAFORMA_AUTH_MODE=dev só é aceito com PLATAFORMA_ENV=local" in result.output


def test_errors_reach_stderr_in_utf8_even_on_a_windows_console(monkeypatch):
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("a API não deveria subir"))
    env = {
        "PLATAFORMA_AUTH_MODE": "dev",
        "DATABASE_URL": "postgresql://u@h/db",
        "PLATAFORMA_ENV": "production",
    }

    result = CliRunner(charset="cp1252").invoke(app, ["api"], env=env)

    assert result.exit_code == 2
    assert "dev só é aceito com" in result.stderr_bytes.decode("utf-8")


def test_api_starts_in_dev_mode_when_local(monkeypatch):
    started = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: started.update(kwargs))
    env = {
        "PLATAFORMA_AUTH_MODE": "dev",
        "PLATAFORMA_ENV": "local",
        "DATABASE_URL": "postgresql://u@h/db",
        "JIRA_ACCESS": "snapshot",
    }

    result = invoke("api", "--port", "8123", env=env)

    assert result.exit_code == 0, result.output
    assert (started["host"], started["port"]) == ("127.0.0.1", 8123)


def test_worker_refuses_fake_evaluator_outside_local():
    env = {
        "PLATAFORMA_EVALUATOR": "fake",
        "DATABASE_URL": "postgresql://u@h/db",
        "OIDC_ISSUER": "i",
        "OIDC_AUDIENCE": "a",
        "OIDC_JWKS_URL": "j",
    }

    result = invoke("worker", "--once", env=env)

    assert result.exit_code == 2
    assert "PLATAFORMA_EVALUATOR=fake só é aceito com PLATAFORMA_ENV=local" in result.output


def test_openapi_in_the_repo_matches_the_code(tmp_path):
    output = tmp_path / "openapi.json"

    result = invoke("openapi", "--output", str(output))

    assert result.exit_code == 0, result.output
    spec = json.loads(output.read_text("utf-8"))
    assert "/api/v1/runs/{run_id}/findings/{mandate_id}/feedback" in spec["paths"]
    committed = Path(ROOT / "web" / "openapi.json").read_text("utf-8")
    assert output.read_text("utf-8") == committed, "rode: uv run plataforma openapi"


def test_db_upgrade_needs_database_url():
    result = invoke("db", "upgrade")

    assert result.exit_code == 2
    assert "defina DATABASE_URL" in result.output


@pytest.mark.postgres
def test_db_upgrade_and_worker_once_from_the_command_line(pg_url):
    upgraded = invoke("db", "upgrade", env={"DATABASE_URL": pg_url})
    engine = make_engine(pg_url)
    queue = RunQueue(engine, clock=clock, lease=timedelta(seconds=5), max_attempts=1)
    job = AgentRunInput(agent_id="solution_architect", issue_key="PSR-501")
    run, _ = queue.enqueue(user_id(engine, "ana"), job, "k1")
    env = {
        "DATABASE_URL": pg_url,
        "PLATAFORMA_ENV": "local",
        "PLATAFORMA_AUTH_MODE": "dev",
        "PLATAFORMA_EVALUATOR": "fake",
        "JIRA_ACCESS": "snapshot",
    }

    worked = invoke("worker", "--once", env=env)

    assert upgraded.exit_code == 0, upgraded.output
    assert worked.exit_code == 0, worked.output
    assert queue.get(run.id).status == "succeeded"
    engine.dispose()
