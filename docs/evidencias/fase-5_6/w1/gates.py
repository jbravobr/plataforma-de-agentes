"""Gates das 5 suites de agente num banco Postgres novo, pela CLI, e o resultado em JSON para
comparar o código de antes e o de depois da reescrita dos agentes.

Uso (na raiz do checkout a medir): uv run python <este arquivo> <saída.json>
Precisa de TEST_DATABASE_URL (servidor Postgres de dev) no ambiente. O banco criado é
apagado no fim."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, text

from plataforma.db import sqlalchemy_url

AGENTS = (
    "solution_architect",
    "definition_of_ready",
    "architecture_diagrams",
    "adr_writer",
    "dr_planner",
)
out = Path(sys.argv[1]).resolve()
admin = create_engine(
    sqlalchemy_url(os.environ["TEST_DATABASE_URL"]), isolation_level="AUTOCOMMIT"
)
name = f"w1gates_{int(time.time() * 1000)}"
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
db_url = admin.url.set(database=name).render_as_string(hide_password=False)
env = os.environ | {"DATABASE_URL": db_url, "PLATAFORMA_EVALUATOR": "fake"}


def cli(*args: str) -> str:
    result = subprocess.run(
        ["uv", "run", "plataforma", *args], env=env, capture_output=True, text=True,
        encoding="utf-8",
    )
    if result.returncode not in (0, 1):
        raise SystemExit(f"plataforma {' '.join(args)}: rc={result.returncode}\n{result.stderr}")
    return result.stdout


try:
    cli("db", "upgrade")
    cli("mandates", "load-yaml", "--author", "arquitetura")
    reports = {}
    for agent in AGENTS:
        cli("gabarito", "import", f"eval/seed/{agent}.yaml", "--author", "arquitetura")
        reports[agent] = cli("gabarito", "run", "--suite", f"{agent}-smoke", "--fake")
    engine = create_engine(sqlalchemy_url(db_url))
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT suite_id, model_alias, prompt_version, mandate_versions, results, metrics"
                " FROM eval_runs ORDER BY suite_id"
            )
        ).mappings().all()
    engine.dispose()
    suites = {}
    for row in rows:
        results = row["results"] if isinstance(row["results"], list) else json.loads(row["results"])
        metrics = row["metrics"] if isinstance(row["metrics"], dict) else json.loads(row["metrics"])
        versions = row["mandate_versions"]
        suites[row["suite_id"]] = {
            "model_alias": row["model_alias"],
            "prompt_version": row["prompt_version"],
            "mandate_versions": versions if isinstance(versions, dict) else json.loads(versions),
            "gate": metrics["gate"],
            "suite": metrics["suite"],
            "by_mandate": metrics["by_mandate"],
            "results": sorted(results, key=lambda r: (r["case_id"], r["mandate_id"])),
        }
    out.write_text(json.dumps(suites, indent=2, ensure_ascii=False, sort_keys=True), "utf-8")
    for agent in AGENTS:
        gate = suites[f"{agent}-smoke"]["gate"]
        print(f"{agent}-smoke: gate {'PASSOU' if gate['passed'] else 'FALHOU'}")
finally:
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
