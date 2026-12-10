"""Orçamento de custo: o uso de tokens de cada gasto vai para `llm_usage` sem contar duas vezes,
o custo do dia (UTC) sai dos tokens × `[prices]`, e o pedido com o gasto do dia no teto recebe
429 `budget_exceeded`. Vale para os dois avaliadores, os três geradores, o gabarito, os passos
de workflow e o assistente do Builder (chave `builder`). O fake não informa uso e custa zero."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from builders import as_user, user_id
from fake_github import TOKEN, FakeGitHub
from fastapi.testclient import TestClient
from provedor_fake import USAGE, ProvedorFake
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_api_runs import SUITE, seeded  # noqa: F401
from test_builder import CONFIG as BUILDER_CONFIG
from test_builder import start as ask_builder
from test_builder_drafting import DEMO
from test_generators_local import fake_render
from test_llm_evaluator import FakeClient, evaluator, question, response
from test_run_queue import LEASE, Clock
from test_workflow_run import READY, Lab, step, workflow
from workers import CONFIG, ROOT, worker_settings

from plataforma.api.app import create_app
from plataforma.budget import (
    BUILDER,
    Budget,
    BudgetExceededError,
    LlmUsageRow,
    cost_usd,
    spent_since,
    usage_row,
)
from plataforma.builder.assistant import FakeAssistant, LlmAssistant
from plataforma.config import BudgetConfig, Price
from plataforma.db import make_engine
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import OutputError
from plataforma.generation.ports import Generated
from plataforma.generators.catalog import build_generator
from plataforma.identity import User
from plataforma.modelo.medidor import cobrar, registrar
from plataforma.modelo.provedor import Formato
from plataforma.runs.queue import RunQueue
from plataforma.runs.service import RunService
from plataforma.runs.store import RunRow
from plataforma.runs.types import (
    AgentRunInput,
    Failed,
    GenerationInput,
    Succeeded,
    Waiting,
)
from plataforma.runtime import agent_registry, builder_service, open_worker, run_queue

ALIAS = "avaliacao-padrao"
PRICES = {ALIAS: Price(input=5.0, output=25.0)}
EVALUATED = Usage(input_tokens=1_000, output_tokens=100)
GENERATED = Usage(input_tokens=2_000, output_tokens=500)
MILLION_IN = Usage(input_tokens=1_000_000, output_tokens=0)
"""Um milhão de tokens de entrada: US$ 5 pelo preço de teste."""
MINUTE = timedelta(minutes=1)


def priced(config, **limits):
    budget = BudgetConfig(provisional=True, daily_usd=limits)
    return config.model_copy(update={"budget": budget, "prices": PRICES})


def usage_rows(engine) -> list[tuple[str, int, int]]:
    with Session(engine) as session:
        rows = session.scalars(select(LlmUsageRow).order_by(LlmUsageRow.id))
        return [(row.budget_key, row.input_tokens, row.output_tokens) for row in rows]


class CostlyEvaluator(HeuristicEvaluator):
    """O heurístico, mas informando uso de tokens como o LLM, com um alias que tem preço."""

    model_alias = ALIAS

    def evaluate(self, snapshot, mandates):
        return super().evaluate(snapshot, mandates).model_copy(update={"usage": EVALUATED})


class CostlyGenerator:
    """Um gerador fake que informa uso de tokens, com um alias que tem preço."""

    model_alias = ALIAS

    def __init__(self, inner):
        self._inner = inner
        self.prompt_version = inner.prompt_version
        self.artifact_type = inner.artifact_type

    def generate(self, context, options):
        return Generated(self._inner.generate(context, options).artifact, GENERATED)


# -- custo -------------------------------------------------------------------


def test_cost_is_tokens_times_the_price_per_million():
    assert cost_usd(PRICES, ALIAS, Usage(input_tokens=1_000_000, output_tokens=0)) == 5.0
    assert cost_usd(PRICES, ALIAS, GENERATED) == pytest.approx(0.0225)
    assert cost_usd(PRICES, "sem-preco", GENERATED) == 0.0


def test_the_cost_the_provider_informs_wins_over_the_price():
    informed = GENERATED.model_copy(update={"cost_usd": 0.7})

    assert cost_usd(PRICES, ALIAS, informed) == 0.7
    assert cost_usd(PRICES, "sem-preco", informed) == 0.7


def test_adding_usage_sums_the_informed_costs():
    priced = Usage(input_tokens=1, output_tokens=1)
    informed = Usage(input_tokens=1, output_tokens=1, cost_usd=0.25)

    assert (priced + priced).cost_usd is None
    assert (informed + informed).cost_usd == 0.5
    assert (priced + informed).cost_usd == 0.25


def test_only_new_tokens_since_the_last_result_are_spent():
    assert spent_since(None, EVALUATED) == EVALUATED
    assert spent_since(EVALUATED, EVALUATED) is None
    more = EVALUATED + Usage(input_tokens=10, output_tokens=0)
    assert spent_since(EVALUATED, more) == Usage(input_tokens=10, output_tokens=0)
    assert spent_since(EVALUATED, None) is None


def test_only_the_new_informed_cost_is_spent():
    first = Usage(input_tokens=10, output_tokens=1, cost_usd=0.25)
    later = Usage(input_tokens=20, output_tokens=2, cost_usd=0.75)

    assert spent_since(None, first) == first
    assert spent_since(first, later) == Usage(input_tokens=10, output_tokens=1, cost_usd=0.5)
    assert spent_since(first, first) is None
    assert spent_since(None, Usage(input_tokens=0, output_tokens=0, cost_usd=0.1)) == Usage(
        input_tokens=0, output_tokens=0, cost_usd=0.1
    )


@pytest.mark.postgres
def test_a_mixed_day_resolves_the_cost_line_by_line(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    budget = Budget(engine, BudgetConfig(daily_usd={"solution_architect": 6.0}), PRICES, clock)
    informed = MILLION_IN.model_copy(update={"cost_usd": 0.5})
    with Session(engine) as session, session.begin():
        session.add(usage_row("solution_architect", ALIAS, MILLION_IN, clock.now))
        session.add(usage_row("solution_architect", ALIAS, informed, clock.now))

    assert budget.spent_today() == {"solution_architect": pytest.approx(5.5)}
    budget.check_room("solution_architect", ALIAS, Usage(input_tokens=0, output_tokens=0))
    with pytest.raises(BudgetExceededError):
        budget.check_room("solution_architect", ALIAS, informed)
    engine.dispose()


def admit(budget, engine, job=None) -> None:
    """A checagem do orçamento numa transação própria, sem pôr run na fila."""
    job = job or AgentRunInput(agent_id="solution_architect", issue_key="PSR-1")
    with Session(engine) as session, session.begin():
        budget.admit(session, job)


@pytest.mark.postgres
def test_the_day_is_utc_and_spending_at_the_limit_is_refused(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    midnight = datetime(2026, 11, 27, tzinfo=UTC)
    clock.now = midnight + timedelta(hours=10)
    budget = Budget(engine, BudgetConfig(daily_usd={"solution_architect": 0.01}), PRICES, clock)
    thousand = Usage(input_tokens=1_000, output_tokens=0)
    with Session(engine) as session, session.begin():
        session.add(usage_row("solution_architect", ALIAS, MILLION_IN, midnight - MINUTE))
        session.add(usage_row("solution_architect", ALIAS, thousand, midnight))

    assert budget.spent_today() == {"solution_architect": pytest.approx(0.005)}
    admit(budget, engine)

    with Session(engine) as session, session.begin():
        session.add(usage_row("solution_architect", ALIAS, thousand, clock.now))
    with pytest.raises(
        BudgetExceededError, match=r"US\$ 0\.0100 .* US\$ 0\.0100 \(valores provisórios\)"
    ):
        admit(budget, engine)
    admit(budget, engine, AgentRunInput(agent_id="definition_of_ready", issue_key="PSR-1"))
    clock.advance(timedelta(hours=14))
    admit(budget, engine)
    engine.dispose()


RESERVING = BudgetConfig(
    daily_usd={"solution_architect": 1.0, "adr_writer": 1.0, BUILDER: 1.0},
    reserve_usd={"solution_architect": 0.3, "adr_writer": 0.6, BUILDER: 0.6},
)
"""Teto de US$ 1 com reserva de US$ 0,30 por run: o quarto pedido pendente passa do teto."""


def reserving_app(db_url, evaluator: str = "llm"):
    config = CONFIG.model_copy(update={"budget": RESERVING, "prices": PRICES})
    return create_app(worker_settings(db_url, evaluator=evaluator), config=config)


def burst(api, total: int) -> list[int]:
    return [
        api.post(
            "/api/v1/agents/solution_architect/runs",
            json={"input": {"issue_key": "PSR-431"}, "idempotency_key": f"rajada-{index}"},
            headers=as_user("ana"),
        ).status_code
        for index in range(total)
    ]


@pytest.mark.postgres
def test_pending_runs_reserve_so_a_burst_stops_at_the_limit(db_url):
    with TestClient(reserving_app(db_url)) as api:
        codes = burst(api, 5)
        refused = api.post(
            "/api/v1/agents/solution_architect/runs",
            json={"input": {"issue_key": "PSR-431"}, "idempotency_key": "mais"},
            headers=as_user("ana"),
        ).json()

    assert codes == [202, 202, 202, 429, 429]
    assert "US$ 1.2000 reservados" in refused["message"]


@pytest.mark.postgres
def test_concurrent_requests_enter_one_at_a_time(db_url):
    engine = make_engine(db_url)
    ana = SimpleNamespace(id=user_id(engine, "ana"))
    queue = RunQueue(engine, clock=lambda: datetime.now(UTC), lease=LEASE, max_attempts=3)
    budget = Budget(engine, RESERVING, PRICES, lambda: datetime.now(UTC))
    runs = RunService(engine, queue, None, lambda: datetime.now(UTC), budget)
    total = 8
    start = threading.Barrier(total)

    def ask(index: int) -> str:
        job = AgentRunInput(agent_id="solution_architect", issue_key=f"PSR-{index + 1}")
        start.wait()
        try:
            runs.request(ana, job, f"k{index}")
        except BudgetExceededError:
            return "429"
        return "202"

    with ThreadPoolExecutor(total) as pool:
        answers = list(pool.map(ask, range(total)))

    assert sorted(answers) == ["202"] * 3 + ["429"] * (total - 3)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(RunRow)) == 3
    engine.dispose()


@pytest.mark.postgres
def test_a_pending_workflow_reserves_for_each_step_agent(db_url):
    body = {"input": {"issue_key": "PSR-431"}, "idempotency_key": "wf-1"}
    with TestClient(reserving_app(db_url)) as api:
        first = api.post("/api/v1/workflows/issue_completa/runs", json=body, headers=as_user("ana"))
        second = api.post(
            "/api/v1/workflows/issue_completa/runs",
            json={**body, "idempotency_key": "wf-2"},
            headers=as_user("ana"),
        )
        alone = api.post(
            "/api/v1/agents/adr_writer/runs",
            json={"input": {"issue_key": "PSR-431"}, "idempotency_key": "adr"},
            headers=as_user("ana"),
        )

    assert first.status_code == 202
    assert (second.status_code, second.json()["code"]) == (429, "budget_exceeded")
    assert "adr_writer" in second.json()["message"]
    assert alone.status_code == 429


@pytest.mark.postgres
def test_a_builder_reply_in_flight_holds_its_reservation(db_url):
    engine = make_engine(db_url)
    budget = Budget(engine, RESERVING, PRICES, lambda: datetime.now(UTC))
    first, second = uuid4(), uuid4()

    with budget.spending(BUILDER, first) as spent:
        with (
            pytest.raises(BudgetExceededError, match="reservados"),
            budget.spending(BUILDER, second),
        ):
            pass
        spent(ALIAS, GENERATED)
    with budget.spending(BUILDER, second) as spent:
        spent(ALIAS, GENERATED)
    with pytest.raises(RuntimeError), budget.spending(BUILDER, uuid4()):
        raise RuntimeError("o modelo caiu")

    assert usage_rows(engine) == [(BUILDER, 2_000, 500), (BUILDER, 2_000, 500), (BUILDER, 0, 0)]
    assert budget.spent_today() == {BUILDER: pytest.approx(0.045)}
    with Session(engine) as session:
        assert session.scalar(select(func.sum(LlmUsageRow.reserved_usd))) == 0
    engine.dispose()


@pytest.mark.postgres
def test_a_failed_builder_reply_spends_what_the_meter_saw(db_url):
    engine = make_engine(db_url)
    budget = Budget(engine, RESERVING, PRICES, lambda: datetime.now(UTC))

    with pytest.raises(RuntimeError), budget.spending(BUILDER, uuid4()):
        cobrar(ALIAS)
        registrar(ALIAS, GENERATED)
        raise RuntimeError("o reparo caiu")

    assert usage_rows(engine) == [(BUILDER, 2_000, 500)]
    with Session(engine) as session:
        assert session.scalar(select(LlmUsageRow.model_alias)) == ALIAS
    engine.dispose()


@pytest.mark.postgres
def test_the_fake_reserves_nothing(db_url):
    with TestClient(reserving_app(db_url, evaluator="fake")) as api:
        codes = burst(api, 5)

    assert codes == [202] * 5


# -- runs --------------------------------------------------------------------


@pytest.mark.postgres
def test_a_run_that_waits_and_resumes_spends_its_tokens_once(db_url):
    engine = make_engine(db_url)
    clock = Clock()
    queue = RunQueue(engine, clock=clock, lease=LEASE, max_attempts=3)
    ana = user_id(engine, "ana")
    queue.enqueue(ana, GenerationInput(agent_id="adr_writer", issue_key="PSR-1"), "g")
    claim = queue.claim()
    waiting = Waiting(proposal_id=claim.run.id, model_alias=ALIAS, usage=GENERATED)

    assert queue.finish(claim, waiting)
    with Session(engine) as session, session.begin():
        queue.settle_waiting(session, claim.run.id, "resume")
    again = queue.claim()
    assert queue.finish(again, Succeeded(model_alias=ALIAS, usage=GENERATED))

    assert usage_rows(engine) == [("adr_writer", 2_000, 500)]
    engine.dispose()


@pytest.mark.postgres
def test_failed_runs_and_runs_without_usage_spend_nothing(db_url):
    engine = make_engine(db_url)
    queue = RunQueue(engine, clock=Clock(), lease=LEASE, max_attempts=3)
    ana = user_id(engine, "ana")
    for key in ("a", "b"):
        job = AgentRunInput(agent_id="solution_architect", issue_key=f"PSR-{len(key) + ord(key)}")
        queue.enqueue(ana, job, key)
    assert queue.finish(queue.claim(), Failed(error_code="llm_error"))
    assert queue.finish(queue.claim(), Succeeded(model_alias="fake-heuristica"))

    assert usage_rows(engine) == []
    engine.dispose()


class CostlyLab(Lab):
    def drain(self) -> None:
        agent = agent_registry(self.config).get("adr_writer")
        generator = CostlyGenerator(build_generator(self.config, True, {}, agent))
        with open_worker(
            self.settings,
            self.config,
            {},
            evaluator=CostlyEvaluator(),
            generator=generator,
            render=fake_render,
        ) as worker:
            while worker.run_once():
                pass


class SpendThenFail(CostlyGenerator):
    def generate(self, context, options):
        registrar(ALIAS, GENERATED)
        raise RuntimeError("o provedor caiu depois de gastar")


class FailingLab(Lab):
    def drain(self) -> None:
        agent = agent_registry(self.config).get("adr_writer")
        generator = SpendThenFail(build_generator(self.config, True, {}, agent))
        with open_worker(
            self.settings, self.config, {}, generator=generator, render=fake_render
        ) as worker:
            while worker.run_once():
                pass


@pytest.mark.postgres
def test_a_run_that_raises_after_spending_records_its_usage(db_url, tmp_path):
    lab = FailingLab(db_url, tmp_path)
    job = GenerationInput(agent_id="adr_writer", issue_key=READY)
    run, _ = lab.queue.enqueue(lab.ana, job, "g")

    lab.drain()

    failed = lab.queue.get(run.id)
    assert (failed.status, failed.error_code) == ("failed", "internal_error")
    assert (failed.model_alias, failed.usage) == (ALIAS, GENERATED)
    assert usage_rows(lab.engine) == [("adr_writer", 2_000, 500)]
    lab.engine.dispose()


@pytest.mark.postgres
def test_an_evaluation_whose_repair_raises_records_the_first_answer(db_url, tmp_path):
    lab = Lab(db_url, tmp_path)
    client = FakeClient(response("não é json"))
    job = AgentRunInput(agent_id="solution_architect", issue_key=READY)
    run, _ = lab.queue.enqueue(lab.ana, job, "a")
    with open_worker(
        lab.settings, lab.config, {}, evaluator=evaluator(client), render=fake_render
    ) as worker:
        while worker.run_once():
            pass

    failed = lab.queue.get(run.id)
    assert (failed.status, failed.error_code) == ("failed", "internal_error")
    assert (failed.model_alias, failed.usage) == ("m", Usage(input_tokens=100, output_tokens=20))
    assert usage_rows(lab.engine) == [("solution_architect", 100, 20)]
    lab.engine.dispose()


@pytest.mark.postgres
def test_a_builder_reply_whose_repair_raises_records_the_first_answer(db_url):
    github = FakeGitHub.seeded(ROOT)
    settings = worker_settings(db_url, github_token=TOKEN)
    engine = make_engine(db_url)
    queue = run_queue(settings, engine)
    service = builder_service(settings, BUILDER_CONFIG, {}, engine, queue, github.transport())
    service._assistant = LlmAssistant(question(FakeClient(response("não é json")), alias=ALIAS))
    user = SimpleNamespace(id=user_id(engine, "ana"))

    with pytest.raises(IndexError):
        service.start(user, DEMO, "k1")

    assert usage_rows(engine) == [(BUILDER, 100, 20)]
    with Session(engine) as session:
        assert session.scalar(select(LlmUsageRow.model_alias)) == ALIAS
    engine.dispose()


def only_ok(text: str) -> str:
    if text != "ok":
        raise OutputError(text)
    return text


class RepairRaisesOnThirdCase(HeuristicEvaluator):
    model_alias = ALIAS

    def __init__(self):
        self.cases = 0

    def evaluate(self, snapshot, mandates):
        self.cases += 1
        answer = "não é json" if self.cases == 3 else "ok"
        fake = ProvedorFake(answer)
        _, usage = fake.responder_json("s", "m", Formato(None, only_ok), ALIAS, None)
        return super().evaluate(snapshot, mandates).model_copy(update={"usage": usage})


@pytest.mark.postgres
def test_a_suite_eval_whose_repair_raises_records_every_answer(db_url, seeded):  # noqa: F811
    settings = worker_settings(db_url)
    with TestClient(create_app(settings, config=CONFIG)) as api:
        queued = api.post(
            f"/api/v1/suites/{SUITE}/eval-runs", json={}, headers=as_user("bia")
        ).json()
    with open_worker(settings, CONFIG, {}, evaluator=RepairRaisesOnThirdCase()) as worker:
        while worker.run_once():
            pass

    engine = make_engine(db_url)
    with Session(engine) as session:
        run = session.get(RunRow, UUID(queued["run_id"]))
        finished = (run.status, run.error_code, run.model_alias)
    rows = usage_rows(engine)
    engine.dispose()
    assert finished == ("failed", "internal_error", ALIAS)
    assert rows == [("solution_architect", 3 * USAGE.input_tokens, 3 * USAGE.output_tokens)]


@pytest.mark.postgres
def test_a_workflow_step_that_raises_after_spending_records_its_usage(db_url, tmp_path):
    flow = workflow("so_adr", step("adr", "adr_writer"))
    lab = FailingLab(db_url, tmp_path, {"so_adr": flow})

    run_id = lab.start("so_adr")

    _, children = lab.steps(run_id)
    assert (children["adr"].status, children["adr"].usage) == ("failed", GENERATED)
    assert usage_rows(lab.engine) == [("adr_writer", 2_000, 500)]
    lab.engine.dispose()


@pytest.mark.postgres
@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_a_workflow_spends_by_its_steps_once_whatever_the_decision(db_url, tmp_path, decision):
    flow = workflow("dor_e_adr", step("dor", "definition_of_ready"), step("adr", "adr_writer"))
    lab = CostlyLab(db_url, tmp_path, {"dor_e_adr": flow})
    run_id = lab.start("dor_e_adr")
    _, children = lab.steps(run_id)
    assert children["adr"].status == "waiting"
    waiting = usage_rows(lab.engine)

    getattr(lab, decision)(children["adr"].proposal_id)
    lab.drain()

    assert lab.queue.get(run_id).status in ("succeeded", "failed")
    assert waiting == [("definition_of_ready", 1_000, 100), ("adr_writer", 2_000, 500)]
    assert usage_rows(lab.engine) == waiting
    with Session(lab.engine) as session:
        runs = set(session.scalars(select(LlmUsageRow.run_id)))
    assert runs == {children["dor"].id, children["adr"].id}
    lab.engine.dispose()


@pytest.mark.postgres
def test_the_suite_eval_spends_in_the_budget_of_its_agent(db_url, seeded):  # noqa: F811
    settings = worker_settings(db_url)
    with TestClient(create_app(settings, config=CONFIG)) as api:
        queued = api.post(
            f"/api/v1/suites/{SUITE}/eval-runs", json={}, headers=as_user("bia")
        ).json()
    with open_worker(settings, CONFIG, {}, evaluator=CostlyEvaluator()) as worker:
        while worker.run_once():
            pass

    engine = make_engine(db_url)
    [(key, spent_in, spent_out)] = usage_rows(engine)
    with Session(engine) as session:
        run_id = session.scalar(select(LlmUsageRow.run_id))
    engine.dispose()
    assert (key, str(run_id)) == ("solution_architect", queued["run_id"])
    assert spent_in % EVALUATED.input_tokens == 0 and spent_in > 0
    assert spent_out == spent_in // 10


@pytest.mark.postgres
def test_a_suite_eval_reserves_once_per_accepted_case(db_url, seeded):  # noqa: F811
    with TestClient(reserving_app(db_url)) as api:
        refused = api.post(f"/api/v1/suites/{SUITE}/eval-runs", json={}, headers=as_user("bia"))

    assert (refused.status_code, refused.json()["code"]) == (429, "budget_exceeded")
    assert "US$ 4.8000 reservados" in refused.json()["message"], "16 casos × US$ 0,30"


@pytest.mark.postgres
def test_the_suite_eval_stops_between_cases_when_the_agent_reaches_its_limit(db_url, seeded):  # noqa: F811
    config = priced(CONFIG, solution_architect=0.02)
    settings = worker_settings(db_url)
    with TestClient(create_app(settings, config=config)) as api:
        queued = api.post(
            f"/api/v1/suites/{SUITE}/eval-runs", json={}, headers=as_user("bia")
        ).json()
    with open_worker(settings, config, {}, evaluator=CostlyEvaluator()) as worker:
        while worker.run_once():
            pass

    engine = make_engine(db_url)
    with Session(engine) as session:
        run = session.get(RunRow, UUID(queued["run_id"]))
        finished = (run.status, run.error_code)
    rows = usage_rows(engine)
    engine.dispose()
    assert finished == ("failed", "budget_exceeded")
    assert rows == [("solution_architect", 3 * 1_000, 3 * 100)], "3 casos de US$ 0,0075"


# -- pedidos -----------------------------------------------------------------


def spend(db_url, key: str, usage: Usage = MILLION_IN):
    engine = make_engine(db_url)
    with Session(engine) as session, session.begin():
        session.add(usage_row(key, ALIAS, usage, datetime.now(UTC)))
    engine.dispose()


@pytest.mark.postgres
def test_a_run_request_over_the_daily_limit_gets_429_and_queued_runs_stay(db_url, seeded):  # noqa: F811
    config = priced(CONFIG, solution_architect=5.0)
    body = {"input": {"issue_key": "PSR-431"}, "idempotency_key": "antes"}
    with TestClient(create_app(worker_settings(db_url), config=config)) as api:
        before = api.post(
            "/api/v1/agents/solution_architect/runs", json=body, headers=as_user("ana")
        )
        spend(db_url, "solution_architect")
        refused = api.post(
            "/api/v1/agents/solution_architect/runs",
            json={**body, "idempotency_key": "depois"},
            headers=as_user("ana"),
        )
        repeated = api.post(
            "/api/v1/agents/solution_architect/runs", json=body, headers=as_user("ana")
        )
        suite = api.post(f"/api/v1/suites/{SUITE}/eval-runs", json={}, headers=as_user("bia"))
        other = api.post(
            "/api/v1/agents/definition_of_ready/runs",
            json={"input": {"issue_key": "PSR-601"}, "idempotency_key": "dor"},
            headers=as_user("ana"),
        )
        queued = api.get(f"/api/v1/runs/{before.json()['run_id']}", headers=as_user("ana"))

    assert before.status_code == 202
    assert (refused.status_code, refused.json()["code"]) == (429, "budget_exceeded")
    assert "solution_architect" in refused.json()["message"]
    assert "US$ 5.0000" in refused.json()["message"]
    assert "provisórios" in refused.json()["message"]
    assert (repeated.status_code, repeated.json()["run_id"]) == (200, before.json()["run_id"])
    assert (suite.status_code, suite.json()["code"]) == (429, "budget_exceeded")
    assert other.status_code == 202
    assert queued.json()["status"] == "queued"


@pytest.mark.postgres
def test_a_workflow_request_is_refused_when_one_step_agent_is_over(db_url):
    config = priced(CONFIG, adr_writer=1.0)
    spend(db_url, "adr_writer")
    body = {"input": {"issue_key": "PSR-431"}, "idempotency_key": "wf"}
    with TestClient(create_app(worker_settings(db_url), config=config)) as api:
        refused = api.post(
            "/api/v1/workflows/issue_completa/runs", json=body, headers=as_user("ana")
        )

    assert (refused.status_code, refused.json()["code"]) == (429, "budget_exceeded")
    assert "adr_writer" in refused.json()["message"]


@pytest.mark.postgres
def test_the_builder_assistant_spends_in_the_builder_budget(db_url, monkeypatch):
    github = FakeGitHub.seeded(ROOT)
    config = priced(BUILDER_CONFIG, builder=1.0)
    reply = FakeAssistant.reply
    monkeypatch.setattr(FakeAssistant, "model_alias", ALIAS)
    monkeypatch.setattr(
        FakeAssistant,
        "reply",
        lambda self, messages, catalog: (reply(self, messages, catalog)[0], GENERATED),
    )
    settings = worker_settings(db_url, github_token=TOKEN)
    app = create_app(settings, config=config, github_transport=github.transport())
    with TestClient(app) as api:
        first = ask_builder(api)
        engine = make_engine(db_url)
        assert usage_rows(engine) == [(BUILDER, 2_000, 500)]
        with Session(engine) as session:
            assert str(session.scalar(select(LlmUsageRow.builder_request_id))) == first["id"]
        spend(db_url, BUILDER)
        calls = []
        monkeypatch.setattr(FakeAssistant, "reply", lambda *args: calls.append(args))
        refused = api.post(
            "/api/v1/builder/requests",
            json={"message": "outro pedido", "idempotency_key": "k2"},
            headers=as_user("ana"),
        )
        said = api.post(
            f"/api/v1/builder/requests/{first['id']}/messages",
            json={"message": "refaça"},
            headers=as_user("ana"),
        )
        engine.dispose()

    assert (refused.status_code, refused.json()["code"]) == (429, "budget_exceeded")
    assert (said.status_code, said.json()["code"]) == (429, "budget_exceeded")
    assert calls == []


@pytest.mark.postgres
def test_a_builder_request_over_the_limit_never_calls_github(db_url):
    github = FakeGitHub.seeded(ROOT)
    settings = worker_settings(db_url, github_token=TOKEN)
    config = priced(BUILDER_CONFIG, builder=1.0)
    engine = make_engine(db_url)
    service = builder_service(
        settings, config, {}, engine, run_queue(settings, engine), github.transport()
    )
    ana = User(
        id=uuid4(), subject="ana", display_name="Ana", email=None, created_at=datetime.now(UTC)
    )
    spend(db_url, BUILDER)

    with pytest.raises(BudgetExceededError, match=BUILDER):
        service.start(ana, "um agente que resume a issue", "k1")
    engine.dispose()

    assert github.requests == []


@pytest.mark.postgres
def test_the_fake_spends_nothing(api, work):
    created = api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-431"}, "idempotency_key": "fake"},
        headers=as_user("ana"),
    )
    work()

    run = api.get(f"/api/v1/runs/{created.json()['run_id']}", headers=as_user("ana")).json()
    engine = make_engine(api.app.state.context.settings.database_url)
    assert run["status"] == "succeeded" and run["usage"] is None
    assert usage_rows(engine) == []
    engine.dispose()
