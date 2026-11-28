"""Demo local da G3 com processos reais: banco Postgres novo, db upgrade, mandates load-yaml,
gate dos três gabaritos pela CLI, API e worker (`--once`) de verdade, e os três agentes
pedidos, aprovados e publicados no Confluence local.

Uso (na raiz do repo): uv run python <este arquivo> <pasta de trabalho>
Precisa de TEST_DATABASE_URL (servidor Postgres de dev) no ambiente."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import yaml
from sqlalchemy import create_engine, text

from plataforma.confluence.local import ConfluenceLocal
from plataforma.confluence.storage import paragraphs
from plataforma.db import sqlalchemy_url
from plataforma.generation.comments import LocalComments

work = Path(sys.argv[1]).resolve()
work.mkdir(parents=True, exist_ok=True)
admin_url = os.environ["TEST_DATABASE_URL"]
admin = create_engine(sqlalchemy_url(admin_url), isolation_level="AUTOCOMMIT")
name = f"g3demo_{int(time.time())}"
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
db_url = admin.url.set(database=name).render_as_string(hide_password=False)
env = os.environ | {
    "DATABASE_URL": db_url,
    "PLATAFORMA_ENV": "local",
    "PLATAFORMA_AUTH_MODE": "dev",
    "JIRA_ACCESS": "snapshot",
    "PLATAFORMA_EVALUATOR": "fake",
    "PLATAFORMA_SNAPSHOT_DIR": str(work / "issues"),
    "PLATAFORMA_SNAPSHOT_WRITE_DIR": str(work / "jira-local"),
    "PLATAFORMA_CONFLUENCE_LOCAL_DIR": str(work / "confluence-local"),
    "PLATAFORMA_RUN_LEASE_SECONDS": "30",
}
log = (work / "demo.log").open("w", encoding="utf-8")


def say(line: str) -> None:
    print(line)
    log.write(line + "\n")
    log.flush()


def cli(*args: str) -> str:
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
    return result.stdout


confluence = ConfluenceLocal(work / "confluence-local")
linked = confluence.create(
    "ARQ",
    None,
    "Visão do sistema de pedidos",
    paragraphs(
        "Pedidos roda em produção na AWS, região sa-east-1.\nRisco: o backup do banco é diário."
    ),
)
(work / "issues").mkdir(exist_ok=True)
(work / "issues" / "PSR-960.yaml").write_text(
    yaml.safe_dump(
        {
            "issue_key": "PSR-960",
            "project": "PSR",
            "issue_type": "Story",
            "fields": {
                "summary": "Migrar banco de pedidos",
                "description": f"O Postgres 12 sai de suporte em 2026. Ver {linked.url}.",
            },
            "fetched_at": "2026-11-27T12:00:00Z",
        },
        allow_unicode=True,
    ),
    "utf-8",
)

cli("db", "upgrade")
cli("mandates", "load-yaml", "--author", "arquitetura")
for agent in ("architecture_diagrams", "adr_writer", "dr_planner"):
    cli("gabarito", "import", f"eval/seed/{agent}.yaml", "--author", "arquitetura")
    cli("gabarito", "run", "--suite", f"{agent}-smoke", "--fake")

api = subprocess.Popen(
    ["uv", "run", "plataforma", "api", "--port", "8765"],
    env=env,
    stdout=(work / "api.log").open("w"),
    stderr=subprocess.STDOUT,
)
base = "http://127.0.0.1:8765/api/v1"
ANA, BIA = {"X-Dev-User": "ana"}, {"X-Dev-User": "bia"}
try:
    for _ in range(60):
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.5)
    with httpx.Client(base_url=base, timeout=60) as http:

        def worker() -> None:
            started = time.monotonic()
            result = subprocess.run(
                ["uv", "run", "plataforma", "worker", "--once"],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            say(f"worker --once rc={result.returncode} em {time.monotonic() - started:.1f}s")

        requests = {
            "architecture_diagrams": {
                "issue_key": "PSR-960",
                "options": {
                    "diagram_kinds": [
                        "infra_cloud",
                        "infra_onprem",
                        "c4_context",
                        "c4_container",
                        "workflow",
                        "sequence",
                    ]
                },
            },
            "adr_writer": {"issue_key": "PSR-960"},
            "dr_planner": {"issue_key": "PSR-960"},
        }
        proposals = {}
        for agent, given in requests.items():
            response = http.post(
                f"/agents/{agent}/runs",
                json={"input": given, "idempotency_key": f"demo-{agent}"},
                headers=ANA,
            )
            say(f"POST /agents/{agent}/runs -> {response.status_code} {response.json()}")
            proposals[agent] = response.json()["run_id"]
        worker()
        for agent, run_id in list(proposals.items()):
            run = http.get(f"/runs/{run_id}", headers=ANA).json()
            proposal = http.get(f"/proposals/{run['proposal_id']}", headers=ANA).json()
            say(
                f"{agent}: run {run['status']} ({run['model_alias']}, {run['prompt_version']}); "
                f"proposta {proposal['kind']} {proposal['status']}: "
                f"{proposal['payload']['title']}; "
                f"anexos {[a['name'] for a in proposal['attachments']]}; "
                f"achados {[(f['mandate_id'], f['status']) for f in proposal['findings']]}"
            )
            sizes = {
                a["name"]: len(a["content"])
                for a in proposal["attachments"]
                if a["name"].endswith(".svg")
            }
            say(f"  SVG (bytes): {sizes}")
            approved = http.post(
                f"/proposals/{proposal['id']}/approve",
                json={"payload_hash": proposal["payload_hash"]},
                headers=BIA,
            )
            say(f"  aprovar -> {approved.status_code} {approved.json()['status']}")
            proposals[agent] = proposal
        worker()
        comments = LocalComments(work / "jira-local" / "comments").comments("PSR-960")
        for agent, proposal in proposals.items():
            done = http.get(f"/proposals/{proposal['id']}", headers=ANA).json()
            page = confluence.find_artifact("426096", proposal["payload"]["artifact_id"], "")
            files = sorted(
                p.name for p in (work / "confluence-local" / "attachments" / page.id).iterdir()
            )
            say(
                f"{agent}: proposta {done['status']}, página {done['page_url']} "
                f"v{page.version}, anexos no disco {files}"
            )
        say(f"comentários na PSR-960: {len(comments)}")
        for comment in comments:
            say("  " + comment["text"].replace("\n", " | "))
        (work / "proposals.json").write_text(
            json.dumps(proposals, ensure_ascii=False, indent=2), "utf-8"
        )
finally:
    api.terminate()
    api.wait(10)
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    say(f"banco {name} apagado")
