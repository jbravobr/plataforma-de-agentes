"""Agente dr_planner sem banco: validações do DrPlan, página, fake e gerador por LLM."""

import json

import pytest
from builders import snapshot
from pydantic import ValidationError
from test_llm_evaluator import FakeClient, response

from plataforma.confluence.storage import storage_to_text
from plataforma.diagrams.examples import EXAMPLES
from plataforma.evaluation.llm import JsonQuestion
from plataforma.generation.ports import GeneratorOutputError
from plataforma.generation.types import ContextPage, GenerationContext
from plataforma.generators.dr import DR, DrPlan, dr_request, duration
from plataforma.generators.spec import LlmGenerator, SpecFakeGenerator

ISSUE = snapshot(
    "PSR-3",
    summary="Plano de DR de pedidos",
    description="Pedidos roda na AWS em sa-east-1. Risco: o backup do banco é diário.",
)
PAGE = ContextPage(
    page_id="78",
    title="Banco de pedidos",
    url="http://confluence.local/wiki/spaces/ARQ/pages/78",
    text="O banco de pedidos tem réplica em us-east-1. Lacuna: ninguém testou o restore.",
    truncated=False,
)
CONTEXT = GenerationContext(issue=ISSUE, pages=[PAGE], skipped=[])


def step(n: int, owner: str = "SRE") -> dict:
    return {"step": n, "action": f"passo {n}", "owner": owner, "success_criterion": "ok"}


DRAFT = {
    "scope": "Pedidos em produção na AWS.",
    "services": [
        {
            "name": "Banco de pedidos",
            "tier": 0,
            "rto_minutes": 60,
            "rpo_minutes": 15,
            "strategy": "warm_standby",
            "backup": {"location": "S3 us-east-1", "retention": "35 dias", "interval_minutes": 15},
        },
        {
            "name": "API de pedidos",
            "tier": 1,
            "rto_minutes": 120,
            "rpo_minutes": 60,
            "strategy": "pilot_light",
            "dependencies": ["Banco de pedidos"],
        },
    ],
    "scenarios": ["Perda da região sa-east-1"],
    "failover": [step(1), step(2)],
    "failback": [step(1)],
    "roles": [{"name": "SRE", "responsibilities": "Executa os runbooks"}],
    "communication": "O SRE avisa no canal de incidentes.",
    "tests": [{"kind": "tabletop", "frequency": "semestral"}],
    "risks": ["Restore nunca testado"],
    "diagram": EXAMPLES["infra_cloud"].model_dump(mode="json"),
}


def dr(**changes) -> DrPlan:
    return DrPlan.model_validate({**DRAFT, **changes, "issue_key": "PSR-3"})


def service(index: int, **changes) -> list[dict]:
    services = [dict(item) for item in DRAFT["services"]]
    services[index] = {**services[index], **changes}
    return services


def llm(client) -> LlmGenerator:
    question = JsonQuestion(client, model="m", max_tokens=1000, effort=None, system="sistema")
    return LlmGenerator(DR, question, model_alias="modelo", prompt_version="dr_planner@v")


# -- validações -----------------------------------------------------------------------------


def test_a_complete_plan_has_no_problems():
    assert dr().problems() == []


@pytest.mark.parametrize("field", ["rto_minutes", "rpo_minutes"])
def test_every_service_needs_rto_and_rpo(field):
    services = [dict(item) for item in DRAFT["services"]]
    del services[1][field]

    with pytest.raises(ValidationError, match=f"services.1.{field}"):
        dr(services=services)


def test_a_backup_less_frequent_than_the_rpo_is_a_problem():
    backup = {"location": "S3", "retention": "7 dias", "interval_minutes": 1440}

    problems = dr(services=service(0, backup=backup)).problems()

    assert problems == [
        "serviço 'Banco de pedidos': uma cópia a cada 1 d pode perder mais dados que o RPO "
        "de 15 min"
    ]


@pytest.mark.parametrize(
    "backup",
    [
        {"location": "S3", "retention": "7 dias", "interval_minutes": 10},
        {"location": "S3", "retention": "7 dias"},
        None,
    ],
)
def test_the_rpo_is_only_checked_against_a_known_backup_interval(backup):
    assert dr(services=service(0, backup=backup)).problems() == []


@pytest.mark.parametrize(
    ("runbook", "numbers", "expected"),
    [
        ("failover", [1, 3], ["failover: falta o passo 2; os passos vão de 1 a 2"]),
        (
            "failback",
            [1, 1, 2],
            ["failback: passo 1 repetido", "failback: falta o passo 3; os passos vão de 1 a 3"],
        ),
        ("failover", [2, 1], []),
    ],
)
def test_runbook_steps_are_numbered_without_gaps_or_repeats(runbook, numbers, expected):
    plan = dr(**{runbook: [step(n) for n in numbers]})

    assert plan.problems() == expected


@pytest.mark.parametrize("owner", ["", "   "])
def test_every_runbook_step_needs_an_owner(owner):
    with pytest.raises(ValidationError, match="failover.0.owner"):
        dr(failover=[step(1, owner=owner)])


def test_a_plan_needs_a_test_plan():
    with pytest.raises(ValidationError, match="tests"):
        dr(tests=[])


