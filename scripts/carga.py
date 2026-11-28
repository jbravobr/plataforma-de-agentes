"""Teste de carga: N pedidos de avaliação concorrentes contra a API e W workers reais.

Roda com o avaliador fake e o Jira de snapshot (issues de eval/seed), num banco Postgres
descartável. Mede a vazão, o p50 e o p95 da espera na fila (started_at - created_at) e da execução
(finished_at - started_at), os erros e a execução duplicada (eventos `started` e `succeeded`
por run contra `attempts`). Confere que o orçamento não barra: nenhum 429 e nenhuma linha em
llm_usage. Sai com 1 se houver erro, duplicado ou uso gravado.

Uso, na raiz do repo, com CARGA_DATABASE_URL apontando para um banco vazio:
    uv run python scripts/carga.py --runs 200 --concurrency 20 --workers 2

O script recusa banco que já tem runs. Os processos da plataforma não herdam as variáveis
ATLASSIAN*, JIRA*, LLM*, ANTHROPIC*, PLATAFORMA* e DATABASE* do ambiente.
"""

import argparse
import asyncio
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NamedTuple
from uuid import UUID, uuid4

import httpx
from sqlalchemy import Engine, create_engine, func, inspect, select

from plataforma.budget import LlmUsageRow
from plataforma.db import sqlalchemy_url
from plataforma.jira.snapshots import load_snapshot_dir
from plataforma.runs.lifecycle import FINAL
from plataforma.runs.store import RunEventRow, RunRow

REPO = Path(__file__).resolve().parents[1]
CLI = (sys.executable, "-c", "from plataforma.cli import app; app()")
NOT_INHERITED = ("ATLASSIAN", "JIRA", "LLM", "ANTHROPIC", "PLATAFORMA", "DATABASE")


@dataclass(frozen=True)
class Accepted:
    run_id: UUID
    seconds: float


@dataclass(frozen=True)
class Refused:
    status: int
    code: str | None
    seconds: float

    @property
    def label(self) -> str:
        return f"{self.status} {self.code}"


@dataclass(frozen=True)
class Unreachable:
    error: str
    seconds: float

    @property
    def label(self) -> str:
        return f"sem resposta ({self.error})"


Answer = Accepted | Refused | Unreachable


@dataclass(frozen=True)
class RunFacts:
    id: UUID
    status: str
    error_code: str | None
    attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    started: int
    succeeded: int

    @property
    def duplicated(self) -> bool:
        expected = 1 if self.status == "succeeded" else 0
        return (
            self.started > 1
            or self.attempts > 1
            or self.started != self.attempts
            or self.succeeded != expected
        )


class Spread(NamedTuple):
    p50: float
    p95: float


def spread(values: list[float]) -> Spread | None:
    if len(values) < 2:
        return Spread(values[0], values[0]) if values else None
    cuts = statistics.quantiles(values, n=100, method="inclusive")
    return Spread(cuts[49], cuts[94])


def seconds(start: datetime | None, end: datetime | None) -> float | None:
    return None if start is None or end is None else (end - start).total_seconds()


class Stored(NamedTuple):
    facts: list[RunFacts]
    runs: int
    usage_rows: int


class Logs(NamedTuple):
    errors: int
    finished_by: Counter[str]


