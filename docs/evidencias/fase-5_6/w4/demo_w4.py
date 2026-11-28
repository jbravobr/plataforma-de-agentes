"""Demo da W4 (fase 5.6) no navegador, com processos reais.

Banco Postgres próprio (criado e apagado aqui, no servidor de TEST_DATABASE_URL), plataforma
db upgrade e mandates load-yaml, API, worker e web (Vite) em modo dev, avaliador e geradores
fake, Jira snapshot e Confluence local. Nunca lê o .env nem o banco plataforma_atlassian. O
navegador (Chrome instalado, playwright-core) é dirigido por demo_w4.mjs, que precisa de
playwright-core instalado ao lado (npm install playwright-core nesta pasta).

Uso, na raiz do repo: uv run python <este arquivo> <pasta de trabalho> <pasta de saída>
Precisa de TEST_DATABASE_URL (servidor Postgres de dev) no ambiente; a senha fica fora do repo.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import yaml
from sqlalchemy import create_engine, text

from plataforma.db import sqlalchemy_url

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
work = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
out.mkdir(parents=True, exist_ok=True)
admin = create_engine(sqlalchemy_url(os.environ["TEST_DATABASE_URL"]), isolation_level="AUTOCOMMIT")
name = f"w4demo_{int(time.time())}"
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
db_url = admin.url.set(database=name).render_as_string(hide_password=False)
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
}
log = (out / "demo-output.txt").open("w", encoding="utf-8")


def say(line: str) -> None:
    print(line, flush=True)
    log.write(line + "\n")
    log.flush()


def cli(*args: str) -> None:
    result = subprocess.run(
        ["uv", "run", "plataforma", *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    say(f"$ plataforma {' '.join(args)}  -> rc={result.returncode}")
    say(result.stdout.strip())
    if result.returncode != 0:
        say(result.stderr.strip())
        raise SystemExit(result.returncode)


say(
    f"Demo da W4 (fase 5.6) no navegador: banco Postgres próprio {name}, plataforma db upgrade, "
    "mandates load-yaml, plataforma api + plataforma worker + vite dev, JIRA_ACCESS=snapshot "
    "com Confluence e Jira locais, avaliador e geradores fake (conteúdo de exemplo)."
)
ISSUES = {
    "PSR-980": {
        "summary": "Migrar banco de pedidos",
        "description": "O Postgres 12 sai de suporte, para que o time não fique sem patches. "
        "Depende da janela de manutenção do DBA.",
        "acceptance_criteria": "Dado o banco migrado, quando o pedido é gravado, então o p95 "
        "fica abaixo de 200 ms.",
    },
    "PSR-981": {
        "summary": "Migrar banco de pedidos",
        "description": "Migrar o banco.",
        "acceptance_criteria": "Funcionar bem.",
    },
}
(work / "issues").mkdir(exist_ok=True)
for key, fields in ISSUES.items():
    (work / "issues" / f"{key}.yaml").write_text(
        yaml.safe_dump(
            {
                "issue_key": key,
                "project": "PSR",
                "issue_type": "Story",
                "fields": fields,
                "fetched_at": "2026-11-27T12:00:00Z",
            },
            allow_unicode=True,
        ),
        "utf-8",
    )
say(f"issues no snapshot: {', '.join(ISSUES)} (PSR-980 pronta, PSR-981 não)")

cli("db", "upgrade")
cli("mandates", "load-yaml", "--author", "arquitetura")
cli("workflows", "check")

repo = Path.cwd()
logs = {n: (work / f"{n}.log").open("w", encoding="utf-8") for n in ("api", "worker", "vite")}
api = subprocess.Popen(
    ["uv", "run", "plataforma", "api", "--port", "8000"],
    env=env,
    stdout=logs["api"],
    stderr=subprocess.STDOUT,
)
worker = subprocess.Popen(
    ["uv", "run", "plataforma", "worker"], env=env, stdout=logs["worker"], stderr=subprocess.STDOUT
)
vite = subprocess.Popen(
    "npm run dev -- --port 5173 --strictPort",
    shell=True,
    cwd=repo / "web",
    env=env,
    stdout=logs["vite"],
    stderr=subprocess.STDOUT,
)
code = 1
try:
    for _ in range(120):
        try:
            api_up = httpx.get("http://127.0.0.1:8000/api/v1/health/live", timeout=1)
            web_up = httpx.get("http://localhost:5173/", timeout=1)
            if api_up.status_code == web_up.status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    say("API em :8000 e web em :5173 no ar")
    browser = subprocess.run(
        ["node", str(HERE / "demo_w4.mjs"), str(out), str(work)],
        cwd=HERE,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    for line in browser.stdout.splitlines():
        say(line)
    if browser.returncode != 0:
        say("demo_w4.mjs falhou:\n" + browser.stderr)
    code = browser.returncode
finally:
    # O uv do Chocolatey é um shim: terminar o shim deixa o processo filho vivo; mata a árvore.
    for process in (vite, worker, api):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        process.wait(10)
    time.sleep(1)
    alive = subprocess.run(
        ["netstat", "-ano"], capture_output=True, text=True, encoding="utf-8", errors="replace"
    ).stdout
    listening = [
        line
        for line in alive.splitlines()
        if "LISTEN" in line and (":8000 " in line or ":5173 " in line)
    ]
    say(f"processos encerrados; portas 8000 e 5173 ainda ouvindo: {len(listening)}")
    for handle in logs.values():
        handle.close()
    errors = [
        line
        for line in (work / "worker.log").read_text("utf-8").splitlines()
        if '"level": "ERROR"' in line or "Traceback" in line
    ]
    say(f"worker.log: {len(errors)} linha(s) de erro")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        left = connection.execute(
            text("SELECT count(*) FROM pg_database WHERE datname = :n"), {"n": name}
        ).scalar()
    say(f"banco {name} apagado (sobrou {left})")
sys.exit(code)
