"""Texto legível de um diagrama: o que as regras do agente leem como seção do artefato."""

from collections.abc import Iterator, Sequence

from plataforma.diagrams.model import (
    Alt,
    C4ContainerDiagram,
    C4ContextDiagram,
    C4Element,
    DiagramModel,
    Edge,
    InfraCloudDiagram,
    InfraOnpremDiagram,
    Loop,
    Message,
    SequenceDiagram,
    Step,
    WorkflowDiagram,
)

MESSAGE_TYPES = {"sync": "síncrona", "async": "assíncrona", "return": "retorno"}


def _details(*parts: str | None) -> str:
    return ", ".join(part for part in parts if part)


def _block(title: str, lines: list[str]) -> list[str]:
    return [title, *lines] if lines else []


def _edges(title: str, edges: Sequence[Edge], labels: dict[str, str]) -> list[str]:
    def line(edge: Edge) -> str:
        caption = f": {edge.caption}" if edge.caption else ""
        return f"- {labels[edge.source]} -> {labels[edge.target]}{caption}"

    return _block(title, [line(edge) for edge in edges])


def _infra(model: InfraCloudDiagram | InfraOnpremDiagram) -> list[str]:
    groups = {group.id: group.label for group in model.groups}
    labels = {node.id: node.label for node in model.nodes}

    def where(parent: str | None, word: str) -> str:
        return f" {word} {groups[parent]}" if parent else ""

    def node_line(node) -> str:
        provider = getattr(node, "provider", None)
        details = _details(node.type, node.technology, provider)
        return f"- {node.label} ({details}){where(node.group, 'em')}"

    def group_line(group) -> str:
        return f"- {group.label} ({group.type}){where(group.parent, 'dentro de')}"

    return [
        *_block("Grupos:", [group_line(group) for group in model.groups]),
        "Nós:",
        *(node_line(node) for node in model.nodes),
        *_edges("Conexões:", model.edges, labels),
    ]


def _c4_line(element: C4Element) -> str:
    details = _details(element.type, "externo" if element.external else None, element.technology)
    description = f": {element.description}" if element.description else ""
    return f"- {element.label} ({details}){description}"


def _c4(model: C4ContextDiagram | C4ContainerDiagram) -> list[str]:
    labels = {node.id: node.label for node in model.nodes}
    boundary: list[str] = []
    if isinstance(model, C4ContainerDiagram):
        system = model.system
        description = f": {system.description}" if system.description else ""
        boundary = [f"Fronteira do sistema: {system.label}{description}"]
    return [
        *boundary,
        "Elementos:",
        *(_c4_line(node) for node in model.nodes),
        *_edges("Relações:", model.edges, labels),
    ]


def _workflow(model: WorkflowDiagram) -> list[str]:
    labels = {node.id: node.label for node in model.nodes}

    def step_line(edge) -> str:
        caption = f": {edge.label}" if edge.label else ""
        protocol = f" ({edge.protocol})" if edge.protocol else ""
        return f"{edge.step}. {labels[edge.source]} -> {labels[edge.target]}{caption}{protocol}"

    return [
        "Nós:",
        *(f"- {node.label} ({node.type})" for node in model.nodes),
        "Passos:",
        *(step_line(edge) for edge in sorted(model.edges, key=lambda edge: edge.step)),
    ]


def _sequence(model: SequenceDiagram) -> list[str]:
    labels = {participant.id: participant.label for participant in model.participants}
    numbers = iter(range(1, 10_000))

    def steps(items: Sequence[Step], depth: int) -> Iterator[str]:
        pad = "  " * depth
        for step in items:
            match step:
                case Message():
                    yield (
                        f"{pad}{next(numbers)}. {labels[step.source]} -> {labels[step.target]}: "
                        f"{step.label} ({MESSAGE_TYPES[step.type]})"
                    )
                case Loop():
                    yield f"{pad}repetição ({step.condition}):"
                    yield from steps(step.steps, depth + 1)
                case Alt():
                    for index, branch in enumerate(step.branches):
                        yield f"{pad}{'se' if index == 0 else 'senão, se'} {branch.condition}:"
                        yield from steps(branch.steps, depth + 1)

    return [
        "Participantes:",
        *(f"- {p.label} ({p.type})" for p in model.participants),
        "Mensagens:",
        *steps(model.steps, 0),
    ]


def to_text(model: DiagramModel) -> str:
    """Título, elementos e ligações em linhas de texto, com rótulos em vez de ids. Workflow
    em ordem de passo; sequência numerada como no `autonumber` do Mermaid."""
    match model:
        case InfraCloudDiagram() | InfraOnpremDiagram():
            lines = _infra(model)
        case C4ContextDiagram() | C4ContainerDiagram():
            lines = _c4(model)
        case WorkflowDiagram():
            lines = _workflow(model)
        case SequenceDiagram():
            lines = _sequence(model)
    return "\n".join([f"Título: {model.title}", *lines])
