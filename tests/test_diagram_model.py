import copy

import pytest
from pydantic import ValidationError

from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.model import (
    DIAGRAM_ADAPTER,
    C4ContainerDiagram,
    SequenceDiagram,
    WorkflowDiagram,
    messages,
)

INFRA = {
    "kind": "infra_cloud",
    "title": "Infra",
    "groups": [
        {"id": "regiao", "label": "Região", "type": "region"},
        {"id": "vpc", "label": "VPC", "type": "vpc", "parent": "regiao"},
    ],
    "nodes": [
        {"id": "usuarios", "label": "Usuários", "type": "user"},
        {"id": "api", "label": "API", "type": "container", "group": "vpc", "provider": "aws"},
        {"id": "banco", "label": "Banco", "type": "database", "group": "vpc"},
    ],
    "edges": [
        {"source": "usuarios", "target": "api", "protocol": "HTTPS"},
        {"source": "api", "target": "banco", "label": "Lê", "protocol": "SQL"},
    ],
}
ONPREM = {
    "kind": "infra_onprem",
    "title": "Datacenter",
    "groups": [{"id": "dc", "label": "DC", "type": "datacenter"}],
    "nodes": [{"id": "app", "label": "App", "type": "compute", "group": "dc"}],
}
CONTEXT = {
    "kind": "c4_context",
    "title": "Contexto",
    "nodes": [
        {"id": "cliente", "label": "Cliente", "type": "person"},
        {"id": "pedidos", "label": "Pedidos", "type": "system"},
    ],
    "edges": [{"source": "cliente", "target": "pedidos", "label": "Usa"}],
}
CONTAINER = {
    "kind": "c4_container",
    "title": "Contêineres",
    "system": {"id": "pedidos", "label": "Pedidos"},
    "nodes": [
        {"id": "cliente", "label": "Cliente", "type": "person"},
        {"id": "api", "label": "API", "type": "container", "technology": "FastAPI"},
        {"id": "banco", "label": "Banco", "type": "database"},
    ],
    "edges": [{"source": "api", "target": "banco"}],
}
WORKFLOW = {
    "kind": "workflow",
    "title": "Fluxo",
    "nodes": [
        {"id": "a", "label": "Início", "type": "start"},
        {"id": "b", "label": "Faz"},
        {"id": "c", "label": "Fim", "type": "end"},
    ],
    "edges": [
        {"step": 1, "source": "a", "target": "b"},
        {"step": 2, "source": "b", "target": "c"},
    ],
}
SEQUENCE = {
    "kind": "sequence",
    "title": "Sequência",
    "participants": [
        {"id": "web", "label": "Web"},
        {"id": "api", "label": "API"},
    ],
    "steps": [
        {"kind": "message", "source": "web", "target": "api", "label": "pede"},
        {
            "kind": "loop",
            "condition": "cada item",
            "steps": [
                {"kind": "message", "source": "api", "target": "api", "label": "processa"},
            ],
        },
        {
            "kind": "alt",
            "branches": [
                {
                    "condition": "ok",
                    "steps": [
                        {
                            "kind": "message",
                            "source": "api",
                            "target": "web",
                            "label": "ok",
                            "type": "return",
                        },
                    ],
                },
            ],
        },
    ],
}
VALID = [INFRA, ONPREM, CONTEXT, CONTAINER, WORKFLOW, SEQUENCE]


def changed(base, path, value):
    data = copy.deepcopy(base)
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


