import re

import pytest

from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.mermaid import mermaid_id, text, to_mermaid
from plataforma.diagrams.model import DIAGRAM_ADAPTER, messages


def lines_of(model):
    return to_mermaid(model).splitlines()


DIRECTIVE = "%%{init: {'themeCSS': 'svg { --plataforma-diretiva: 1; }'}}%%"
"""Uma diretiva do Mermaid como o texto de fora a escreveria num campo do diagrama."""
TEXT_FIELDS = {"title", "label", "description", "technology", "protocol", "condition"}
C4_DIRECTIVE = pytest.mark.xfail(
    strict=True, reason="diretiva no C4: o texto e o título do C4 deixam passar % { }"
)


def with_text(value, written: str):
    """O modelo em JSON com todo campo de texto trocado por `written`."""
    if isinstance(value, list):
        return [with_text(item, written) for item in value]
    if not isinstance(value, dict):
        return value
    return {
        key: written if key in TEXT_FIELDS and isinstance(item, str) else with_text(item, written)
        for key, item in value.items()
    }


def without_frontmatter(mermaid: str) -> str:
    """O mermaid tira o frontmatter antes de procurar diretiva; o título vai nele em JSON."""
    return mermaid.split("\n---\n", 1)[1] if mermaid.startswith("---\n") else mermaid


@pytest.mark.parametrize(
    "kind",
    [pytest.param(k, marks=C4_DIRECTIVE) if k.startswith("c4") else k for k in EXAMPLES],
)
def test_no_text_of_the_model_becomes_a_mermaid_directive(kind):
    dumped = with_text(EXAMPLES[kind].model_dump(mode="json"), f"Texto {DIRECTIVE}")

    output = to_mermaid(DIAGRAM_ADAPTER.validate_python(dumped))

    assert "%%" not in without_frontmatter(output)


@C4_DIRECTIVE
def test_c4_text_swaps_percent_and_braces_for_full_width_ones():
    model = DIAGRAM_ADAPTER.validate_python(
        {
            "kind": "c4_context",
            "title": "Meta 100% {v2}",
            "nodes": [{"id": "a", "label": "50% {a}", "type": "person", "description": "x"}],
        }
    )

    assert lines_of(model) == [
        "C4Context",
        "  title Meta 100％ ｛v2｝",
        '  Person(a, "50％ ｛a｝", "x")',
    ]


def test_label_escapes_quotes_brackets_accents_and_line_breaks():
    assert text('API "pedidos" [v2] <x> & C# 50% a|b; `c`\nação') == (
        "API #quot;pedidos#quot; [v2] #lt;x#gt; #amp; C#35; 50#37; a#124;b#59; #96;c#96;<br/>ação"
    )


def test_reserved_ids_get_a_prefix_that_no_model_id_can_have():
    assert [mermaid_id(name) for name in ("end", "End", "loop", "api", "endpoint")] == [
        "_end",
        "_End",
        "_loop",
        "api",
        "endpoint",
    ]


def test_c4_strings_swap_double_quotes_and_escape_angle_brackets():
    model = DIAGRAM_ADAPTER.validate_python(
        {
            "kind": "c4_context",
            "title": 'Pedidos #1; "v2"',
            "nodes": [
                {
                    "id": "end",
                    "label": 'Cliente "final"',
                    "type": "person",
                    "description": "latência <100ms\nsempre",
                }
            ],
        }
    )

    assert lines_of(model) == [
        "C4Context",
        '  title Pedidos ＃1, "v2"',
        '  Person(_end, "Cliente \'final\'", "latência &lt;100ms<br/>sempre")',
    ]


def test_flowchart_title_goes_in_frontmatter_as_json():
    model = EXAMPLES["workflow"].model_copy(update={"title": 'Fluxo "v2"\nação'})

    assert lines_of(model)[:3] == ["---", 'title: "Fluxo \\"v2\\"\\nação"', "---"]


@pytest.mark.parametrize("kind", ["infra_cloud", "infra_onprem"])
def test_infra_has_every_group_node_and_edge_with_nesting(kind):
    model = EXAMPLES[kind]
    lines = lines_of(model)
    parents = {group.id: group.parent for group in model.groups}

    def depth(group_id):
        return 0 if group_id is None else 1 + depth(parents[group_id])

    assert lines[3] == "flowchart LR"
    for group in model.groups:
        opening = f'{"  " * (depth(group.id))}subgraph {group.id}["{group.label}"]'
        assert opening in lines
    for node in model.nodes:
        [line] = [
            line
            for line in lines
            if line.lstrip().startswith(f"{node.id}[")
            or line.lstrip().startswith(f"{node.id}(")
            or line.lstrip().startswith(f"{node.id}>")
        ]
        assert line.startswith("  " * (depth(node.group) + 1) + node.id)
        assert node.label in line
        if node.technology:
            assert f"<br/>{node.technology}" in line
    for edge in model.edges:
        label = f'|"{edge.caption}"|' if edge.caption else ""
        assert f"  {edge.source} -->{label} {edge.target}" in lines


