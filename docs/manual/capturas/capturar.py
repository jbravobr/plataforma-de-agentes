"""Captura as telas do manual do usuário com processos reais e dados de exemplo.

Sobe API, worker e web (Vite) em modo dev, com PLATAFORMA_ENV=local, JIRA_ACCESS=snapshot,
avaliador, proponente, geradores e assistente do Builder fake, Confluence e Jira locais em
arquivos e um GitHub falso em http://127.0.0.1:8765 (o de tests/fake_github.py). O banco é o
Postgres `pd_manual`, criado no servidor de TEST_DATABASE_URL e apagado no fim. Nunca lê o .env,
o banco plataforma_atlassian nem fala com Jira, Confluence ou GitHub reais. O navegador (Chrome
instalado, playwright-core) é dirigido por capturar.mjs, copiado para a pasta do navegador.

Uso, na raiz do repositório:

    uv run python docs/manual/capturas/capturar.py tudo <trabalho> <navegador> [seção ...]

`tudo` prepara o banco e os dados, sobe os processos, captura as seções (todas, sem nome), para
os processos e apaga o banco. Para recapturar só uma parte sem refazer tudo:

    capturar.py subir <trabalho>              prepara e deixa os processos no ar até ser morto
    capturar.py telas <trabalho> <navegador> [seção ...]
    capturar.py apagar                        apaga o banco pd_manual

TEST_DATABASE_URL aponta para o servidor Postgres de dev; a senha fica fora do repositório.
<navegador> é uma pasta com playwright-core instalado (npm install playwright-core). As telas
saem em docs/manual/imagens/.
"""

import argparse
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml
from sqlalchemy import create_engine, text

from plataforma.db import sqlalchemy_url

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
IMAGES = HERE.parent / "imagens"
DATABASE = "pd_manual"
GITHUB_PORT = 8765
GITHUB_TOKEN = "token-de-teste"
"""O token que o GitHub falso aceita. Não é segredo: só vale no processo de tests/fake_github.py."""
WEB = "http://localhost:5173"
API = "http://127.0.0.1:8000"

sys.stdout.reconfigure(encoding="utf-8")


def admin():
    return create_engine(
        sqlalchemy_url(os.environ["TEST_DATABASE_URL"]), isolation_level="AUTOCOMMIT"
    )


def database_url() -> str:
    return admin().url.set(database=DATABASE).render_as_string(hide_password=False)


def environment(work: Path) -> dict[str, str]:
    """O ambiente dos processos: sem nenhuma variável de Atlassian, LLM ou banco de fora."""
    blocked = ("ATLASSIAN", "JIRA", "LLM", "ANTHROPIC", "PLATAFORMA", "DATABASE", "GITHUB")
    return {key: value for key, value in os.environ.items() if not key.startswith(blocked)} | {
        "DATABASE_URL": database_url(),
        "PLATAFORMA_ENV": "local",
        "PLATAFORMA_AUTH_MODE": "dev",
        "JIRA_ACCESS": "snapshot",
        "PLATAFORMA_EVALUATOR": "fake",
        "PLATAFORMA_SNAPSHOT_DIR": str(work / "issues"),
        "PLATAFORMA_SNAPSHOT_WRITE_DIR": str(work / "jira-local"),
        "PLATAFORMA_CONFLUENCE_LOCAL_DIR": str(work / "confluence-local"),
        "PLATAFORMA_WORKER_POLL_SECONDS": "0.5",
        "GITHUB_TOKEN": GITHUB_TOKEN,
        "MANUAL_TRABALHO": str(work),
        "MANUAL_CAPTURAR": str(Path(__file__).resolve()),
        "MANUAL_REPO": str(REPO),
        "VITE_OIDC_CLIENT_ID": "plataforma-web-exemplo",
        "PYTHONIOENCODING": "utf-8",
    }


