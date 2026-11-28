"""Prova real da W3 (fase 5.6): o Builder no navegador até o PR e a issue no GitHub.

Processos reais (plataforma api, plataforma worker e vite dev) num banco Postgres próprio,
criado aqui no servidor de TEST_DATABASE_URL e apagado na fase `cleanup`. Modo local com o
assistente fake (PLATAFORMA_EVALUATOR=fake), Jira snapshot, e o GitHub de verdade: o repositório
e o branch base vêm de [builder] no config/platform.toml, o token de GITHUB_TOKEN no ambiente
deste processo (nunca de arquivo). Nunca lê o .env nem o banco plataforma_atlassian.

O navegador (Chrome instalado, playwright-core) é dirigido por demo_w3.mjs, copiado para
<pasta do navegador>, onde playwright-core está instalado.

Fases, para que um passo que falhe depois da aprovação não abra um segundo PR:
- drafts: cria o banco, aplica as migrações e faz os dois pedidos (o da demo e o da Skill que
  falta) até o rascunho, sem escrever nada no GitHub; grava os ids em <trabalho>/requests.json.
- approve: no mesmo banco, aprova os dois rascunhos, espera o PR e a issue e lê os dois de
  volta pela API do GitHub.
- cleanup: apaga o banco.

Uso, na raiz do repo:
  GITHUB_TOKEN=$(gh auth token) uv run python <este arquivo> <fase> <trabalho> <saída> <navegador>
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

from plataforma.config import load_platform_config
from plataforma.db import sqlalchemy_url

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
phase, work, out, browser_dir = sys.argv[1], *(Path(arg).resolve() for arg in sys.argv[2:5])
work.mkdir(parents=True, exist_ok=True)
out.mkdir(parents=True, exist_ok=True)
admin = create_engine(sqlalchemy_url(os.environ["TEST_DATABASE_URL"]), isolation_level="AUTOCOMMIT")
state = work / "db.txt"
token = os.environ.get("GITHUB_TOKEN", "")
builder = load_platform_config().builder
log = (out / "demo-output.txt").open("a", encoding="utf-8")


def say(line: str) -> None:
    assert not token or token not in line
    print(line, flush=True)
    log.write(line + "\n")
    log.flush()


if phase == "cleanup":
    name = state.read_text("utf-8").strip()
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        left = connection.execute(
            text("SELECT count(*) FROM pg_database WHERE datname = :n"), {"n": name}
        ).scalar()
    say(f"[cleanup] banco {name} apagado (sobrou {left})")
    sys.exit(0)

if not token:
    raise SystemExit("defina GITHUB_TOKEN no ambiente: GITHUB_TOKEN=$(gh auth token) ...")
if phase == "drafts":
    name = f"w3demo_{int(time.time())}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    state.write_text(name, "utf-8")
name = state.read_text("utf-8").strip()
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
(work / "issues").mkdir(exist_ok=True)
say(
    f"[{phase}] banco Postgres próprio {name}; plataforma api + worker + vite dev; assistente "
    f"fake; GitHub real em {builder.repo} sobre {builder.base_branch}; token só no ambiente"
)
if phase == "drafts":
    result = subprocess.run(
        ["uv", "run", "plataforma", "db", "upgrade"], env=env, capture_output=True, text=True
    )
    say(f"$ plataforma db upgrade -> rc={result.returncode}")
    if result.returncode:
        raise SystemExit(result.stderr)

logs = {
    n: (work / f"{phase}-{n}.log").open("w", encoding="utf-8") for n in ("api", "worker", "vite")
}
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
    cwd=Path.cwd() / "web",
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
    shutil.copy(HERE / "demo_w3.mjs", browser_dir / "demo_w3.mjs")
    browser = subprocess.run(
        ["node", str(browser_dir / "demo_w3.mjs"), phase, str(out), str(work)],
        cwd=browser_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    for line in browser.stdout.splitlines():
        say(line)
    if browser.returncode != 0:
        say("demo_w3.mjs falhou:\n" + browser.stderr)
    code = browser.returncode
finally:
    # O uv do Chocolatey é um shim: terminar o shim deixa o processo filho vivo; mata a árvore.
    for process in (vite, worker, api):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        process.wait(10)
    for handle in logs.values():
        handle.close()
    leaked = sum(
        (work / f"{phase}-{n}.log").read_text("utf-8").count(token) for n in ("api", "worker")
    )
    errors = [
        line
        for line in (work / f"{phase}-worker.log").read_text("utf-8").splitlines()
        if '"level": "ERROR"' in line or "Traceback" in line
    ]
    say(f"processos encerrados; worker.log com {len(errors)} linha(s) de erro")
    say(f"o token aparece {leaked} vez(es) nos logs da API e do worker")

if phase == "approve" and code == 0:
    opened = json.loads((work / "opened.json").read_text("utf-8"))
    github = httpx.Client(
        base_url=f"https://api.github.com/repos/{builder.repo}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "plataforma-de-agentes",
        },
        timeout=30,
    )
    pull = github.get(f"/pulls/{opened['pull_request']}").json()
    changed = github.get(f"/pulls/{opened['pull_request']}/files").json()
    files = [item["filename"] for item in changed]
    say(
        f"GitHub, PR #{pull['number']}: {pull['html_url']}; estado {pull['state']}, merged "
        f"{pull['merged']}; {pull['head']['ref']} -> {pull['base']['ref']}; arquivos {files}; "
        f"título {pull['title']!r}"
    )
    issue = github.get(f"/issues/{opened['issue']}").json()
    say(
        f"GitHub, issue #{issue['number']}: {issue['html_url']}; estado {issue['state']}; "
        f"título {issue['title']!r}"
    )
sys.exit(code)