def test_infra_node_lines_sit_inside_their_subgraph_block():
    lines = lines_of(EXAMPLES["infra_cloud"])
    start = lines.index('        subgraph privada["Sub-rede privada"]')
    end = lines.index("        end", start)

    block = "\n".join(lines[start:end])
    assert "api[" in block and "banco[(" in block and "cache[(" in block
    assert "alb[" not in block


@pytest.mark.parametrize("kind", ["c4_context", "c4_container"])
def test_c4_has_every_element_and_relationship(kind):
    model = EXAMPLES[kind]
    output = to_mermaid(model)

    assert output.startswith("C4Context\n" if kind == "c4_context" else "C4Container\n")
    for node in model.nodes:
        assert re.search(rf'^\s+\w+\({node.id}, "{node.label}"', output, re.MULTILINE)
        assert f'"{node.description}")' in output
        if node.is_container:
            assert f'"{node.technology}"' in output
    for edge in model.edges:
        protocol = f', "{edge.protocol}"' if edge.protocol else ""
        assert f'Rel({edge.source}, {edge.target}, "{edge.label}"{protocol})' in output


def test_c4_container_keeps_containers_inside_the_single_boundary():
    model = EXAMPLES["c4_container"]
    lines = lines_of(model)
    start = lines.index('  System_Boundary(pedidos, "Sistema de pedidos") {')
    end = lines.index("  }")

    inside = {re.match(r"\s+\w+\((\w+),", line).group(1) for line in lines[start + 1 : end]}
    assert inside == {node.id for node in model.nodes if node.is_container}
    assert "System_Ext(pagamento" in "\n".join(lines[:start])
    assert "Person(cliente" in "\n".join(lines[:start])


def test_c4_macro_follows_type_and_external_flag():
    output = to_mermaid(EXAMPLES["c4_container"])

    for expected in (
        "Person(cliente,",
        "System_Ext(erp,",
        "Container(api,",
        "ContainerQueue(fila,",
        "ContainerDb(banco,",
    ):
        assert expected in output


def test_workflow_numbers_every_edge_in_step_order():
    model = EXAMPLES["workflow"]
    shuffled = model.model_copy(update={"edges": list(reversed(model.edges))})
    lines = lines_of(shuffled)

    assert lines[3] == "flowchart TD"
    edge_lines = [line for line in lines if "-->" in line]
    steps = [int(re.search(r'\|"(\d+)', line).group(1)) for line in edge_lines]
    assert steps == list(range(1, len(model.edges) + 1))
    assert '  _end(["Pedido entregue"])' in lines
    assert '  valido{"Pedido válido?"}' in lines
    assert '  valido -->|"4. não"| rejeitar' in lines
    assert to_mermaid(shuffled) == to_mermaid(model)


def test_sequence_has_participants_and_every_message_in_order():
    model = EXAMPLES["sequence"]
    lines = lines_of(model)

    assert lines[3:5] == ["sequenceDiagram", "  autonumber"]
    assert "  actor cliente as Cliente" in lines
    assert "  participant banco as Banco de pedidos" in lines
    arrows = {"sync": "->>", "async": "-)", "return": "-->>"}
    position = 0
    for message in messages(model.steps):
        expected = f"{message.source}{arrows[message.type]}{message.target}: {message.label}"
        found = next(i for i in range(position, len(lines)) if lines[i].strip() == expected)
        position = found + 1


def test_sequence_blocks_wrap_their_messages():
    lines = [line.strip() for line in lines_of(EXAMPLES["sequence"])]
    loop = lines.index("loop para cada item")
    alt = lines.index("alt aprovado")
    other = lines.index("else recusado")

    assert lines[loop + 1 : loop + 3] == ["api->>banco: Reserva estoque", "end"]
    assert lines[alt + 1] == "pagamento-->>api: Autorizado"
    assert lines[other + 1 : other + 4] == [
        "pagamento-->>api: Recusado",
        "api->>banco: Cancela o pedido",
        "end",
    ]


@pytest.mark.parametrize("kind", list(EXAMPLES))
def test_same_input_gives_the_same_bytes(kind):
    model = EXAMPLES[kind]
    rebuilt = DIAGRAM_ADAPTER.validate_json(DIAGRAM_ADAPTER.dump_json(model))

    assert to_mermaid(rebuilt).encode() == to_mermaid(model).encode()