@dataclass(frozen=True)
class Report:
    answers: list[Answer]
    submit_seconds: float
    stored: Stored
    logs: Logs
    exited: list[str]

    @property
    def refused(self) -> list[Refused | Unreachable]:
        return [a for a in self.answers if not isinstance(a, Accepted)]

    @property
    def late(self) -> int:
        return sum(f.status not in FINAL for f in self.stored.facts)

    @property
    def duplicates(self) -> int:
        return sum(f.duplicated for f in self.stored.facts)

    def problems(self) -> list[str]:
        facts = self.stored.facts
        found = {
            "pedidos fora de 202": len(self.refused),
            "runs que não terminaram succeeded": sum(
                f.status in FINAL and f.status != "succeeded" for f in facts
            ),
            "runs fora de status final no prazo": self.late,
            "runs duplicados": self.duplicates,
            "runs no banco além dos aceitos": self.stored.runs - len(facts),
            "linhas em llm_usage": self.stored.usage_rows,
            "linhas de erro nos logs": self.logs.errors,
            "processos que saíram antes do fim": len(self.exited),
        }
        return [f"{name}: {total}" for name, total in found.items() if total]

    def lines(self, cfg: argparse.Namespace) -> list[str]:
        facts = self.stored.facts
        posts = spread([a.seconds for a in self.answers])
        first = min((f.created_at for f in facts), default=None)
        done = [f for f in facts if f.finished_at is not None]
        last = max((f.finished_at for f in done), default=None)
        window = seconds(first, last)
        queue = spread([s for f in facts if (s := seconds(f.created_at, f.started_at)) is not None])
        run = spread([s for f in done if (s := seconds(f.started_at, f.finished_at)) is not None])
        errors = Counter(f.error_code for f in facts if f.status == "failed")
        throttled = sum(isinstance(a, Refused) and a.status == 429 for a in self.answers)
        return [
            f"carga: {cfg.runs} pedidos, {cfg.concurrency} concorrentes, {cfg.workers} workers, "
            f"agente {cfg.agent}, avaliador fake, Jira de snapshot",
            f"pedidos: {len(self.answers) - len(self.refused)} aceitos com 202 em "
            f"{_s(self.submit_seconds)} = {_rate(len(self.answers), self.submit_seconds)} "
            f"pedidos/s; POST p50/p95 {_spread(posts)}",
            f"erros HTTP: {_counts(Counter(a.label for a in self.refused))}",
            f"runs por status: {_counts(Counter(f.status for f in facts))}",
            f"vazão: {len(done)} runs em {_s(window)} (primeiro created_at ao último "
            f"finished_at) = {_rate(len(done), window)} runs/s",
            f"fila (started_at - created_at): p50/p95 {_spread(queue)}",
            f"execução (finished_at - started_at): p50/p95 {_spread(run)}",
            f"runs terminados por processo (logs): {_counts(self.logs.finished_by)}",
            f"runs failed por error_code: {_counts(errors)}",
            f"prazo de {cfg.deadline:.0f} s estourado: {self.late} runs fora de status final",
            f"duplicados: {self.duplicates} "
            f"(started por run {_counts(Counter(f.started for f in facts))}; "
            f"attempts {_counts(Counter(f.attempts for f in facts))}; "
            f"succeeded por run {_counts(Counter(f.succeeded for f in facts))})",
            f"orçamento: {throttled} respostas 429, {self.stored.usage_rows} linhas em llm_usage",
            f"runs no banco: {self.stored.runs}; linhas de erro nos logs: {self.logs.errors}; "
            f"processos que saíram antes do fim: {', '.join(self.exited) or 'nenhum'}",
        ]


def _s(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f} s"


def _spread(value: Spread | None) -> str:
    return "-" if value is None else f"{value.p50:.3f} s / {value.p95:.3f} s"


def _rate(total: int, window: float | None) -> str:
    return "-" if not window else f"{total / window:.2f}"


def _counts(counter: Counter) -> str:
    return ", ".join(f"{key}: {total}" for key, total in sorted(counter.items())) or "nenhum"


def child_env(database_url: str, work: Path) -> dict[str, str]:
    return {
        key: value for key, value in os.environ.items() if not key.startswith(NOT_INHERITED)
    } | {
        "DATABASE_URL": database_url,
        "PLATAFORMA_ENV": "local",
        "PLATAFORMA_AUTH_MODE": "dev",
        "JIRA_ACCESS": "snapshot",
        "PLATAFORMA_EVALUATOR": "fake",
        "PLATAFORMA_SNAPSHOT_WRITE_DIR": str(work / "jira-local"),
        "PLATAFORMA_CONFLUENCE_LOCAL_DIR": str(work / "confluence-local"),
        "PYTHONIOENCODING": "utf-8",
    }


def refuse_used(engine: Engine) -> None:
    with engine.connect() as connection:
        if inspect(connection).has_table("runs") and connection.scalar(
            select(func.count()).select_from(RunRow)
        ):
            raise SystemExit(
                "o banco de CARGA_DATABASE_URL já tem runs; use um banco vazio e descartável"
            )


