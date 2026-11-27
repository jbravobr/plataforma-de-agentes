"""Modelo estruturado de diagrama: a fonte de verdade.

O gerador produz um `DiagramModel`; Mermaid e draw.io saem dele por código. Cada `kind` tem a
sua classe, então o tipo já restringe o que cabe; o que o tipo não alcança (referências,
numeração, ciclos) é conferido no validador e recusado com uma linha por problema.
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, TypeAdapter, model_validator

from plataforma.domain import Frozen

ElementId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
DrawioIcon = Annotated[str, StringConstraints(pattern=r"^mxgraph(\.[A-Za-z0-9_]+)+$")]

DiagramKind = Literal[
    "infra_cloud", "infra_onprem", "c4_context", "c4_container", "workflow", "sequence"
]
InfraNodeType = Literal[
    "user",
    "external",
    "dns",
    "cdn",
    "load_balancer",
    "api_gateway",
    "firewall",
    "network",
    "compute",
    "container",
    "function",
    "database",
    "cache",
    "queue",
    "storage",
    "identity",
    "monitoring",
]
Provider = Literal["aws", "azure", "gcp"]
CloudGroupType = Literal["account", "region", "availability_zone", "vpc", "subnet", "generic"]
OnpremGroupType = Literal["datacenter", "zone", "network", "rack", "cluster", "generic"]
C4Type = Literal["person", "system", "container", "database", "queue"]
WorkflowNodeType = Literal["start", "end", "task", "decision"]
ParticipantType = Literal["person", "system", "database", "queue"]
MessageType = Literal["sync", "async", "return"]

C4_CONTAINER_TYPES = frozenset({"container", "database", "queue"})


class Edge(Frozen):
    source: ElementId
    target: ElementId
    label: Text | None = None
    protocol: Text | None = None

    @property
    def caption(self) -> str | None:
        if self.label and self.protocol:
            return f"{self.label} ({self.protocol})"
        return self.label or self.protocol


class NumberedEdge(Edge):
    step: int = Field(ge=1)

    @property
    def caption(self) -> str:
        text = super().caption
        return f"{self.step}. {text}" if text else str(self.step)


class InfraNode(Frozen):
    id: ElementId
    label: Text
    type: InfraNodeType
    technology: Text | None = None
    group: ElementId | None = None
    icon: DrawioIcon | None = Field(
        default=None, description="Ícone do draw.io, ex.: mxgraph.aws4.dynamodb."
    )

    @property
    def caption(self) -> str:
        return f"{self.label}\n{self.technology}" if self.technology else self.label


class CloudNode(InfraNode):
    provider: Provider | None = None


class CloudGroup(Frozen):
    id: ElementId
    label: Text
    type: CloudGroupType = "generic"
    parent: ElementId | None = None


class OnpremGroup(Frozen):
    id: ElementId
    label: Text
    type: OnpremGroupType = "generic"
    parent: ElementId | None = None


class C4Element(Frozen):
    id: ElementId
    label: Text
    type: C4Type
    description: Text | None = None
    technology: Text | None = None
    external: bool = False

    @property
    def is_container(self) -> bool:
        return self.type in C4_CONTAINER_TYPES


class C4Boundary(Frozen):
    id: ElementId
    label: Text
    description: Text | None = None


class WorkflowNode(Frozen):
    id: ElementId
    label: Text
    type: WorkflowNodeType = "task"


class Participant(Frozen):
    id: ElementId
    label: Text
    type: ParticipantType = "system"


class Message(Frozen):
    kind: Literal["message"]
    source: ElementId
    target: ElementId
    label: Text
    type: MessageType = "sync"


class Branch(Frozen):
    condition: Text
    steps: list["Step"] = Field(min_length=1)


class Loop(Frozen):
    kind: Literal["loop"]
    condition: Text
    steps: list["Step"] = Field(min_length=1)


class Alt(Frozen):
    kind: Literal["alt"]
    branches: list[Branch] = Field(min_length=1)


Step = Annotated[Message | Loop | Alt, Field(discriminator="kind")]
Branch.model_rebuild()
Loop.model_rebuild()


def messages(steps: Sequence[Step]) -> Iterator[Message]:
    """As mensagens na ordem em que acontecem, entrando nos blocos."""
    for step in steps:
        match step:
            case Message():
                yield step
            case Loop():
                yield from messages(step.steps)
            case Alt():
                for branch in step.branches:
                    yield from messages(branch.steps)


def _repeated(ids: Sequence[str]) -> list[str]:
    return [
        f"id '{element}' aparece {count} vezes; cada id vale para um só elemento do diagrama"
        for element, count in Counter(ids).items()
        if count > 1
    ]


def _edge_problems(edges: Sequence[Edge], node_ids: set[str]) -> list[str]:
    return [
        f"aresta {index} ({edge.source} -> {edge.target}): {end} '{ref}' não é um nó declarado"
        for index, edge in enumerate(edges, start=1)
        for end, ref in (("origem", edge.source), ("destino", edge.target))
        if ref not in node_ids
    ]


def _cycles(parent: dict[str, str | None]) -> list[str]:
    found: list[str] = []
    seen: set[frozenset[str]] = set()
    for start in parent:
        path: list[str] = []
        current: str | None = start
        while current in parent and current not in path:
            path.append(current)
            current = parent[current]
        if current in path:
            cycle = path[path.index(current) :]
            if frozenset(cycle) not in seen:
                seen.add(frozenset(cycle))
                found.append("grupos em ciclo: " + " -> ".join([*cycle, current]))
    return found


def _group_problems(
    groups: Sequence[CloudGroup | OnpremGroup], nodes: Sequence[InfraNode]
) -> list[str]:
    group_ids = {group.id for group in groups}
    return [
        *(
            f"grupo '{group.id}': pai '{group.parent}' não é um grupo declarado"
            for group in groups
            if group.parent is not None and group.parent not in group_ids
        ),
        *(
            f"nó '{node.id}': grupo '{node.group}' não é um grupo declarado"
            for node in nodes
            if node.group is not None and node.group not in group_ids
        ),
        *_cycles({group.id: group.parent for group in groups}),
    ]


def _infra_problems(
    nodes: Sequence[InfraNode], groups: Sequence[CloudGroup | OnpremGroup], edges: Sequence[Edge]
) -> list[str]:
    return [
        *_repeated([*(n.id for n in nodes), *(g.id for g in groups)]),
        *_group_problems(groups, nodes),
        *_edge_problems(edges, {n.id for n in nodes}),
    ]


def _step_problems(edges: Sequence[NumberedEdge]) -> list[str]:
    counts = Counter(edge.step for edge in edges)
    repeated = [
        f"passo {step} repetido em "
        + ", ".join(f"{e.source} -> {e.target}" for e in edges if e.step == step)
        for step, count in sorted(counts.items())
        if count > 1
    ]
    total = len(edges)
    missing = [
        f"falta o passo {step}; os passos vão de 1 a {total}, um por aresta"
        for step in range(1, total + 1)
        if step not in counts
    ]
    return repeated + missing


def _message_problems(steps: Sequence[Step], participant_ids: set[str]) -> list[str]:
    return [
        f"mensagem {index} ({message.source} -> {message.target}): "
        f"participante '{ref}' não declarado"
        for index, message in enumerate(messages(steps), start=1)
        for ref in dict.fromkeys((message.source, message.target))
        if ref not in participant_ids
    ]


class _Diagram(Frozen):
    def _problems(self) -> list[str]:
        raise NotImplementedError

    @model_validator(mode="after")
    def check_rules(self) -> Self:
        if problems := self._problems():
            raise ValueError("diagrama inválido:\n" + "\n".join(f"- {p}" for p in problems))
        return self


class InfraCloudDiagram(_Diagram):
    kind: Literal["infra_cloud"]
    title: Text
    nodes: list[CloudNode] = Field(min_length=1)
    groups: list[CloudGroup] = []
    edges: list[Edge] = []

    def _problems(self) -> list[str]:
        return _infra_problems(self.nodes, self.groups, self.edges)


class InfraOnpremDiagram(_Diagram):
    kind: Literal["infra_onprem"]
    title: Text
    nodes: list[InfraNode] = Field(min_length=1)
    groups: list[OnpremGroup] = []
    edges: list[Edge] = []

    def _problems(self) -> list[str]:
        return _infra_problems(self.nodes, self.groups, self.edges)


class C4ContextDiagram(_Diagram):
    """C4 nível 1: só pessoas e sistemas, externos ou não."""

    kind: Literal["c4_context"]
    title: Text
    nodes: list[C4Element] = Field(min_length=1)
    edges: list[Edge] = []

    def _problems(self) -> list[str]:
        return [
            *_repeated([n.id for n in self.nodes]),
            *(
                f"nó '{n.id}' é '{n.type}'; o C4 nível 1 (contexto) só aceita 'person' e 'system'"
                for n in self.nodes
                if n.type not in ("person", "system")
            ),
            *_edge_problems(self.edges, {n.id for n in self.nodes}),
        ]


class C4ContainerDiagram(_Diagram):
    """C4 nível 2: os contêineres ficam dentro da única fronteira `system`; pessoas e
    sistemas ficam fora dela."""

    kind: Literal["c4_container"]
    title: Text
    system: C4Boundary
    nodes: list[C4Element] = Field(min_length=1)
    edges: list[Edge] = []

    def _problems(self) -> list[str]:
        containers = [n for n in self.nodes if n.is_container]
        return [
            *_repeated([self.system.id, *(n.id for n in self.nodes)]),
            *(
                []
                if containers
                else [
                    f"o C4 nível 2 precisa de pelo menos um contêiner dentro da fronteira "
                    f"'{self.system.id}'"
                ]
            ),
            *(
                f"nó '{n.id}' é '{n.type}' e está marcado como externo; contêineres ficam "
                f"dentro da fronteira '{self.system.id}' (use um 'system' externo)"
                for n in containers
                if n.external
            ),
            *_edge_problems(self.edges, {n.id for n in self.nodes}),
        ]


class WorkflowDiagram(_Diagram):
    kind: Literal["workflow"]
    title: Text
    nodes: list[WorkflowNode] = Field(min_length=1)
    edges: list[NumberedEdge] = Field(min_length=1)

    def _problems(self) -> list[str]:
        return [
            *_repeated([n.id for n in self.nodes]),
            *_edge_problems(self.edges, {n.id for n in self.nodes}),
            *_step_problems(self.edges),
        ]


class SequenceDiagram(_Diagram):
    kind: Literal["sequence"]
    title: Text
    participants: list[Participant] = Field(min_length=1)
    steps: list[Step] = Field(min_length=1)

    def _problems(self) -> list[str]:
        return [
            *_repeated([p.id for p in self.participants]),
            *_message_problems(self.steps, {p.id for p in self.participants}),
        ]


DiagramModel = Annotated[
    InfraCloudDiagram
    | InfraOnpremDiagram
    | C4ContextDiagram
    | C4ContainerDiagram
    | WorkflowDiagram
    | SequenceDiagram,
    Field(discriminator="kind"),
]
DIAGRAM_ADAPTER: TypeAdapter[DiagramModel] = TypeAdapter(DiagramModel)
