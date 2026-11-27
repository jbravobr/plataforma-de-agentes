"""`DiagramModel` em código Mermaid.

Infra e workflow saem em flowchart (o `architecture-beta` não tem rótulo de aresta), C4 em
`C4Context`/`C4Container` e sequência em `sequenceDiagram`. Os escapes foram medidos com o
mermaid-cli 12.2.0 (mermaid 12.4.0): flowchart e sequência aceitam entidades `#código;`; o C4
não decodifica `#quot;` e quebra com `\\"`, e o `title` do C4 quebra com `#` ou `;`.
"""

import json
from collections.abc import Sequence

from plataforma.diagrams.model import (
    Alt,
    C4ContainerDiagram,
    C4ContextDiagram,
    C4Element,
    CloudGroup,
    DiagramModel,
    Edge,
    InfraCloudDiagram,
    InfraNode,
    InfraOnpremDiagram,
    Loop,
    Message,
    OnpremGroup,
    Participant,
    SequenceDiagram,
    Step,
    WorkflowDiagram,
    WorkflowNode,
)

INDENT = "  "

RESERVED = frozenset(
    {
        "end", "graph", "flowchart", "subgraph", "direction", "style", "linkstyle", "classdef",
        "class", "click", "call", "href", "default", "participant", "actor", "as", "loop", "alt",
        "else", "opt", "par", "and", "rect", "critical", "break", "note", "over", "left",
        "right", "of", "activate", "deactivate", "autonumber", "title", "box", "create",
        "destroy", "link", "links", "properties", "details",
    }
)  # fmt: skip

TEXT_ESCAPES = str.maketrans(
    {
        "#": "#35;",
        '"': "#quot;",
        "<": "#lt;",
        ">": "#gt;",
        "&": "#amp;",
        "|": "#124;",
        ";": "#59;",
        "%": "#37;",
        "`": "#96;",
        "\r": "",
        "\n": "<br/>",
    }
)
C4_ESCAPES = str.maketrans({'"': "'", "<": "&lt;", ">": "&gt;", "\r": "", "\n": "<br/>"})
C4_TITLE_ESCAPES = str.maketrans({"#": "＃", ";": ",", "\r": "", "\n": " "})

INFRA_SHAPES = {
    "user": ('(["', '"])'),
    "external": ('(["', '"])'),
    "database": ('[("', '")]'),
    "cache": ('[("', '")]'),
    "storage": ('[("', '")]'),
    "queue": ('>"', '"]'),
    "function": ('("', '")'),
}
WORKFLOW_SHAPES = {
    "start": ('(["', '"])'),
    "end": ('(["', '"])'),
    "task": ('["', '"]'),
    "decision": ('{"', '"}'),
}
C4_MACROS = {
    ("person", False): "Person",
    ("person", True): "Person_Ext",
    ("system", False): "System",
    ("system", True): "System_Ext",
    ("container", False): "Container",
    ("database", False): "ContainerDb",
    ("queue", False): "ContainerQueue",
}
ARROWS = {"sync": "->>", "async": "-)", "return": "-->>"}


def mermaid_id(element_id: str) -> str:
    """Id do modelo como id Mermaid; palavra reservada ganha `_` na frente, o que nunca colide
    porque id do modelo começa por letra."""
    return f"_{element_id}" if element_id.casefold() in RESERVED else element_id


def text(value: str) -> str:
    return value.translate(TEXT_ESCAPES)


def _c4_text(value: str | None) -> str:
    return '"' + (value or "").translate(C4_ESCAPES) + '"'


def _frontmatter(title: str) -> list[str]:
    return ["---", f"title: {json.dumps(title, ensure_ascii=False)}", "---"]


def _edge(edge: Edge) -> str:
    caption = edge.caption
    label = f'|"{text(caption)}"|' if caption else ""
    return f"{INDENT}{mermaid_id(edge.source)} -->{label} {mermaid_id(edge.target)}"


def _infra_node(node: InfraNode) -> str:
    opening, closing = INFRA_SHAPES.get(node.type, ('["', '"]'))
    return f"{mermaid_id(node.id)}{opening}{text(node.caption)}{closing}"


