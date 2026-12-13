"""`GET /metrics`: texto do Prometheus calculado do banco a cada leitura, protegido por token,
com as séries de run (inclusive geração, workflow e Builder), fila, duração, erros, tokens e
custo do dia, orçamento, propostas por tipo, conexões do Jira e pedidos ao Builder por status."""

from datetime import timedelta
from uuid import uuid4

import pytest
from builders import user_id
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_page_proposals import waiting as page_waiting
from test_run_queue import LEASE, Clock
from test_workflow_run import Lab, step, workflow
from workers import CONFIG, worker_settings

from plataforma.api.app import create_app
from plataforma.budget import BUILDER, Budget, usage_row
from plataforma.builder.store import BuilderRequestRow
from plataforma.config import BudgetConfig, Price
from plataforma.db import make_engine
from plataforma.evaluation.ports import Usage
from plataforma.jira.connection import JiraConnectionRow
from plataforma.metrics import SERIES, Sample, collect, quantile, render
from plataforma.proposals.repository import Proposals
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, Failed, GenerationInput, Succeeded

TOKEN = "segredo-do-coletor"
PRICES = {"avaliacao-padrao": Price(input=5.0, output=25.0)}


def test_render_writes_help_type_and_escaped_labels_for_every_series():
    text = render(
        [
            Sample(name="plataforma_queue_depth", value=3),
            Sample(name="plataforma_runs", labels={"agent": 'a"b\\c', "kind": "x"}, value=1),
        ]
    )

    lines = text.splitlines()
    assert lines.count("# TYPE plataforma_runs gauge") == 1
    assert len([line for line in lines if line.startswith("# HELP ")]) == len(SERIES)
    assert 'plataforma_runs{agent="a\\"b\\\\c",kind="x"} 1.0' in lines
    assert "plataforma_queue_depth 3.0" in lines
    assert text.endswith("\n")


def test_quantile_is_the_nearest_rank():
    values = sorted(float(value) for value in range(1, 21))
    assert (quantile(values, 0.5), quantile(values, 0.95)) == (10.0, 19.0)
    assert quantile([7.0], 0.95) == 7.0


def lines_of(samples: list[Sample]) -> set[str]:
    return set(render(samples).splitlines())


