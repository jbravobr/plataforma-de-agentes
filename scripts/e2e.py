import argparse
import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import yaml
from sqlalchemy import create_engine, text

from plataforma.db import sqlalchemy_url

CARD = {
    "issue_key": "PSR-980",
    "project": "PSR",
    "issue_type": "Story",
    "fields": {
        "summary": "Migrar banco de pedidos",
        "description": "O Postgres 12 sai de suporte, para que o time não fique sem patches. "
        "Depende da janela de manutenção do DBA.",
        "acceptance_criteria": "Dado o banco migrado, quando o pedido é gravado, então o p95 "
        "fica abaixo de 200 ms.",
    },
    "fetched_at": "2026-11-27T12:00:00Z",
}

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
repo = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(
    description="Sobe a plataforma num banco próprio de TEST_DATABASE_URL e roda web/e2e."
)
parser.add_argument("trabalho", type=Path, help="pasta dos logs, do snapshot e do Confluence local")
parser.add_argument("saida", type=Path, help="pasta onde os testes gravam os JSON de medida")
args, playwright_args = parser.parse_known_args()
work = args.trabalho.resolve()
out = args.saida.resolve()
work.mkdir(parents=True, exist_ok=True)
out.mkdir(parents=True, exist_ok=True)
admin = create_engine(sqlalchemy_url(os.environ["TEST_DATABASE_URL"]), isolation_level="AUTOCOMMIT")
name = f"e2e_{uuid.uuid4().hex[:12]}"
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
db_url = admin.url.set(database=name).render_as_string(hide_password=False)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


api_port, web_port = free_port(), free_port()
API = f"http://127.0.0.1:{api_port}"
WEB = f"http://127.0.0.1:{web_port}"
web = repo / "web"
dist = work / "dist"
env = {
    key: value
    for key, value in os.environ.items()
    if not key.startswith(("ATLASSIAN", "JIRA", "LLM", "ANTHROPIC", "PLATAFORMA", "DATABASE"))
} | {
    "DATABASE_URL": db_url,
    "PLATAFORMA_ENV": "local",
    "PLATAFORMA_AUTH_MODE": "dev",
    "JIRA_ACCESS": "snapshot",
    "PLATAFORMA_EVALUATOR": "fake",
    "PLATAFORMA_SNAPSHOT_DIR": str(work / "issues"),
    "PLATAFORMA_SNAPSHOT_WRITE_DIR": str(work / "jira-local"),
    "PLATAFORMA_CONFLUENCE_LOCAL_DIR": str(work / "confluence-local"),
    "PLATAFORMA_WORKER_POLL_SECONDS": "0.5",
    "PYTHONIOENCODING": "utf-8",
    "PLATAFORMA_API_URL": API,
    "E2E_WEB": WEB,
    "E2E_DIST": str(dist),
    "E2E_RESULTADOS": str(work / "test-results"),
    "E2E_SAIDA": str(out),
    "E2E_CARD": CARD["issue_key"],
}
(work / "issues").mkdir(exist_ok=True)
(work / "issues" / f"{CARD['issue_key']}.yaml").write_text(
    yaml.safe_dump(CARD, allow_unicode=True), "utf-8"
)


def run(*command: str, cwd: Path = repo) -> None:
    result = subprocess.run(
        list(command),
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    print(f"$ {' '.join(command)} -> rc={result.returncode}", flush=True)
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)


def kill(process: subprocess.Popen) -> None:
    # O uv do Chocolatey é um shim: terminar o shim deixa o processo filho vivo; mata a árvore.
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(10)


processes: list[subprocess.Popen] = []
code: int | None = None
try:
    run("uv", "run", "plataforma", "db", "upgrade")
    run("uv", "run", "plataforma", "mandates", "load-yaml", "--author", "arquitetura")
    run("node", "node_modules/typescript/bin/tsc", "-b", cwd=web)
    run(
        "node",
        "node_modules/vite/bin/vite.js",
        "build",
        "--outDir",
        str(dist),
        "--emptyOutDir",
        cwd=web,
    )
    logs = {n: (work / f"{n}.log").open("w", encoding="utf-8") for n in ("api", "worker", "web")}

    def start(command: list[str], log: str, cwd: Path = repo) -> subprocess.Popen:
        return subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=logs[log],
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )

    processes = [
        start(["uv", "run", "plataforma", "api", "--port", str(api_port)], "api"),
        start(["uv", "run", "plataforma", "worker"], "worker"),
        start(
            ["node", "node_modules/vite/bin/vite.js", "preview", "--outDir", str(dist)]
            + ["--host", "127.0.0.1", "--port", str(web_port), "--strictPort"],
            "web",
            web,
        ),
    ]

    def dead() -> list:
        return [process.args for process in processes if process.poll() is not None]

    for _ in range(120):
        if dead():
            raise SystemExit(
                f"processo saiu antes de ficar pronto: {dead()}; veja os logs em {work}"
            )
        try:
            ready = httpx.get(f"{API}/api/v1/health/ready", timeout=1).status_code == 200
            if ready and httpx.get(WEB, timeout=1).status_code == 200 and not dead():
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    else:
        raise SystemExit("a API ou a web não subiu em 60 s")
    print(f"API em {API} e web em {WEB}", flush=True)
    code = subprocess.run(
        ["node", "node_modules/@playwright/test/cli.js", "test", *playwright_args],
        cwd=web,
        env=env,
    ).returncode
    if dead():
        print(f"processo saiu durante os testes: {dead()}; veja os logs em {work}", flush=True)
        code = code or 1
finally:
    for process in reversed(processes):
        kill(process)
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    ran = "" if code is None else f"; rc={code}"
    print(f"banco {name} apagado{ran}", flush=True)
sys.exit(1 if code is None else code)
