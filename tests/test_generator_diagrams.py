"""Agente architecture_diagrams sem banco: opções, artefato, página, anexos, fake e gerador
por LLM (uma pergunta por tipo, com reparo)."""

import json
from xml.etree import ElementTree

import pytest
from builders import FETCHED, snapshot
from pydantic import ValidationError
from test_llm_evaluator import FakeClient, response

from plataforma.confluence.storage import storage_to_text
from plataforma.diagrams.drawio import to_drawio
from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.mermaid import to_mermaid
from plataforma.evaluation.llm import JsonQuestion
from plataforma.evaluation.ports import Usage
from plataforma.generation.figures import MAX_SVG_BYTES, render_figures
from plataforma.generation.ports import GeneratorOutputError, GeneratorRefusedError
from plataforma.generation.types import ContextPage, GenerationContext
from plataforma.generators.diagrams import (
    DIAGRAMS,
    KINDS,
    DiagramOptions,
    DiagramSet,
    diagram_request,
)
from plataforma.generators.spec import LlmGenerator, SpecFakeGenerator

ISSUE = snapshot(
    "PSR-2",
    summary="Migrar banco de pedidos",
    description="Mover o Postgres 12 de pedidos para o RDS.",
)
PAGE = ContextPage(
    page_id="77",
    title="Visão de pedidos",
    url="http://confluence.local/wiki/spaces/ARQ/pages/77",
    text="A API de pedidos grava no Postgres 12.",
    truncated=False,
)
CONTEXT = GenerationContext(issue=ISSUE, pages=[PAGE], skipped=[])


def fake(kinds: list[str] | None = None) -> DiagramSet:
    options = {} if kinds is None else {"diagram_kinds": kinds}
    return SpecFakeGenerator(DIAGRAMS, "architecture_diagrams").generate(CONTEXT, options).artifact


def answer(kind: str) -> str:
    return json.dumps(EXAMPLES[kind].model_dump(mode="json"))


def llm(client) -> LlmGenerator:
    question = JsonQuestion(client, model="m", max_tokens=1000, effort=None, system="sistema")
    return LlmGenerator(
        DIAGRAMS, question, model_alias="modelo", prompt_version="architecture_diagrams@v"
    )


# -- opções ---------------------------------------------------------------------------------


def test_without_options_the_agent_draws_c4_levels_one_and_two():
    assert DiagramOptions().diagram_kinds == ["c4_context", "c4_container"]


def test_kinds_are_kept_once_each_in_a_fixed_order():
    options = DiagramOptions(diagram_kinds=["sequence", "infra_cloud", "sequence"])

    assert options.diagram_kinds == ["infra_cloud", "sequence"]


@pytest.mark.parametrize("kinds", [[], ["c4_component"]])
def test_no_kind_or_an_unknown_kind_is_refused(kinds):
    with pytest.raises(ValidationError):
        DiagramOptions(diagram_kinds=kinds)


# -- artefato -------------------------------------------------------------------------------


def test_the_fake_draws_each_requested_kind_with_the_issue_title_marked_as_example():
    artifact = fake(["workflow", "c4_context"])

    assert [d.kind for d in artifact.diagrams] == ["c4_context", "workflow"]
    assert [d.title for d in artifact.diagrams] == [
        "Migrar banco de pedidos — C4 nível 1 (contexto) (exemplo)",
        "Migrar banco de pedidos — Workflow numerado (exemplo)",
    ]
    assert artifact.sources == [PAGE.url]
    assert artifact.problems() == []


def test_a_repeated_kind_is_a_problem_of_the_artifact():
    twice = DiagramSet(issue_key="PSR-2", diagrams=[EXAMPLES["workflow"], EXAMPLES["workflow"]])

    assert twice.problems() == ["diagrama workflow repetido 2 vezes"]


def test_an_artifact_without_diagrams_is_refused():
    with pytest.raises(ValidationError):
        DiagramSet(issue_key="PSR-2", diagrams=[])


def test_each_diagram_is_a_section_named_by_its_kind_with_its_readable_text():
    sections = fake(list(KINDS)).sections()

    assert list(sections) == list(KINDS)
    assert "1. Pedido recebido -> Validar pedido" in sections["workflow"]
    assert "- Banco de pedidos (database, PostgreSQL): Pedidos e itens" in sections["c4_container"]
    assert "Fronteira do sistema: Sistema de pedidos" in sections["c4_container"]
    assert "se aprovado:" in sections["sequence"]


def test_attachments_are_mermaid_and_drawio_and_the_svg_only_when_it_rendered():
    artifact = fake(["c4_context", "workflow"])

    files = {a.name: a for a in artifact.attachments({"PSR-2-workflow": "<svg>w</svg>"})}

    assert list(files) == [
        "PSR-2-c4_context.mmd",
        "PSR-2-c4_context.drawio",
        "PSR-2-workflow.mmd",
        "PSR-2-workflow.drawio",
        "PSR-2-workflow.svg",
    ]
    workflow = artifact.diagrams[1]
    assert files["PSR-2-workflow.mmd"].content == to_mermaid(workflow)
    assert files["PSR-2-workflow.drawio"].content == to_drawio(workflow)
    ElementTree.fromstring(files["PSR-2-workflow.drawio"].content)
    assert [files[name].media_type for name in files][-3:] == [
        "text/plain",
        "application/vnd.jgraph.mxfile",
        "image/svg+xml",
    ]


