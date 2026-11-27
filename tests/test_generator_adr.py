"""Agente adr_writer sem banco: validações do AdrDocument (MADR), página, fake e gerador por
LLM com reparo."""

import json
from datetime import date

import pytest
from builders import FETCHED, snapshot
from pydantic import ValidationError
from test_llm_evaluator import FakeClient, response

from plataforma.confluence.storage import storage_to_text
from plataforma.diagrams.examples import EXAMPLES
from plataforma.evaluation.llm import JsonQuestion
from plataforma.evaluation.ports import Usage
from plataforma.generation.ports import GeneratorOutputError, GeneratorRefusedError
from plataforma.generation.types import ContextPage, GenerationContext
from plataforma.generators.adr import ADR, AdrDocument, AdrDraft, adr_request
from plataforma.generators.spec import LlmGenerator, SpecFakeGenerator

ISSUE = snapshot(
    "PSR-2",
    summary="Migrar banco de pedidos",
    description="O Postgres 12 sai de suporte; precisamos decidir para onde migrar.",
)
PAGE = ContextPage(
    page_id="77",
    title="Visão de pedidos",
    url="http://confluence.local/wiki/spaces/ARQ/pages/77",
    text="A API de pedidos grava no Postgres 12.\nSegunda linha.",
    truncated=False,
)
CONTEXT = GenerationContext(issue=ISSUE, pages=[PAGE], skipped=[])
DRAFT = {
    "title": "Usar RDS PostgreSQL para o banco de pedidos",
    "context": "O Postgres 12 sai de suporte em 2026.",
    "drivers": ["Suporte do fornecedor", "Menos operação"],
    "options": [
        {
            "name": "RDS PostgreSQL",
            "description": "Banco gerenciado na AWS.",
            "pros": ["Backup gerenciado"],
            "cons": ["Custo maior"],
        },
        {
            "name": "Postgres 16 em VM",
            "description": "Atualizar na mesma VM.",
            "pros": ["Custo atual"],
            "cons": ["Operação manual"],
        },
    ],
    "chosen_option": "RDS PostgreSQL",
    "justification": "Tira a operação do time.",
    "positive_consequences": ["Backup e patch automáticos"],
    "negative_consequences": ["Custo mensal maior"],
}


def adr(**changes) -> AdrDocument:
    return AdrDocument(
        **{**DRAFT, **changes}, issue_key="PSR-2", date=date(2026, 11, 1), sources=[PAGE.url]
    )


def without(option: int, field: str) -> list[dict]:
    options = [dict(item) for item in DRAFT["options"]]
    options[option][field] = []
    return options


def llm(client) -> LlmGenerator:
    question = JsonQuestion(client, model="m", max_tokens=1000, effort=None, system="sistema")
    return LlmGenerator(ADR, question, model_alias="modelo", prompt_version="adr_writer@v")


# -- validações -----------------------------------------------------------------------------


def test_a_complete_adr_has_no_problems():
    assert adr().problems() == []


def test_an_adr_needs_at_least_two_options():
    with pytest.raises(ValidationError, match="options"):
        adr(options=DRAFT["options"][:1])


@pytest.mark.parametrize("field", ["pros", "cons"])
def test_every_option_needs_pros_and_cons(field):
    with pytest.raises(ValidationError, match=f"options.1.{field}"):
        adr(options=without(1, field))


@pytest.mark.parametrize("field", ["positive_consequences", "negative_consequences"])
def test_an_adr_needs_positive_and_negative_consequences(field):
    with pytest.raises(ValidationError, match=field):
        adr(**{field: []})


def test_the_decision_must_choose_one_of_the_considered_options():
    problems = adr(chosen_option="Aurora Serverless").problems()

    assert problems == [
        "a decisão escolhe 'Aurora Serverless', que não está entre as opções consideradas: "
        "'RDS PostgreSQL', 'Postgres 16 em VM'"
    ]


def test_the_chosen_option_ignores_case_and_spacing():
    assert adr(chosen_option="rds   postgresql").problems() == []


def test_two_options_with_the_same_name_are_a_problem():
    options = [DRAFT["options"][0], {**DRAFT["options"][1], "name": "RDS  postgresql"}]

    assert adr(options=options).problems() == [
        "opção 'RDS PostgreSQL' repetida; cada opção tem um nome próprio",
        "opção 'RDS  postgresql' repetida; cada opção tem um nome próprio",
    ]


def test_an_adr_is_always_proposed():
    with pytest.raises(ValidationError, match="status"):
        adr(status="aceito")


# -- seções e página ------------------------------------------------------------------------