@pytest.mark.postgres
def test_collect_reads_every_series_from_the_database(db_url, tmp_path):
    flow = workflow("avaliacoes", step("dor", "definition_of_ready"))
    lab = Lab(db_url, tmp_path, {"avaliacoes": flow})
    lab.start("avaliacoes")
    engine = lab.engine
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)
    ana, bia = lab.ana, user_id(engine, "bia")
    proposals = Proposals(engine, queue, clock=clock, ttl=LEASE * 1000)
    page_waiting(queue, proposals, ana)
    queue.enqueue(ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-1"), "q1")
    claimed = queue.claim()
    assert queue.finish(claimed, Failed(error_code="llm_error"))
    clock.advance(timedelta(seconds=30))
    queue.enqueue(ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-2"), "q2")
    clock.advance(timedelta(minutes=2))
    queue.enqueue(ana, GenerationInput(agent_id="adr_writer", issue_key="PSR-3"), "q3")
    with Session(engine) as session, session.begin():
        usage = Usage(input_tokens=1_000_000, output_tokens=40_000)
        session.add(usage_row("solution_architect", "avaliacao-padrao", usage, clock.now))
        session.add(usage_row(BUILDER, "avaliacao-padrao", usage, clock.now))
        informed = Usage(input_tokens=1_000, output_tokens=0, cost_usd=0.5)
        session.add(usage_row("solution_architect", "avaliacao-padrao", informed, clock.now))
        session.add(
            usage_row("adr_writer", "avaliacao-padrao", usage, clock.now - timedelta(days=1))
        )
        for status in ("draft", "draft", "opened"):
            session.add(
                BuilderRequestRow(
                    id=uuid4(),
                    requested_by=bia,
                    status=status,
                    messages=[],
                    created_at=clock.now,
                    updated_at=clock.now,
                )
            )
        session.add(
            JiraConnectionRow(
                user_id=bia,
                cloud_id="c",
                refresh_token_cipher="x",
                status="needs_reconnect",
                updated_at=clock.now,
            )
        )
    limits = BudgetConfig(daily_usd={"solution_architect": 20.0, BUILDER: 5.0})
    budget = Budget(engine, limits, PRICES, clock)

    found = lines_of(collect(engine, budget, clock.now))
    lab.engine.dispose()

    assert {
        'plataforma_runs{agent="avaliacoes",kind="workflow",status="succeeded"} 1.0',
        'plataforma_runs{agent="definition_of_ready",kind="agent_run",status="succeeded"} 1.0',
        'plataforma_runs{agent="solution_architect",kind="agent_run",status="failed"} 1.0',
        'plataforma_runs{agent="solution_architect",kind="agent_run",status="queued"} 1.0',
        'plataforma_runs{agent="adr_writer",kind="generation",status="queued"} 1.0',
        'plataforma_runs{agent="gerador_teste",kind="generation",status="waiting"} 1.0',
        "plataforma_queue_depth 2.0",
        "plataforma_queue_oldest_seconds 120.0",
        'plataforma_run_errors_total{agent="solution_architect",kind="agent_run",'
        'error_code="llm_error"} 1.0',
        'plataforma_llm_tokens{agent="solution_architect",model="avaliacao-padrao",'
        'direction="input"} 1001000.0',
        'plataforma_llm_tokens{agent="builder",model="avaliacao-padrao",'
        'direction="output"} 40000.0',
        'plataforma_llm_cost_usd{agent="solution_architect"} 6.5',
        'plataforma_llm_cost_usd{agent="builder"} 6.0',
        'plataforma_budget_limit_usd{agent="builder"} 5.0',
        "plataforma_budget_provisional 1.0",
        'plataforma_proposals{kind="page_publish",status="pending"} 1.0',
        'plataforma_jira_connections{status="needs_reconnect"} 1.0',
        'plataforma_builder_requests{status="draft"} 2.0',
        'plataforma_builder_requests{status="opened"} 1.0',
    } <= found
    assert not any('agent="adr_writer"' in line for line in found if "llm_" in line)
    durations = [line for line in found if line.startswith("plataforma_run_duration_seconds{")]
    assert any('agent="avaliacoes",kind="workflow",quantile="0.95"' in line for line in durations)


@pytest.mark.postgres
def test_duration_errors_and_reaped_leases_only_count_the_last_24_hours(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)
    ana = user_id(engine, "ana")
    for index, seconds in enumerate((10, 30)):
        queue.enqueue(
            ana,
            AgentRunInput(agent_id="solution_architect", issue_key=f"PSR-{index + 1}"),
            str(index),
        )
        claim = queue.claim()
        clock.advance(timedelta(seconds=seconds))
        queue.finish(claim, Succeeded())
    queue.enqueue(ana, AgentRunInput(agent_id="solution_architect", issue_key="PSR-9"), "lost")
    queue.claim()
    clock.advance(LEASE * 2)
    queue.reap_expired()
    budget = Budget(engine, BudgetConfig(), PRICES, clock)

    now = lines_of(collect(engine, budget, clock.now))
    later = lines_of(collect(engine, budget, clock.now + timedelta(hours=25)))
    engine.dispose()

    duration = 'plataforma_run_duration_seconds{agent="solution_architect",kind="agent_run",'
    assert duration + 'quantile="0.5"} 10.0' in now
    assert duration + 'quantile="0.95"} 30.0' in now
    assert "plataforma_lease_reaped_total 1.0" in now
    assert "plataforma_budget_provisional 1.0" in now
    assert not any(line.startswith("plataforma_run_duration_seconds{") for line in later)
    assert "plataforma_lease_reaped_total 0.0" in later


@pytest.mark.postgres
def test_metrics_need_the_token_and_vanish_without_one(db_url):
    with TestClient(create_app(worker_settings(db_url), config=CONFIG)) as api:
        hidden = api.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
    settings = worker_settings(db_url, metrics_token=TOKEN)
    with TestClient(create_app(settings, config=CONFIG)) as api:
        missing = api.get("/metrics")
        wrong = api.get("/metrics", headers={"Authorization": "Bearer outro"})
        user = api.get("/metrics", headers={"X-Dev-User": "ana"})
        right = api.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
        schema = api.get("/openapi.json").json()

    assert hidden.status_code == 404
    assert (missing.status_code, missing.json()["code"]) == (401, "unauthenticated")
    assert missing.headers["WWW-Authenticate"] == "Bearer"
    assert (wrong.status_code, user.status_code) == (401, 401)
    assert right.status_code == 200
    assert right.headers["content-type"].startswith("text/plain; version=0.0.4")
    assert "# TYPE plataforma_queue_depth gauge" in right.text
    assert "plataforma_budget_provisional 1.0" in right.text
    assert "/metrics" not in schema["paths"]