def _infra(model: InfraCloudDiagram | InfraOnpremDiagram) -> list[str]:
    groups: dict[str | None, list[CloudGroup | OnpremGroup]] = {}
    for group in model.groups:
        groups.setdefault(group.parent, []).append(group)
    nodes: dict[str | None, list[InfraNode]] = {}
    for node in model.nodes:
        nodes.setdefault(node.group, []).append(node)

    def inside(parent: str | None, depth: int) -> list[str]:
        pad = INDENT * depth
        lines: list[str] = []
        for group in groups.get(parent, []):
            lines.append(f'{pad}subgraph {mermaid_id(group.id)}["{text(group.label)}"]')
            lines.extend(inside(group.id, depth + 1))
            lines.append(f"{pad}end")
        lines.extend(pad + _infra_node(node) for node in nodes.get(parent, []))
        return lines

    return [
        *_frontmatter(model.title),
        "flowchart LR",
        *inside(None, 1),
        *(_edge(edge) for edge in model.edges),
    ]


def _workflow(model: WorkflowDiagram) -> list[str]:
    def node_line(node: WorkflowNode) -> str:
        opening, closing = WORKFLOW_SHAPES[node.type]
        return f"{INDENT}{mermaid_id(node.id)}{opening}{text(node.label)}{closing}"

    return [
        *_frontmatter(model.title),
        "flowchart TD",
        *(node_line(node) for node in model.nodes),
        *(_edge(edge) for edge in sorted(model.edges, key=lambda edge: edge.step)),
    ]


def _c4_element(element: C4Element) -> str:
    macro = C4_MACROS[(element.type, element.external)]
    details = [element.technology] if element.is_container else []
    args = [mermaid_id(element.id), *map(_c4_text, [element.label, *details, element.description])]
    return f"{macro}({', '.join(args)})"


def _c4_rel(edge: Edge) -> str:
    args = [mermaid_id(edge.source), mermaid_id(edge.target), _c4_text(edge.label)]
    if edge.protocol:
        args.append(_c4_text(edge.protocol))
    return f"{INDENT}Rel({', '.join(args)})"


def _c4_diagram(model: C4ContextDiagram | C4ContainerDiagram) -> list[str]:
    header = "C4Context" if isinstance(model, C4ContextDiagram) else "C4Container"
    outside = [node for node in model.nodes if not node.is_container]
    lines = [
        header,
        f"{INDENT}title {model.title.translate(C4_TITLE_ESCAPES)}",
        *(INDENT + _c4_element(node) for node in outside),
    ]
    if isinstance(model, C4ContainerDiagram):
        system = model.system
        lines.append(
            f"{INDENT}System_Boundary({mermaid_id(system.id)}, {_c4_text(system.label)}) {{"
        )
        lines.extend(INDENT * 2 + _c4_element(node) for node in model.nodes if node.is_container)
        lines.append(f"{INDENT}}}")
    lines.extend(_c4_rel(edge) for edge in model.edges)
    return lines


def _steps(steps: Sequence[Step], depth: int) -> list[str]:
    pad = INDENT * depth
    lines: list[str] = []
    for step in steps:
        match step:
            case Message():
                arrow = ARROWS[step.type]
                lines.append(
                    f"{pad}{mermaid_id(step.source)}{arrow}{mermaid_id(step.target)}: "
                    f"{text(step.label)}"
                )
            case Loop():
                lines.append(f"{pad}loop {text(step.condition)}")
                lines.extend(_steps(step.steps, depth + 1))
                lines.append(f"{pad}end")
            case Alt():
                for index, branch in enumerate(step.branches):
                    keyword = "alt" if index == 0 else "else"
                    lines.append(f"{pad}{keyword} {text(branch.condition)}")
                    lines.extend(_steps(branch.steps, depth + 1))
                lines.append(f"{pad}end")
    return lines


def _sequence(model: SequenceDiagram) -> list[str]:
    def declaration(participant: Participant) -> str:
        keyword = "actor" if participant.type == "person" else "participant"
        return f"{INDENT}{keyword} {mermaid_id(participant.id)} as {text(participant.label)}"

    return [
        *_frontmatter(model.title),
        "sequenceDiagram",
        f"{INDENT}autonumber",
        *(declaration(participant) for participant in model.participants),
        *_steps(model.steps, 1),
    ]


def to_mermaid(model: DiagramModel) -> str:
    match model:
        case InfraCloudDiagram() | InfraOnpremDiagram():
            lines = _infra(model)
        case C4ContextDiagram() | C4ContainerDiagram():
            lines = _c4_diagram(model)
        case WorkflowDiagram():
            lines = _workflow(model)
        case SequenceDiagram():
            lines = _sequence(model)
    return "\n".join(lines) + "\n"