def test_two_services_with_the_same_name_are_a_problem():
    assert dr(services=service(1, name="banco  de pedidos")).problems() == [
        "serviço 'banco de pedidos' repetido"
    ]


def test_the_dr_diagram_is_an_infrastructure_diagram():
    with pytest.raises(ValidationError, match="diagram"):
        dr(diagram=EXAMPLES["c4_context"].model_dump(mode="json"))


# -- seções e página ------------------------------------------------------------------------


def test_sections_say_rto_rpo_strategy_and_backup_of_each_service_and_the_runbooks_in_order():
    sections = dr(failover=[step(2), step(1)]).sections()

    assert list(sections) == [
        "escopo",
        "servicos",
        "cenarios",
        "failover",
        "failback",
        "papeis",
        "comunicacao",
        "testes",
        "riscos",
        "diagrama",
    ]
    assert sections["servicos"].splitlines() == [
        "- Banco de pedidos: tier 0; RTO 1 h; RPO 15 min; estratégia warm standby; backup em "
        "S3 us-east-1, a cada 15 min, retenção 35 dias",
        "- API de pedidos: tier 1; RTO 2 h; RPO 1 h; estratégia pilot light; depende de "
        "Banco de pedidos",
    ]
    assert sections["failover"].splitlines()[0] == (
        "1. passo 1 (responsável: SRE; sucesso: ok)"
    )
    assert sections["testes"] == "- exercício de mesa: semestral"
    assert dr(risks=[]).sections()["riscos"] == ""


def test_the_page_has_the_plan_sections_and_the_dr_diagram_files():
    plan = dr()

    text = storage_to_text(plan.page_body())
    headings = [
        "Escopo",
        "Serviços cobertos",
        "Cenários de desastre",
        "Infraestrutura de DR",
        "Runbook de failover",
        "Runbook de failback",
        "Papéis e comunicação",
        "Plano de teste",
        "Riscos e lacunas",
        "Links",
    ]
    assert [line for line in text.splitlines() if line in headings] == headings
    assert "Banco de pedidos | 0 | 1 h | 15 min | warm standby" in text
    assert "1 | passo 1 | SRE | ok" in text
    assert [a.name for a in plan.attachments()] == [
        "PSR-3-dr-infra_cloud.mmd",
        "PSR-3-dr-infra_cloud.drawio",
    ]
    assert "Nenhum risco ou lacuna registrado." in storage_to_text(dr(risks=[]).page_body())


@pytest.mark.parametrize(
    ("minutes", "text"), [(0, "0 min"), (15, "15 min"), (90, "90 min"), (120, "2 h"), (2880, "2 d")]
)
def test_durations_read_in_the_largest_whole_unit(minutes, text):
    assert duration(minutes) == text


# -- fake -----------------------------------------------------------------------------------


def test_the_fake_plans_from_the_issue_with_risk_sentences_and_a_cloud_diagram():
    plan = SpecFakeGenerator(DR, "dr_planner").generate(CONTEXT, {}).artifact

    assert plan.problems() == []
    assert plan.scope == ISSUE.fields["description"]
    assert plan.risks == [
        "Risco: o backup do banco é diário.",
        "Lacuna: ninguém testou o restore.",
    ]
    assert (plan.diagram.kind, plan.diagram.title) == (
        "infra_cloud",
        "Plano de DR de pedidos — DR (exemplo)",
    )
    assert plan.sources == [PAGE.url]


def test_the_fake_draws_an_onprem_diagram_when_the_text_talks_about_a_datacenter():
    issue = snapshot("PSR-4", summary="DR do ERP", description="O ERP roda no datacenter.")
    alone = GenerationContext(issue=issue, pages=[], skipped=[])

    plan = SpecFakeGenerator(DR, "dr_planner").generate(alone, {}).artifact

    assert plan.diagram.kind == "infra_onprem"
    assert plan.risks == []


# -- gerador por LLM ------------------------------------------------------------------------


def test_the_llm_writes_the_plan_and_the_code_fills_issue_and_links():
    client = FakeClient(response(json.dumps(DRAFT)))

    plan, _ = llm(client).generate(CONTEXT, {})

    assert plan == dr(sources=[PAGE.url])


def test_a_plan_whose_backup_misses_the_rpo_goes_back_with_the_problem():
    daily = {"location": "S3", "retention": "7 dias", "interval_minutes": 1440}
    wrong = {**DRAFT, "services": service(0, backup=daily)}
    client = FakeClient(response(json.dumps(wrong)), response(json.dumps(wrong)))

    with pytest.raises(GeneratorOutputError, match="RPO de 15 min"):
        llm(client).generate(CONTEXT, {})
    assert "pode perder mais dados que o RPO" in client.calls[1]["messages"][2]["content"]


def test_the_request_carries_the_dr_rules_the_schema_and_the_context_as_data():
    message = dr_request(CONTEXT)

    assert "O intervalo entre cópias não passa do RPO" in message
    assert '"rpo_minutes"' in message.split("Esquema JSON da resposta:")[1]
    assert message.index("Esquema JSON") < message.index("<issue>") < message.index("<paginas>")