def cli(env: dict[str, str], *args: str) -> None:
    result = subprocess.run(
        ["uv", "run", "plataforma", *args],
        env=env,
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    print(f"$ plataforma {' '.join(args)} -> {result.returncode}: {result.stdout.strip()}")
    if result.returncode != 0:
        raise SystemExit(result.stderr)


# -- dados de exemplo ----------------------------------------------------------------------

ISSUES = {
    "PSR-700": {
        "summary": "Gerar o relatório de vendas em lote noturno",
        "description": "O relatório de vendas leva 40 minutos para gerar durante o expediente. "
        "Queremos gerar em lote noturno para que o time comercial tenha os números às 8h.",
        "acceptance_criteria": "O relatório deve funcionar bem e ser rápido.",
    },
    "PSR-701": {
        "summary": "Trocar a fila de e-mails pelo serviço gerenciado",
        "description": "A fila atual de e-mails cai toda segunda-feira e atrasa as notificações "
        "de pedido em até duas horas. Trocar pela fila gerenciada da nuvem.",
        "acceptance_criteria": "- A fila processa 10 mil mensagens por hora sem perda.\n"
        "- O alerta dispara se uma mensagem esperar mais de 5 minutos.",
    },
    "PSR-702": {
        "summary": "Precisamos migrar o banco.",
        "description": "Precisamos migrar o banco.",
        "acceptance_criteria": None,
    },
    "PSR-720": {
        "summary": "Migrar banco de pedidos",
        "description": "O Postgres 12 sai de suporte, para que o time não fique sem patches. "
        "Depende da janela de manutenção do DBA.",
        "acceptance_criteria": "Dado o banco migrado, quando o pedido é gravado, então o p95 "
        "fica abaixo de 200 ms.",
    },
    "PSR-721": {
        "summary": "Migrar banco de pedidos",
        "description": "Migrar o banco.",
        "acceptance_criteria": "Funcionar bem.",
    },
    "PSR-730": {
        "summary": "Revisar o limite de conexões do banco de estoque",
        "description": "O banco de estoque recusa conexões no pico de sexta.",
        "acceptance_criteria": "Funcionar bem no pico.",
    },
    "PSR-740": {
        "summary": "Publicar o catálogo de produtos em cache",
        "description": "O catálogo leva 3 segundos para abrir, para que a busca fique mais "
        "rápida vamos usar cache.",
        "acceptance_criteria": "A página do catálogo abre em menos de 1 segundo no p95.",
    },
}
ROVO = [
    {
        "id": "ROVO-API-001",
        "confluence_url": "https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/9001/Revisao+de+APIs",
        "page_title": "Revisão de APIs",
        "prompt": "Verifique se a issue informa a versão da API que muda e se a mudança quebra "
        "clientes existentes.",
        "captured_at": "2026-11-20T14:00:00Z",
    },
    {
        "id": "ROVO-SEG-001",
        "confluence_url": "https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/9002/Seguranca",
        "page_title": "Checklist de segurança",
        "prompt": "Confira se a issue diz que dado pessoal ela lê ou grava.",
        "captured_at": "2026-11-20T14:05:00Z",
    },
]


def prepare(work: Path) -> None:
    """Cria o banco pd_manual do zero e grava as issues, a página do Confluence local, as regras
    do catálogo e o gabarito da semente."""
    from plataforma.confluence.local import ConfluenceLocal
    from plataforma.confluence.storage import paragraphs

    drop()
    if work.exists():
        shutil.rmtree(work)
    (work / "issues").mkdir(parents=True)
    with admin().connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{DATABASE}"'))
    page = ConfluenceLocal(work / "confluence-local").create(
        "ARQ",
        None,
        "Visão do sistema de pedidos",
        paragraphs(
            "Pedidos roda na AWS, região sa-east-1, com Postgres 12 em produção.\n"
            "Risco: o backup do banco é diário."
        ),
    )
    issues = ISSUES | {
        "PSR-710": {
            "summary": "Migrar o banco de pedidos para o Postgres 16",
            "description": "O Postgres 12 sai de suporte em 2026 e precisamos de uma decisão "
            f"de arquitetura sobre a migração. Ver {page.url}.",
            "acceptance_criteria": "Dado o banco migrado, quando o pedido é gravado, então o "
            "p95 fica abaixo de 200 ms.",
        },
    }
    issues["PSR-720"] = {
        **issues["PSR-720"],
        "description": f"{issues['PSR-720']['description']} Ver {page.url}.",
    }
    for key, fields in issues.items():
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
    (work / "rovo.yaml").write_text(yaml.safe_dump(ROVO, allow_unicode=True), "utf-8")
    print(f"issues: {', '.join(sorted(issues))}; página {page.id} ligada a PSR-710 e PSR-720")
    env = environment(work)
    cli(env, "db", "upgrade")
    cli(env, "mandates", "load-yaml", "--author", "arquitetura")
    cli(env, "gabarito", "import", "eval/seed/solution_architect.yaml", "--author", "arquitetura")


def drop() -> None:
    with admin().connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
        left = connection.execute(
            text("SELECT count(*) FROM pg_database WHERE datname = :n"), {"n": DATABASE}
        ).scalar()
    print(f"banco {DATABASE} apagado (sobrou {left})")


# -- GitHub falso ----------------------------------------------------------------------------


def github_server() -> None:
    """O repositório de [builder] em memória, com os TOML de agents/ e workflows/ no branch
    base, atrás de um servidor HTTP local que API e worker compartilham."""
    sys.path.insert(0, str(REPO / "tests"))
    import fake_github

    from plataforma.config import load_platform_config

    builder = load_platform_config().builder
    fake_github.REPO = builder.repo
    fake_github.PREFIX = f"/repos/{builder.repo}"
    fake_github.BASE = builder.base_branch
    fake = fake_github.FakeGitHub.seeded(REPO)
    lock = threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self) -> None:
            length = int(self.headers.get("content-length") or 0)
            request = httpx.Request(
                self.command,
                f"https://api.github.com{self.path}",
                headers=dict(self.headers),
                content=self.rfile.read(length) if length else b"",
            )
            with lock:
                response = fake.handle(request)
            body = response.content
            self.send_response(response.status_code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PATCH = _answer

        def log_message(self, *_args) -> None:
            pass

    print(f"GitHub falso de {builder.repo} sobre {builder.base_branch} em :{GITHUB_PORT}")
    http.server.ThreadingHTTPServer(("127.0.0.1", GITHUB_PORT), Handler).serve_forever()


class ToFakeGitHub(httpx.BaseTransport):
    """Manda para o GitHub falso local o que o cliente do Builder pede a api.github.com."""

    def __init__(self) -> None:
        self._inner = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url.copy_with(scheme="http", host="127.0.0.1", port=GITHUB_PORT)
        return self._inner.handle_request(
            httpx.Request(request.method, url, headers=request.headers, content=request.read())
        )


def api_process() -> None:
    import uvicorn

    from plataforma.api.app import create_app
    from plataforma.logs import configure_logging
    from plataforma.settings import load_settings

    app = create_app(load_settings(os.environ), env=os.environ, github_transport=ToFakeGitHub())
    configure_logging()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_config=None, access_log=False)


