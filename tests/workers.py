"""Montagem de worker para testes e o processo de worker que trava num ponto escolhido.

O processo condenado avisa por arquivo que chegou ao ponto e fica parado até ser morto:
- `evaluate`: no nó evaluate da avaliação;
- `open`: depois de gravar a proposta, antes do checkpoint de open_proposal;
- `write`: depois do PUT no overlay local, antes de gravar `applied`;
- `architecture`: no nó evaluate do solution_architect (regras ARQ-*), com os workflows do
  diretório dado; os outros agentes avaliam normalmente. Cada evento de nó demora 0,5 s para
  ser gravado: o nó seguinte não pode começar antes de o evento do anterior estar no banco.
"""

import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

from cryptography.fernet import Fernet

from plataforma.config import (
    Destination,
    GenerationConfig,
    ModelsConfig,
    PathsConfig,
    PlatformConfig,
)
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.proposals.repository import Proposals
from plataforma.proposals.writers import SnapshotFieldWriter
from plataforma.runs.queue import RunQueue
from plataforma.runtime import agent_registry, open_worker
from plataforma.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
CONFIG = PlatformConfig(
    models=ModelsConfig(evaluation="avaliacao-padrao"),
    paths=PathsConfig(
        mandates_dir=ROOT / "mandates",
        agents_dir=ROOT / "agents",
        workflows_dir=ROOT / "workflows",
        jira_fields=ROOT / "tests" / "fixtures" / "jira_fields.toml",
        database=ROOT / "var" / "unused.db",
    ),
)
AGENT_IDS = agent_registry(CONFIG).ids()
GENERATOR = "gerador_teste"
GEN_CONFIG = CONFIG.model_copy(
    update={
        "paths": CONFIG.paths.model_copy(
            update={
                "agents_dir": ROOT / "tests" / "fixtures" / "agentes_geracao",
                "workflows_dir": ROOT / "tests" / "fixtures" / "workflows_geracao",
            }
        ),
        "generation": GenerationConfig(
            max_page_chars=2_000,
            max_context_chars=5_000,
            destinations={GENERATOR: Destination(space_key="ARQ", parent_id="426096")},
        ),
    }
)
"""Config com só o agente gerador de teste (tests/fixtures/agentes_geracao) e o workflow de
duas notas dele (tests/fixtures/workflows_geracao), publicando abaixo da página 426096 do
espaço ARQ."""
NO_OVERLAY = ROOT / "tests" / "sem-overlay"
"""Overlay padrão dos testes que não escrevem: um arquivo aqui aparece no git status."""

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
        "snapshot_write_dir": NO_OVERLAY,
        "evaluator": "fake",
        "run_lease_seconds": 1.0,
        **overrides,
    }
    return Settings(**values)


def hang(marker: Path, stage: str) -> NoReturn:
    marker.write_text(stage, "utf-8")
    while True:
        time.sleep(1)


def counting_write(log: Path, after: Callable[[], None] = lambda: None) -> Callable:
    """SnapshotFieldWriter.write que anota cada PUT em `log`, compartilhado entre processos."""
    original = SnapshotFieldWriter.write

    def write(self, issue_key, field_id, text):
        original(self, issue_key, field_id, text)
        with log.open("a", encoding="utf-8") as handle:
            handle.write(f"PUT {issue_key} {field_id}\n")
        after()

    return write


class HangingEvaluator(HeuristicEvaluator):
    def __init__(self, marker: Path):
        self._marker = marker

    def evaluate(self, snapshot, mandates):
        hang(self._marker, "evaluate")


class HangingOnArchitecture(HeuristicEvaluator):
    def __init__(self, marker: Path):
        self._marker = marker

    def evaluate(self, snapshot, mandates):
        if any(mandate.id.startswith("ARQ-") for mandate in mandates):
            hang(self._marker, "architecture")
        return super().evaluate(snapshot, mandates)


def with_workflows(config: PlatformConfig, directory: Path) -> PlatformConfig:
    paths = config.paths.model_copy(update={"workflows_dir": directory})
    return config.model_copy(update={"paths": paths})


def main(
    database_url: str, marker: str, stage: str = "evaluate", overlay: str = "", workflows: str = ""
) -> None:
    signal = Path(marker)
    overrides = {"snapshot_write_dir": Path(overlay)} if overlay else {}
    evaluators = {"evaluate": HangingEvaluator, "architecture": HangingOnArchitecture}
    evaluator = evaluators[stage](signal) if stage in evaluators else None
    config = with_workflows(CONFIG, Path(workflows)) if workflows else CONFIG
    if stage == "write":
        log = signal.parent / "puts.log"
        SnapshotFieldWriter.write = counting_write(log, after=lambda: hang(signal, stage))
    if stage == "open":
        original = Proposals.open

        def open_then_hang(self, *args):
            original(self, *args)
            hang(signal, stage)

        Proposals.open = open_then_hang
    if stage == "architecture":
        record_node = RunQueue.record_node

        def slow_record_node(self, *args, **kwargs):
            time.sleep(0.5)
            return record_node(self, *args, **kwargs)

        RunQueue.record_node = slow_record_node
    settings = worker_settings(database_url, **overrides)
    with open_worker(settings, config, {}, evaluator=evaluator) as worker:
        worker.run_forever(threading.Event(), poll_seconds=0.1)


if __name__ == "__main__":
    main(*sys.argv[1:])