def cli(env: dict[str, str], *args: str) -> None:
    result = subprocess.run(
        [*CLI, *args], cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode != 0:
        raise SystemExit(f"plataforma {' '.join(args)} falhou:\n{result.stderr}")


def launch(env: dict[str, str], log: Path, *args: str) -> subprocess.Popen:
    with log.open("w", encoding="utf-8") as handle:
        return subprocess.Popen(
            [*CLI, *args], cwd=REPO, env=env, stdout=handle, stderr=subprocess.STDOUT
        )


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_live(base: str, api: subprocess.Popen, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if api.poll() is not None:
            raise SystemExit(f"a API saiu com {api.returncode} antes de responder")
        try:
            if httpx.get(f"{base}/api/v1/health/live", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise SystemExit(f"a API não respondeu em {timeout:.0f} s")


async def request_all(base: str, cfg: argparse.Namespace, keys: list[str]) -> list[Answer]:
    stamp = uuid4().hex[:8]
    gate = asyncio.Semaphore(cfg.concurrency)
    async with httpx.AsyncClient(
        base_url=base,
        headers={"X-Dev-User": cfg.user},
        timeout=120,
        limits=httpx.Limits(max_connections=cfg.concurrency),
    ) as client:

        async def one(index: int) -> Answer:
            body = {
                "input": {"issue_key": keys[index % len(keys)]},
                "idempotency_key": f"carga-{stamp}-{index}",
            }
            async with gate:
                began = time.perf_counter()
                try:
                    response = await client.post(f"/api/v1/agents/{cfg.agent}/runs", json=body)
                except httpx.HTTPError as exc:
                    return Unreachable(type(exc).__name__, time.perf_counter() - began)
                took = time.perf_counter() - began
            is_json = response.headers.get("content-type", "").startswith("application/json")
            data = response.json() if is_json else {}
            if response.status_code == 202:
                return Accepted(UUID(data["run_id"]), took)
            return Refused(response.status_code, data.get("code"), took)

        return await asyncio.gather(*(one(index) for index in range(cfg.runs)))


def wait_final(
    engine: Engine, ids: list[UUID], processes: dict[str, subprocess.Popen], timeout: float
) -> None:
    deadline = time.monotonic() + timeout
    pending = select(func.count()).where(RunRow.id.in_(ids), RunRow.status.not_in(FINAL))
    while time.monotonic() < deadline and all(p.poll() is None for p in processes.values()):
        with engine.connect() as connection:
            if not connection.scalar(pending):
                return
        time.sleep(0.5)


def collect(engine: Engine, ids: list[UUID]) -> Stored:
    started = func.count().filter(RunEventRow.kind == "started")
    succeeded = func.count().filter(RunEventRow.kind == "succeeded")
    query = (
        select(
            RunRow.id,
            RunRow.status,
            RunRow.error_code,
            RunRow.attempts,
            RunRow.created_at,
            RunRow.started_at,
            RunRow.finished_at,
            started,
            succeeded,
        )
        .outerjoin(RunEventRow, RunEventRow.run_id == RunRow.id)
        .where(RunRow.id.in_(ids))
        .group_by(RunRow.id)
    )
    with engine.connect() as connection:
        facts = [RunFacts(*row) for row in connection.execute(query)]
        runs = connection.scalar(select(func.count()).select_from(RunRow))
        usage = connection.scalar(select(func.count()).select_from(LlmUsageRow))
    return Stored(facts, runs, usage)


def read_logs(work: Path) -> Logs:
    errors, finished = 0, Counter()
    for log in sorted(work.glob("*.log")):
        for line in log.read_text("utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                entry = {}
            errors += entry.get("level") == "ERROR" or "Traceback" in line
            finished[log.stem] += entry.get("msg") == "execução terminada"
    return Logs(errors, +finished)


def stop(processes: dict[str, subprocess.Popen]) -> None:
    for process in processes.values():
        if process.poll() is None:
            process.terminate()
    for process in processes.values():
        process.wait(15)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", default="solution_architect")
    parser.add_argument("--runs", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--deadline", type=float, default=600, help="segundos até o fim")
    parser.add_argument("--user", default="carga", help="X-Dev-User dos pedidos")
    parser.add_argument("--work", type=Path, help="pasta dos logs; padrão: uma temporária")
    cfg = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    database_url = os.environ.get("CARGA_DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("defina CARGA_DATABASE_URL com um banco Postgres vazio e descartável")
    work = cfg.work or Path(tempfile.mkdtemp(prefix="carga-"))
    work.mkdir(parents=True, exist_ok=True)
    engine = create_engine(sqlalchemy_url(database_url))
    refuse_used(engine)
    env = child_env(database_url, work)
    cli(env, "db", "upgrade")
    cli(env, "mandates", "load-yaml", "--author", cfg.user)
    keys = [snapshot.issue_key for snapshot in load_snapshot_dir(REPO / "eval" / "seed")]

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    processes = {"api": launch(env, work / "api.log", "api", "--port", str(port))}
    try:
        for name in (f"worker-{n}" for n in range(1, cfg.workers + 1)):
            processes[name] = launch(env, work / f"{name}.log", "worker")
        wait_live(base, processes["api"])
        began = time.monotonic()
        answers = asyncio.run(request_all(base, cfg, keys))
        submit = time.monotonic() - began
        ids = [a.run_id for a in answers if isinstance(a, Accepted)]
        wait_final(engine, ids, processes, cfg.deadline)
        exited = [name for name, p in processes.items() if p.poll() is not None]
        stored = collect(engine, ids)
    finally:
        stop(processes)
        engine.dispose()
    report = Report(answers, submit, stored, read_logs(work), exited)
    for line in report.lines(cfg):
        print(line)
    print(f"logs: {work}")
    problems = report.problems()
    print(f"resultado: {'FALHOU: ' + '; '.join(problems) if problems else 'OK'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