INVALID_RULES = [
    (
        "id repetido entre nó e grupo",
        changed(INFRA, ["nodes", 1, "id"], "vpc"),
        "id 'vpc' aparece 2 vezes",
    ),
    (
        "id da fronteira C4 repetido num nó",
        changed(CONTAINER, ["system", "id"], "api"),
        "id 'api' aparece 2 vezes",
    ),
    (
        "participante repetido",
        changed(SEQUENCE, ["participants", 1, "id"], "web"),
        "id 'web' aparece 2 vezes",
    ),
    (
        "aresta para nó inexistente",
        changed(INFRA, ["edges", 1, "target"], "fila"),
        "aresta 2 (api -> fila): destino 'fila' não é um nó declarado",
    ),
    (
        "aresta apontando para um grupo",
        changed(INFRA, ["edges", 0, "source"], "vpc"),
        "aresta 1 (vpc -> api): origem 'vpc' não é um nó declarado",
    ),
    (
        "aresta C4 para nó inexistente",
        changed(CONTEXT, ["edges", 0, "target"], "erp"),
        "destino 'erp' não é um nó declarado",
    ),
    (
        "workflow com buraco",
        changed(WORKFLOW, ["edges", 1, "step"], 3),
        "falta o passo 2; os passos vão de 1 a 2, um por aresta",
    ),
    (
        "workflow com passo repetido",
        changed(WORKFLOW, ["edges", 1, "step"], 1),
        "passo 1 repetido em a -> b, b -> c",
    ),
    (
        "workflow com aresta para nó inexistente",
        changed(WORKFLOW, ["edges", 1, "target"], "z"),
        "aresta 2 (b -> z): destino 'z' não é um nó declarado",
    ),
    (
        "C4 nível 1 com contêiner",
        changed(CONTEXT, ["nodes", 1, "type"], "container"),
        "nó 'pedidos' é 'container'; o C4 nível 1 (contexto) só aceita 'person' e 'system'",
    ),
    (
        "C4 nível 1 com banco",
        changed(CONTEXT, ["nodes", 1, "type"], "database"),
        "nó 'pedidos' é 'database'",
    ),
    (
        "C4 nível 2 sem contêiner na fronteira",
        changed(CONTAINER, ["nodes"], [{"id": "cliente", "label": "Cliente", "type": "person"}])
        | {"edges": []},
        "precisa de pelo menos um contêiner dentro da fronteira 'pedidos'",
    ),
    (
        "C4 nível 2 com contêiner fora da fronteira (externo)",
        changed(CONTAINER, ["nodes", 1, "external"], True),
        "nó 'api' é 'container' e está marcado como externo",
    ),
    (
        "grupo com pai inexistente",
        changed(INFRA, ["groups", 0, "parent"], "conta"),
        "grupo 'regiao': pai 'conta' não é um grupo declarado",
    ),
    (
        "nó em grupo inexistente",
        changed(INFRA, ["nodes", 1, "group"], "subrede"),
        "nó 'api': grupo 'subrede' não é um grupo declarado",
    ),
    (
        "nó dentro de outro nó",
        changed(INFRA, ["nodes", 2, "group"], "api"),
        "nó 'banco': grupo 'api' não é um grupo declarado",
    ),
    (
        "grupos em ciclo",
        changed(INFRA, ["groups", 0, "parent"], "vpc"),
        "grupos em ciclo: regiao -> vpc -> regiao",
    ),
    (
        "grupo pai de si mesmo",
        changed(ONPREM, ["groups", 0, "parent"], "dc"),
        "grupos em ciclo: dc -> dc",
    ),
    (
        "mensagem de participante não declarado",
        changed(SEQUENCE, ["steps", 0, "source"], "cliente"),
        "mensagem 1 (cliente -> api): participante 'cliente' não declarado",
    ),
    (
        "mensagem dentro de loop para participante não declarado",
        changed(SEQUENCE, ["steps", 1, "steps", 0, "target"], "fila"),
        "mensagem 2 (api -> fila): participante 'fila' não declarado",
    ),
    (
        "mensagem dentro de alt para participante não declarado",
        changed(SEQUENCE, ["steps", 2, "branches", 0, "steps", 0, "target"], "banco"),
        "mensagem 3 (api -> banco): participante 'banco' não declarado",
    ),
]


@pytest.mark.parametrize("valid", VALID, ids=lambda data: data["kind"])
def test_small_valid_diagrams_pass(valid):
    assert DIAGRAM_ADAPTER.validate_python(valid).kind == valid["kind"]


@pytest.mark.parametrize(
    ("data", "expected"),
    [case[1:] for case in INVALID_RULES],
    ids=[case[0] for case in INVALID_RULES],
)
def test_each_rule_rejects_the_invalid_case_naming_the_element(data, expected):
    with pytest.raises(ValidationError) as error:
        DIAGRAM_ADAPTER.validate_python(data)

    assert expected in str(error.value)