def test_sections_follow_madr_and_the_diagram_section_only_exists_with_a_diagram():
    plain = adr().sections()
    drawn = adr(diagram=EXAMPLES["c4_context"]).sections()

    assert list(plain) == [
        "titulo",
        "contexto",
        "direcionadores",
        "opcoes",
        "decisao",
        "consequencias",
        "links",
    ]
    assert "Prós:\n- Backup gerenciado\nContras:\n- Custo maior" in plain["opcoes"]
    assert plain["decisao"] == "Opção escolhida: RDS PostgreSQL\nTira a operação do time."
    assert plain["consequencias"] == (
        "Positivas:\n- Backup e patch automáticos\nNegativas:\n- Custo mensal maior"
    )
    assert plain["links"] == f"Issue: PSR-2\n{PAGE.url}"
    assert "Sistema de pedidos (system)" in drawn["diagrama"]


def test_the_page_has_the_madr_sections_and_the_diagram_files_only_with_a_diagram():
    plain = adr()
    drawn = adr(diagram=EXAMPLES["c4_context"])

    text = storage_to_text(plain.page_body())
    headings = [
        "Contexto e problema",
        "Direcionadores da decisão",
        "Opções consideradas",
        "Decisão",
        "Consequências",
        "Prós e contras das opções",
        "Links",
    ]
    assert [line for line in text.splitlines() if line in headings] == headings
    assert "Status: proposto" in text and "Data: 2026-11-01" in text
    assert plain.attachments() == [] and plain.figures() == {}
    assert [a.name for a in drawn.attachments()] == [
        "PSR-2-adr-c4_context.mmd",
        "PSR-2-adr-c4_context.drawio",
    ]
    assert "<ac:image" in drawn.page_body({"PSR-2-adr-c4_context": "<svg/>"})


# -- fake -----------------------------------------------------------------------------------


def test_the_fake_writes_an_example_adr_from_the_issue_and_its_pages():
    artifact = SpecFakeGenerator(ADR, "adr_writer").generate(CONTEXT, {}).artifact

    assert artifact.problems() == []
    assert artifact.title == "[exemplo] Migrar banco de pedidos"
    assert artifact.chosen_option == "Migrar banco de pedidos"
    assert artifact.context.splitlines() == [
        "O Postgres 12 sai de suporte; precisamos decidir para onde migrar.",
        "Visão de pedidos: A API de pedidos grava no Postgres 12.",
    ]
    assert (artifact.date, artifact.sources) == (FETCHED.date(), [PAGE.url])
    assert artifact.diagram.kind == "c4_context"


def test_the_fake_draws_no_diagram_without_linked_pages():
    alone = GenerationContext(issue=ISSUE, pages=[], skipped=[])

    artifact = SpecFakeGenerator(ADR, "adr_writer").generate(alone, {}).artifact

    assert artifact.diagram is None
    assert "diagrama" not in artifact.sections()


# -- gerador por LLM ------------------------------------------------------------------------


def test_the_llm_writes_the_draft_and_the_code_fills_issue_date_and_links():
    client = FakeClient(response(json.dumps(DRAFT)))

    artifact, usage = llm(client).generate(CONTEXT, {})

    assert artifact == AdrDocument(
        **AdrDraft.model_validate(DRAFT).model_dump(),
        issue_key="PSR-2",
        date=FETCHED.date(),
        sources=[PAGE.url],
    )
    assert usage == Usage(input_tokens=100, output_tokens=20)
    message = client.calls[0]["messages"][0]["content"]
    assert "formato MADR" in message
    assert '"chosen_option": o nome exato de uma das opções' in message
    assert "O Postgres 12 sai de suporte" in message.split("<issue>")[1]


def test_a_decision_outside_the_options_goes_back_with_the_problem_and_is_repaired():
    wrong = {**DRAFT, "chosen_option": "Aurora"}
    client = FakeClient(response(json.dumps(wrong)), response(json.dumps(DRAFT)))

    artifact, _ = llm(client).generate(CONTEXT, {})

    assert artifact.chosen_option == "RDS PostgreSQL"
    assert "não está entre as opções consideradas" in client.calls[1]["messages"][2]["content"]


def test_the_model_cannot_write_the_status_date_or_issue():
    forged = {**DRAFT, "issue_key": "OUTRA-1", "date": "2020-01-01"}
    client = FakeClient(response(json.dumps(forged)), response(json.dumps(forged)))

    with pytest.raises(GeneratorOutputError):
        llm(client).generate(CONTEXT, {})


def test_a_refusal_stops_the_adr():
    with pytest.raises(GeneratorRefusedError):
        llm(FakeClient(response("", stop_reason="refusal"))).generate(CONTEXT, {})


def test_the_request_carries_the_madr_rules_the_schema_and_the_context_as_data():
    message = adr_request(CONTEXT)

    assert "pelo menos duas opções" in message
    assert '"chosen_option"' in message.split("Esquema JSON da resposta:")[1]
    assert message.index("Esquema JSON") < message.index("<issue>") < message.index("<paginas>")