def worker_process() -> None:
    from plataforma.config import load_platform_config
    from plataforma.logs import configure_logging
    from plataforma.runtime import open_worker
    from plataforma.settings import load_settings

    settings = load_settings(os.environ)
    configure_logging()
    with open_worker(
        settings, load_platform_config(), os.environ, github_transport=ToFakeGitHub()
    ) as running:
        running.run_forever(threading.Event(), settings.worker_poll_seconds)


# -- ajustes de estado que a tela não faz (chamados por capturar.mjs) ------------------------


def engine():
    return create_engine(sqlalchemy_url(os.environ["DATABASE_URL"]))


def connection(subject: str, kind: str) -> None:
    """A conexão com o Jira de `subject` como a tela a mostraria depois do OAuth: `completa`
    (leitura, escrita e publicação), `leitura` (só leitura) ou `nenhuma`. Dado de exemplo: o
    modo snapshot não usa a conexão."""
    from plataforma.jira.oauth import PUBLISH_SCOPES, READ_SCOPE

    scopes = {
        "completa": sorted({READ_SCOPE, *PUBLISH_SCOPES, "offline_access"}),
        "leitura": [READ_SCOPE, "offline_access"],
    }
    with engine().begin() as db:
        user = db.execute(text("SELECT id FROM users WHERE subject = :s"), {"s": subject}).scalar()
        db.execute(text("DELETE FROM jira_connections WHERE user_id = :u"), {"u": user})
        if kind == "nenhuma":
            return
        db.execute(
            text(
                "INSERT INTO jira_connections (user_id, account_id, cloud_id, "
                "refresh_token_cipher, access_token_expires_at, status, scopes, updated_at) "
                "VALUES (:u, :account, :cloud, 'exemplo', NULL, 'connected', "
                "CAST(:scopes AS json), :now)"
            ),
            {
                "u": user,
                "account": f"557058:exemplo-{subject}",
                "cloud": "11111111-2222-3333-4444-exemplo00001",
                "scopes": json.dumps(scopes[kind]),
                "now": datetime.now(UTC),
            },
        )
    print(f"conexão de {subject}: {kind}")


def spend(agent: str) -> None:
    """Gasto de exemplo que passa do teto diário do agente: 5 milhões de tokens de entrada no
    alias com preço, hoje (UTC)."""
    with engine().begin() as db:
        db.execute(
            text(
                "INSERT INTO llm_usage (budget_key, model_alias, input_tokens, output_tokens, "
                "reserved_usd, created_at) VALUES (:k, 'avaliacao-padrao', 5000000, 0, 0, :now)"
            ),
            {"k": agent, "now": datetime.now(UTC)},
        )
    print(f"gasto de exemplo de {agent} gravado")