def test_the_page_shows_the_svg_image_when_it_rendered_and_the_mermaid_code_otherwise():
    artifact = fake(["c4_context", "workflow"])

    body = artifact.page_body({"PSR-2-workflow": "<svg>w</svg>"})

    assert body.count("<ac:image") == 1
    assert '<ri:attachment ri:filename="PSR-2-workflow.svg"/>' in body
    assert body.count('<ac:structured-macro ac:name="code">') == 1
    assert to_mermaid(artifact.diagrams[0]) in body
    text = storage_to_text(body)
    assert "C4 nível 1 (contexto): Migrar banco de pedidos" in text
    assert "Anexos: PSR-2-workflow.mmd (Mermaid) e PSR-2-workflow.drawio" in text
    assert PAGE.url in text


def test_the_same_request_gives_the_same_body_and_attachments():
    first, second = fake(["sequence", "infra_onprem"]), fake(["infra_onprem", "sequence"])

    assert first.page_body() == second.page_body()
    assert [a.digest() for a in first.attachments()] == [a.digest() for a in second.attachments()]


# -- SVG ------------------------------------------------------------------------------------


def test_render_keeps_only_the_svgs_that_rendered_within_the_size_limit(monkeypatch):
    sizes = {"a": 10, "b": MAX_SVG_BYTES + 1}
    locals_seen = set()

    def render(mermaid, *, local):
        locals_seen.add(local)
        name = "a" if "Fluxo" in mermaid else "b" if "Checkout" in mermaid else None
        return None if name is None else b"<svg>" + b"x" * (sizes[name] - 5)

    monkeypatch.setattr("plataforma.generation.figures.render_svg", render)

    svgs = render_figures(
        {"wf": EXAMPLES["workflow"], "seq": EXAMPLES["sequence"], "c4": EXAMPLES["c4_context"]}
    )

    assert list(svgs) == ["wf"]
    assert len(svgs["wf"]) == 10
    assert locals_seen == {False}


# -- gerador por LLM ------------------------------------------------------------------------


def test_the_llm_generator_asks_once_per_kind_and_sums_the_usage():
    client = FakeClient(response(answer("c4_context")), response(answer("sequence")))

    artifact, usage = llm(client).generate(CONTEXT, {"diagram_kinds": ["sequence", "c4_context"]})

    assert [d.kind for d in artifact.diagrams] == ["c4_context", "sequence"]
    assert artifact.diagrams[1] == EXAMPLES["sequence"]
    assert usage == Usage(input_tokens=200, output_tokens=40)
    first, second = (call["messages"][0]["content"] for call in client.calls)
    assert 'kind "c4_context"' in first and 'kind "sequence"' in second
    assert "só pessoas (\"person\") e sistemas" in first
    assert '"kind": "loop"' in second


def test_each_request_carries_the_rules_the_schema_an_example_and_the_context_as_data():
    message = diagram_request("workflow", CONTEXT)

    assert "os passos vão de 1 até o número de arestas, sem repetir nem pular" in message
    assert '"step"' in message.split("Esquema JSON da resposta:")[1]
    assert "Exemplo só do formato" in message
    assert message.index("<issue>") > message.index("Exemplo só do formato")
    assert "Mover o Postgres 12 de pedidos para o RDS." in message
    assert "A API de pedidos grava no Postgres 12." in message


def test_a_diagram_that_breaks_a_model_rule_goes_back_with_the_error_and_is_repaired():
    broken = EXAMPLES["workflow"].model_dump(mode="json")
    broken["edges"][1]["step"] = 7
    client = FakeClient(response(json.dumps(broken)), response(answer("workflow")))

    artifact, usage = llm(client).generate(CONTEXT, {"diagram_kinds": ["workflow"]})

    assert artifact.diagrams == [EXAMPLES["workflow"]]
    repair = client.calls[1]["messages"]
    assert [m["role"] for m in repair] == ["user", "assistant", "user"]
    assert "falta o passo 2" in repair[2]["content"]
    assert usage == Usage(input_tokens=200, output_tokens=40)


def test_a_diagram_of_another_kind_is_not_accepted_for_the_requested_one():
    client = FakeClient(response(answer("c4_context")), response(answer("c4_context")))

    with pytest.raises(GeneratorOutputError, match="c4_container"):
        llm(client).generate(CONTEXT, {"diagram_kinds": ["c4_container"]})
    assert len(client.calls) == 2


def test_a_refusal_stops_the_generation():
    client = FakeClient(response("", stop_reason="refusal"))

    with pytest.raises(GeneratorRefusedError):
        llm(client).generate(CONTEXT, {"diagram_kinds": ["workflow", "sequence"]})
    assert len(client.calls) == 1


def test_the_fake_and_the_llm_generators_rebuild_the_artifact_from_its_json():
    artifact = fake(["infra_cloud"])

    assert DIAGRAMS.artifact_type.model_validate(artifact.model_dump(mode="json")) == artifact
    assert artifact.as_issue(ISSUE).fields == artifact.sections()
    assert artifact.as_issue(ISSUE).fetched_at == FETCHED
