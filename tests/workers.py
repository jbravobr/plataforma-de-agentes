"""Montagem de worker para testes e o processo de worker que trava no meio da avaliação."""

import sys
import threading
import time
from pathlib import Path

from cryptography.fernet import Fernet

from plataforma.config import ModelsConfig, PathsConfig, PlatformConfig
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.runtime import open_worker
from plataforma.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
CONFIG = PlatformConfig(
    models=ModelsConfig(evaluation="avaliacao-padrao"),
    paths=PathsConfig(
        mandates_dir=ROOT / "mandates",
        jira_fields=ROOT / "config" / "jira_fields.toml",
        database=ROOT / "var" / "unused.db",
    ),
)

OAUTH = {
    "secret_key": Fernet.generate_key().decode(),
    "atlassian": {
        "client_id": "app-id",
        "client_secret": "app-secret",
        "redirect_uri": "http://localhost:5173/api/v1/jira/callback",
    },
}


def worker_settings(database_url: str, **overrides) -> Settings:
    values = {
        "env": "local",
        "auth_mode": "dev",
        "database_url": database_url,
        "jira_access": "snapshot",
        "snapshot_dir": ROOT / "eval" / "seed",
        "evaluator": "fake",
        "run_lease_seconds": 1.0,
        **overrides,
    }
    return Settings(**values)


class HangingEvaluator(HeuristicEvaluator):
    """Avisa por arquivo que o nó evaluate começou e fica parado até o processo morrer."""

    def __init__(self, marker: Path):
        self._marker = marker

    def evaluate(self, snapshot, mandates):
        self._marker.write_text("evaluate", "utf-8")
        while True:
            time.sleep(1)


def main(database_url: str, marker: str) -> None:
    settings = worker_settings(database_url)
    with open_worker(settings, CONFIG, {}, evaluator=HangingEvaluator(Path(marker))) as worker:
        worker.run_forever(threading.Event(), poll_seconds=0.1)


if __name__ == "__main__":
    main(*sys.argv[1:])