def expire(issue_key: str) -> None:
    """Põe os runs e as propostas de `issue_key` 100 dias no passado e roda a varredura de
    retenção de hoje, como o worker faria no dia em que o prazo vence."""
    from plataforma.config import load_platform_config
    from plataforma.retention import Retention

    old = datetime.now(UTC) - timedelta(days=100)
    with engine().begin() as db:
        runs = db.execute(
            text(
                "UPDATE runs SET created_at = :old, finished_at = :old "
                "WHERE issue_key = :k AND finished_at IS NOT NULL RETURNING id"
            ),
            {"old": old, "k": issue_key},
        ).all()
        proposals = db.execute(
            text("UPDATE proposals SET created_at = :old WHERE issue_key = :k RETURNING id"),
            {"old": old, "k": issue_key},
        ).all()
        db.execute(text("DELETE FROM retention_sweeps"))
    report = Retention(engine(), load_platform_config().retention, lambda: datetime.now(UTC))
    swept = report.sweep(datetime.now(UTC))
    print(f"{issue_key}: {len(runs)} run(s) e {len(proposals)} proposta(s) no passado; {swept}")


# -- processos -----------------------------------------------------------------------------


def start(work: Path) -> list[subprocess.Popen]:
    env = environment(work)
    logs = work / "logs"
    logs.mkdir(exist_ok=True)

    def spawn(name: str, command, **options) -> subprocess.Popen:
        handle = (logs / f"{name}.log").open("w", encoding="utf-8")
        output = {"stdout": handle, "stderr": subprocess.STDOUT}
        return subprocess.Popen(command, env=env, **output, **options)

    me = ["uv", "run", "python", str(Path(__file__).resolve())]
    processes = [
        spawn("github", [*me, "_github"], cwd=REPO),
        spawn("api", [*me, "_api"], cwd=REPO),
        spawn("worker", [*me, "_worker"], cwd=REPO),
        spawn("vite", "npm run dev -- --port 5173 --strictPort", cwd=REPO / "web", shell=True),
    ]
    for _ in range(240):
        try:
            api_up = httpx.get(f"{API}/api/v1/health/live", timeout=1).status_code == 200
            if api_up and httpx.get(f"{WEB}/", timeout=1).status_code == 200:
                print("API em :8000 e web em :5173 no ar")
                return processes
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    stop(processes)
    raise SystemExit(f"os processos não subiram; veja {logs}")


def stop(processes: list[subprocess.Popen]) -> None:
    # O uv do Chocolatey é um shim: terminar o shim deixa o filho vivo, então mata a árvore.
    for process in reversed(processes):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        process.wait(10)
    print("processos encerrados")


def shots(work: Path, browser: Path, sections: list[str]) -> int:
    IMAGES.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "capturar.mjs", browser / "capturar.mjs")
    result = subprocess.run(
        ["node", str(browser / "capturar.mjs"), str(IMAGES), str(work), *sections],
        cwd=browser,
        env=environment(work),
    )
    return result.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    everything = commands.add_parser("tudo")
    up = commands.add_parser("subir")
    only = commands.add_parser("telas")
    for command in (everything, up, only):
        command.add_argument("trabalho", type=Path)
    for command in (everything, only):
        command.add_argument("navegador", type=Path)
        command.add_argument("secoes", nargs="*")
    commands.add_parser("apagar")
    commands.add_parser("_github")
    commands.add_parser("_api")
    commands.add_parser("_worker")
    state = commands.add_parser("_conexao")
    state.add_argument("subject")
    state.add_argument("kind", choices=("completa", "leitura", "nenhuma"))
    budget = commands.add_parser("_orcamento")
    budget.add_argument("agent")
    retention = commands.add_parser("_retencao")
    retention.add_argument("issue_key")
    args = parser.parse_args()

    match args.command:
        case "tudo":
            work = args.trabalho.resolve()
            prepare(work)
            processes = start(work)
            try:
                code = shots(work, args.navegador.resolve(), args.secoes)
            finally:
                stop(processes)
                drop()
            sys.exit(code)
        case "subir":
            work = args.trabalho.resolve()
            prepare(work)
            processes = start(work)
            try:
                while all(process.poll() is None for process in processes):
                    time.sleep(1)
            finally:
                stop(processes)
        case "telas":
            sys.exit(shots(args.trabalho.resolve(), args.navegador.resolve(), args.secoes))
        case "apagar":
            drop()
        case "_github":
            github_server()
        case "_api":
            api_process()
        case "_worker":
            worker_process()
        case "_conexao":
            connection(args.subject, args.kind)
        case "_orcamento":
            spend(args.agent)
        case "_retencao":
            expire(args.issue_key)


if __name__ == "__main__":
    main()