INVALID_SHAPES = [
    ("id com hífen", changed(INFRA, ["nodes", 0, "id"], "usu-arios"), "nodes.0.id"),
    ("id começando por número", changed(CONTEXT, ["nodes", 0, "id"], "1cliente"), "nodes.0.id"),
    ("id começando por _", changed(CONTEXT, ["nodes", 0, "id"], "_end"), "nodes.0.id"),
    ("rótulo vazio", changed(INFRA, ["nodes", 0, "label"], "   "), "nodes.0.label"),
    ("tipo de nó fora do kind", changed(INFRA, ["nodes", 0, "type"], "rack"), "nodes.0.type"),
    ("grupo de nuvem no on-prem", changed(ONPREM, ["groups", 0, "type"], "vpc"), "groups.0.type"),
    ("provedor no on-prem", changed(ONPREM, ["nodes", 0, "provider"], "aws"), "nodes.0.provider"),
    ("ícone fora do draw.io", changed(INFRA, ["nodes", 1, "icon"], "x;fill=red"), "nodes.1.icon"),
    ("duas fronteiras no C4 nível 2", changed(CONTAINER, ["system"], [{}, {}]), "system"),
    ("nó C4 declarando fronteira", changed(CONTAINER, ["nodes", 1, "boundary"], "x"), "boundary"),
    ("aresta de workflow sem passo", changed(WORKFLOW, ["edges", 0, "step"], None), "step"),
    ("passo zero", changed(WORKFLOW, ["edges", 0, "step"], 0), "edges.0.step"),
    ("workflow sem arestas", changed(WORKFLOW, ["edges"], []), "edges"),
    ("passo em aresta de infra", changed(INFRA, ["edges", 0, "step"], 1), "edges.0.step"),
    ("mensagem sem kind", changed(SEQUENCE, ["steps", 0, "kind"], None), "steps.0"),
    ("tipo de mensagem", changed(SEQUENCE, ["steps", 0, "type"], "call"), "steps.0.message.type"),
    ("loop vazio", changed(SEQUENCE, ["steps", 1, "steps"], []), "steps.1.loop.steps"),
    ("alt sem ramo", changed(SEQUENCE, ["steps", 2, "branches"], []), "steps.2.alt.branches"),
    ("diagrama sem nós", changed(CONTEXT, ["nodes"], []), "nodes"),
]


@pytest.mark.parametrize(
    ("data", "location"),
    [case[1:] for case in INVALID_SHAPES],
    ids=[case[0] for case in INVALID_SHAPES],
)
def test_the_type_rejects_what_does_not_fit_the_kind(data, location):
    with pytest.raises(ValidationError) as error:
        DIAGRAM_ADAPTER.validate_python(data)

    locations = [".".join(str(part) for part in item["loc"]) for item in error.value.errors()]
    assert any(location in item for item in locations), locations


def test_unknown_kind_is_rejected_by_the_discriminator():
    with pytest.raises(ValidationError) as error:
        DIAGRAM_ADAPTER.validate_python(changed(INFRA, ["kind"], "deployment"))

    assert error.value.errors()[0]["type"] == "union_tag_invalid"


def test_every_problem_is_reported_at_once():
    data = changed(INFRA, ["edges", 0, "target"], "fila")
    data = changed(data, ["nodes", 2, "group"], "subrede")
    data = changed(data, ["groups", 0, "parent"], "vpc")

    with pytest.raises(ValidationError) as error:
        DIAGRAM_ADAPTER.validate_python(data)

    message = str(error.value)
    for expected in ("destino 'fila'", "grupo 'subrede'", "grupos em ciclo"):
        assert expected in message


def test_messages_follow_the_order_inside_blocks():
    model = DIAGRAM_ADAPTER.validate_python(SEQUENCE)

    assert [m.label for m in messages(model.steps)] == ["pede", "processa", "ok"]


def test_workflow_caption_carries_the_step():
    model = DIAGRAM_ADAPTER.validate_python(
        changed(
            WORKFLOW,
            ["edges", 0],
            {"step": 1, "source": "a", "target": "b", "label": "x", "protocol": "HTTP"},
        )
    )

    assert [edge.caption for edge in model.edges] == ["1. x (HTTP)", "2"]


@pytest.mark.parametrize("kind", list(EXAMPLES))
def test_examples_survive_a_json_round_trip(kind):
    model = EXAMPLES[kind]

    assert DIAGRAM_ADAPTER.validate_json(DIAGRAM_ADAPTER.dump_json(model)) == model


def test_examples_cover_the_six_kinds_and_their_features():
    assert set(EXAMPLES) == {
        "infra_cloud",
        "infra_onprem",
        "c4_context",
        "c4_container",
        "workflow",
        "sequence",
    }
    container = EXAMPLES["c4_container"]
    assert isinstance(container, C4ContainerDiagram)
    assert any(not n.is_container for n in container.nodes)
    workflow = EXAMPLES["workflow"]
    assert isinstance(workflow, WorkflowDiagram)
    assert "end" in {n.id for n in workflow.nodes}
    sequence = EXAMPLES["sequence"]
    assert isinstance(sequence, SequenceDiagram)
    assert {step.kind for step in sequence.steps} == {"message", "loop", "alt"}
    assert {m.type for m in messages(sequence.steps)} == {"sync", "async", "return"}
