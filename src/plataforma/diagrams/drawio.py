"""`DiagramModel` em XML do draw.io (`mxfile`, sem compressão).

Ids de célula: o próprio id do modelo para nós, grupos e participantes; `origem-destino` (com
`-2`, `-3`... nas repetidas) para arestas; `msg-N`, `loop-N` e `alt-N` na sequência. Como id do
modelo não tem hífen nem começa por dígito, nenhum desses colide com outro nem com as células
raiz `0` e `1`. Os estilos de ícone AWS, de grupo e de C4 são os da biblioteca do draw.io.
"""

import html
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import count

from plataforma.diagrams.layout import MARGIN, Box, Direction, Rect, detours, layered
from plataforma.diagrams.model import (
    Alt,
    C4ContainerDiagram,
    C4ContextDiagram,
    C4Element,
    CloudGroup,
    CloudNode,
    DiagramModel,
    Edge,
    InfraCloudDiagram,
    InfraNode,
    InfraOnpremDiagram,
    Loop,
    Message,
    OnpremGroup,
    SequenceDiagram,
    Step,
    WorkflowDiagram,
    messages,
)

EDGE_STYLE = "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;fontSize=11;"
GROUP_STYLE = (
    "container=1;collapsible=0;recursiveResize=0;html=1;whiteSpace=wrap;verticalAlign=top;"
    "align=left;fontSize=12;"
)
_AWS_GROUP = "shape=mxgraph.aws4.group;spacingLeft=30;grIcon=mxgraph.aws4."
_GENERIC_GROUP = (
    "rounded=1;arcSize=4;fillColor=none;strokeColor=#879196;dashed=1;fontColor=#545B64;"
)
GROUP_STYLES = {
    "account": _AWS_GROUP + "group_account;strokeColor=#CD2264;fillColor=none;fontColor=#CD2264;",
    "region": _AWS_GROUP
    + "group_region;strokeColor=#00A4A6;fillColor=none;fontColor=#147EBA;dashed=1;",
    "availability_zone": "fillColor=none;strokeColor=#147EBA;dashed=1;fontColor=#147EBA;",
    "vpc": _AWS_GROUP + "group_vpc2;strokeColor=#8C4FFF;fillColor=none;fontColor=#AAB7B8;",
    "subnet": _AWS_GROUP
    + "group_security_group;grStroke=0;strokeColor=#00A4A6;fillColor=#E6F6F7;fontColor=#147EBA;",
    "datacenter": _AWS_GROUP
    + "group_corporate_data_center;strokeColor=#7D8998;fillColor=none;fontColor=#5A6C86;",
    "zone": "fillColor=none;strokeColor=#DD344C;dashed=1;fontColor=#DD344C;",
    "network": "fillColor=none;strokeColor=#147EBA;dashed=1;fontColor=#147EBA;",
    "rack": "fillColor=#F5F5F5;strokeColor=#666666;fontColor=#333333;",
    "cluster": "rounded=1;arcSize=6;fillColor=none;strokeColor=#D86613;dashed=1;fontColor=#D86613;",
    "generic": _GENERIC_GROUP,
}

AWS_RESOURCE = (
    "sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;strokeColor=#ffffff;"
    "dashed=0;verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=12;"
    "fontStyle=0;aspect=fixed;shape=mxgraph.aws4.resourceIcon;"
)
AWS_ICONS = {
    "compute": ("ec2", "#ED7100"),
    "container": ("ecs", "#ED7100"),
    "function": ("lambda", "#ED7100"),
    "database": ("rds", "#C925D1"),
    "cache": ("elasticache", "#C925D1"),
    "storage": ("s3", "#7AA116"),
    "queue": ("sqs", "#E7157B"),
    "api_gateway": ("api_gateway", "#E7157B"),
    "monitoring": ("cloudwatch_2", "#E7157B"),
    "load_balancer": ("elastic_load_balancing", "#8C4FFF"),
    "cdn": ("cloudfront", "#8C4FFF"),
    "dns": ("route_53", "#8C4FFF"),
    "network": ("vpc", "#8C4FFF"),
    "firewall": ("waf", "#DD344C"),
    "identity": ("cognito", "#DD344C"),
}
_BOX = "whiteSpace=wrap;html=1;"
_CYLINDER = "shape=cylinder3;boundedLbl=1;size=12;" + _BOX
FALLBACK_STYLES = {
    "user": "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;"
    "outlineConnect=0;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "external": "ellipse;shape=cloud;" + _BOX + "fillColor=#f5f5f5;strokeColor=#666666;",
    "database": _CYLINDER + "fillColor=#e1d5e7;strokeColor=#9673a6;",
    "cache": _CYLINDER + "fillColor=#ffe6cc;strokeColor=#d79b00;",
    "storage": _CYLINDER + "fillColor=#d5e8d4;strokeColor=#82b366;",
    "queue": "shape=process;backgroundOutline=1;" + _BOX + "fillColor=#fff2cc;strokeColor=#d6b656;",
    "firewall": _BOX + "fillColor=#f8cecc;strokeColor=#b85450;",
}
FALLBACK_STYLE = "rounded=1;arcSize=10;" + _BOX + "fillColor=#dae8fc;strokeColor=#6c8ebf;"

_C4_BOX = "rounded=1;whiteSpace=wrap;html=1;labelBackgroundColor=none;fontColor=#ffffff;"
_C4_DATA = (
    "shape=cylinder3;size=15;whiteSpace=wrap;html=1;boundedLbl=1;rounded=0;"
    "labelBackgroundColor=none;fillColor=#23A2D9;fontSize=12;fontColor=#ffffff;align=center;"
    "strokeColor=#0E7DAD;"
)
_C4_PERSON = (
    "html=1;fontSize=11;dashed=0;whiteSpace=wrap;fontColor=#ffffff;shape=mxgraph.c4.person2;"
)
C4_STYLES = {
    ("person", False): _C4_PERSON + "fillColor=#083F75;strokeColor=#06315C;align=center;",
    ("person", True): _C4_PERSON + "fillColor=#6C6477;strokeColor=#4D4D4D;align=center;",
    ("system", False): _C4_BOX + "fillColor=#1061B0;align=center;arcSize=10;strokeColor=#0D5091;",
    ("system", True): _C4_BOX + "fillColor=#8C8496;align=center;arcSize=10;strokeColor=#736782;",
    ("container", False): _C4_BOX
    + "fontSize=11;fillColor=#23A2D9;align=center;arcSize=10;strokeColor=#0E7DAD;",
    ("database", False): _C4_DATA,
    ("queue", False): _C4_DATA + "direction=south;",
}
C4_BOUNDARY_STYLE = (
    "rounded=1;fontSize=11;whiteSpace=wrap;html=1;dashed=1;arcSize=20;fillColor=none;"
    "strokeColor=#666666;fontColor=#333333;labelBackgroundColor=none;align=left;"
    "verticalAlign=top;spacing=10;dashPattern=8 4;container=1;collapsible=0;recursiveResize=0;"
)
C4_EDGE_STYLE = (
    "endArrow=blockThin;html=1;fontSize=10;fontColor=#404040;strokeWidth=1;endFill=1;"
    "strokeColor=#828282;endSize=14;startSize=14;rounded=0;edgeStyle=orthogonalEdgeStyle;"
)
C4_SIZES = {
    "person": (200, 180),
    "system": (240, 120),
    "container": (240, 120),
    "database": (240, 120),
    "queue": (240, 120),
}
C4_TYPE_NAMES = {"person": "Pessoa", "system": "Sistema de software"}

WORKFLOW_SHAPES = {
    "start": ("rounded=1;arcSize=50;" + _BOX + "fillColor=#d5e8d4;strokeColor=#82b366;", (160, 50)),
    "end": ("rounded=1;arcSize=50;" + _BOX + "fillColor=#f8cecc;strokeColor=#b85450;", (160, 50)),
    "task": ("rounded=1;arcSize=10;" + _BOX + "fillColor=#dae8fc;strokeColor=#6c8ebf;", (160, 60)),
    "decision": ("rhombus;" + _BOX + "fillColor=#fff2cc;strokeColor=#d6b656;", (160, 100)),
}

LIFELINE_STYLE = (
    "shape=umlLifeline;perimeter=lifelinePerimeter;whiteSpace=wrap;html=1;container=0;"
    "dropTarget=0;collapsible=0;recursiveResize=0;outlineConnect=0;portConstraint=eastwest;"
    "size=50;"
)
LIFELINE_KINDS = {
    "person": "participant=umlActor;verticalAlign=top;spacingTop=50;whiteSpace=nowrap;"
    "labelBackgroundColor=#ffffff;",
    "system": "fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "database": "fillColor=#e1d5e7;strokeColor=#9673a6;",
    "queue": "fillColor=#fff2cc;strokeColor=#d6b656;",
}
MESSAGE_STYLES = {
    "sync": "html=1;verticalAlign=bottom;endArrow=block;endFill=1;",
    "async": "html=1;verticalAlign=bottom;endArrow=open;endFill=0;",
    "return": "html=1;verticalAlign=bottom;endArrow=open;endFill=0;dashed=1;",
}
FRAME_STYLE = "shape=umlFrame;whiteSpace=wrap;html=1;pointerEvents=0;width=50;height=24;"
CONDITION_STYLE = "text;html=1;align=left;verticalAlign=middle;fontStyle=2;"
SEPARATOR_STYLE = "line;html=1;dashed=1;strokeWidth=1;"
LIFELINE_WIDTH = 140
ACTOR_WIDTH = 30
LIFELINE_GAP = 60
LIFELINE_HEAD = 50
ROW = 40
SELF_ROW = 60
BLOCK_HEAD = 30
BLOCK_TAIL = 10
SELF_LOOP = 40


@dataclass(frozen=True)
class Shape:
    style: str
    size: tuple[int, int]
    label_below: bool = False

    @property
    def footprint(self) -> tuple[int, int]:
        width, height = self.size
        return (max(width, 140), height + 50) if self.label_below else self.size

    def place(self, area: Rect) -> Rect:
        width, height = self.size
        return Rect(area.x + (area.width - width) // 2, area.y, width, height)


def _html(value: str) -> str:
    return html.escape(value, quote=False).replace("\n", "<br>")


def _vertex(cell_id: str, value: str, style: str, rect: Rect, parent: str = "1") -> ET.Element:
    cell = ET.Element("mxCell", id=cell_id, value=value, style=style, vertex="1", parent=parent)
    ET.SubElement(
        cell,
        "mxGeometry",
        {
            "x": str(rect.x),
            "y": str(rect.y),
            "width": str(rect.width),
            "height": str(rect.height),
            "as": "geometry",
        },
    )
    return cell


def _edge(
    cell_id: str,
    value: str,
    style: str,
    source: str,
    target: str,
    points: Sequence[tuple[int, int]] = (),
) -> ET.Element:
    cell = ET.Element(
        "mxCell",
        id=cell_id,
        value=value,
        style=style,
        edge="1",
        parent="1",
        source=source,
        target=target,
    )
    geometry = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
    if points:
        array = ET.SubElement(geometry, "Array", {"as": "points"})
        for x, y in points:
            ET.SubElement(array, "mxPoint", x=str(x), y=str(y))
    return cell


def _edge_ids(edges: Sequence[Edge]) -> list[str]:
    seen: Counter[str] = Counter()
    ids: list[str] = []
    for edge in edges:
        base = f"{edge.source}-{edge.target}"
        seen[base] += 1
        ids.append(base if seen[base] == 1 else f"{base}-{seen[base]}")
    return ids


def _caption(edge: Edge) -> str:
    return _html(edge.caption or "")


def _edges(
    edges: Sequence[Edge],
    boxes: Sequence[Box],
    rects: dict[str, Rect],
    direction: Direction,
    style: str,
    value: Callable[[Edge], str] = _caption,
) -> list[ET.Element]:
    routes = detours(boxes, rects, [(edge.source, edge.target) for edge in edges], direction)
    cells = []
    for index, (cell_id, edge) in enumerate(zip(_edge_ids(edges), edges, strict=True)):
        route = routes.get(index)
        extra, points = "", ()
        if route:
            (exit_x, exit_y), (entry_x, entry_y) = route.exit, route.entry
            extra = (
                f"exitX={exit_x:g};exitY={exit_y:g};exitPerimeter=0;"
                f"entryX={entry_x:g};entryY={entry_y:g};entryPerimeter=0;"
            )
            points = route.points
        cells.append(_edge(cell_id, value(edge), style + extra, edge.source, edge.target, points))
    return cells


def _infra_shape(node: InfraNode) -> Shape:
    provider = node.provider if isinstance(node, CloudNode) else None
    icon, color = AWS_ICONS.get(node.type, (None, "#232F3E"))
    if node.icon and node.icon.startswith("mxgraph.aws4."):
        return Shape(f"{AWS_RESOURCE}fillColor={color};resIcon={node.icon};", (60, 60), True)
    if node.icon:
        return Shape(f"shape={node.icon};{_BOX}verticalLabelPosition=bottom;", (60, 60), True)
    if provider == "aws" and icon:
        return Shape(
            f"{AWS_RESOURCE}fillColor={color};resIcon=mxgraph.aws4.{icon};", (60, 60), True
        )
    if node.type == "user":
        return Shape(FALLBACK_STYLES["user"], (30, 60), True)
    return Shape(FALLBACK_STYLES.get(node.type, FALLBACK_STYLE), (160, 70))


def _depth(group: CloudGroup | OnpremGroup, parents: dict[str, str | None]) -> int:
    depth, current = 0, group.parent
    while current is not None:
        depth, current = depth + 1, parents[current]
    return depth


def _infra(model: InfraCloudDiagram | InfraOnpremDiagram) -> list[ET.Element]:
    shapes = {node.id: _infra_shape(node) for node in model.nodes}
    boxes = [
        *(Box(group.id, group.parent) for group in model.groups),
        *(Box(node.id, node.group, shapes[node.id].footprint) for node in model.nodes),
    ]
    rects = layered(boxes, [(edge.source, edge.target) for edge in model.edges], "LR")
    parents = {group.id: group.parent for group in model.groups}
    groups = sorted(model.groups, key=lambda group: _depth(group, parents))
    return [
        *(
            _vertex(
                group.id,
                _html(group.label),
                GROUP_STYLE + GROUP_STYLES[group.type],
                rects[group.id],
                group.parent or "1",
            )
            for group in groups
        ),
        *(
            _vertex(
                node.id,
                _html(node.caption),
                shapes[node.id].style,
                shapes[node.id].place(rects[node.id]),
                node.group or "1",
            )
            for node in model.nodes
        ),
        *_edges(model.edges, boxes, rects, "LR", EDGE_STYLE),
    ]


def _c4_value(element: C4Element) -> str:
    kind = C4_TYPE_NAMES.get(element.type, "Contêiner")
    if element.technology and element.is_container:
        kind = f"{kind}: {_html(element.technology)}"
    value = f"<b>{_html(element.label)}</b><br>[{kind}]"
    if element.description:
        value += f'<br><br><font style="font-size: 11px">{_html(element.description)}</font>'
    return value


def _c4_edge_value(edge: Edge) -> str:
    value = _html(edge.label or "")
    return f"{value}<br>[{_html(edge.protocol)}]" if edge.protocol else value


def _c4(model: C4ContextDiagram | C4ContainerDiagram) -> list[ET.Element]:
    system = model.system if isinstance(model, C4ContainerDiagram) else None

    def parent(node: C4Element) -> str | None:
        return system.id if system and node.is_container else None

    boxes = [Box(node.id, parent(node), C4_SIZES[node.type]) for node in model.nodes]
    if system:
        boxes.insert(0, Box(system.id, None))
    rects = layered(boxes, [(edge.source, edge.target) for edge in model.edges], "TB")
    cells = []
    if system:
        value = f"<b>{_html(system.label)}</b><br>[{C4_TYPE_NAMES['system']}]"
        cells.append(_vertex(system.id, value, C4_BOUNDARY_STYLE, rects[system.id]))
    cells.extend(
        _vertex(
            node.id,
            _c4_value(node),
            C4_STYLES[(node.type, node.external)],
            rects[node.id],
            parent(node) or "1",
        )
        for node in model.nodes
    )
    cells.extend(_edges(model.edges, boxes, rects, "TB", C4_EDGE_STYLE, _c4_edge_value))
    return cells


def _workflow(model: WorkflowDiagram) -> list[ET.Element]:
    shapes = {node.id: WORKFLOW_SHAPES[node.type] for node in model.nodes}
    edges = sorted(model.edges, key=lambda edge: edge.step)
    boxes = [Box(node.id, None, shapes[node.id][1]) for node in model.nodes]
    rects = layered(boxes, [(edge.source, edge.target) for edge in edges], "TB")
    return [
        *(
            _vertex(node.id, _html(node.label), shapes[node.id][0], rects[node.id])
            for node in model.nodes
        ),
        *_edges(edges, boxes, rects, "TB", EDGE_STYLE),
    ]


def _sequence(model: SequenceDiagram) -> list[ET.Element]:
    column = {p.id: index for index, p in enumerate(model.participants)}

    def center(participant_id: str) -> int:
        return (
            MARGIN + column[participant_id] * (LIFELINE_WIDTH + LIFELINE_GAP) + LIFELINE_WIDTH // 2
        )

    frames: list[ET.Element] = []
    arrows: list[ET.Element] = []
    numbers, blocks = count(1), count(1)
    cursor = MARGIN + LIFELINE_HEAD + 20

    def message(step: Message) -> None:
        nonlocal cursor
        number = next(numbers)
        style = MESSAGE_STYLES[step.type]
        top = cursor + 25 - MARGIN
        if step.source == step.target:
            bottom = top + 20
            x = center(step.source) + SELF_LOOP
            style += (
                f"exitX=0.5;exitY=0;exitDy={top};exitPerimeter=0;"
                f"entryX=0.5;entryY=0;entryDy={bottom};entryPerimeter=0;"
            )
            points = [(x, top + MARGIN), (x, bottom + MARGIN)]
            cursor += SELF_ROW
        else:
            style += (
                f"exitX=0.5;exitY=0;exitDy={top};exitPerimeter=0;"
                f"entryX=0.5;entryY=0;entryDy={top};entryPerimeter=0;"
            )
            points = []
            cursor += ROW
        value = _html(f"{number}. {step.label}")
        arrows.append(_edge(f"msg-{number}", value, style, step.source, step.target, points))

    def block(kind: str, branches: list[tuple[str, Sequence[Step]]], depth: int) -> None:
        nonlocal cursor
        frame_id = f"{kind}-{next(blocks)}"
        involved = [
            center(m.source if side == 0 else m.target)
            for _, inner in branches
            for m in messages(inner)
            for side in (0, 1)
        ]
        left = min(involved) - LIFELINE_WIDTH // 2 + 10 * depth
        right = max(involved) + LIFELINE_WIDTH // 2 - 10 * depth
        start = cursor
        frame = _vertex(frame_id, kind, FRAME_STYLE, Rect(left, start, right - left, 0))
        frames.append(frame)
        for index, (condition, inner) in enumerate(branches, start=1):
            if index > 1:
                separator = Rect(left, cursor - 5, right - left, 10)
                frames.append(_vertex(f"{frame_id}-else-{index}", "", SEPARATOR_STYLE, separator))
            text = Rect(left + 55, cursor + 2, right - left - 60, 20)
            frames.append(
                _vertex(f"{frame_id}-cond-{index}", _html(f"[{condition}]"), CONDITION_STYLE, text)
            )
            cursor += BLOCK_HEAD
            walk(inner, depth + 1)
        cursor += BLOCK_TAIL
        frame.find("mxGeometry").set("height", str(cursor - start))

    def walk(steps: Sequence[Step], depth: int) -> None:
        for step in steps:
            match step:
                case Message():
                    message(step)
                case Loop():
                    block("loop", [(step.condition, step.steps)], depth)
                case Alt():
                    block("alt", [(b.condition, b.steps) for b in step.branches], depth)

    walk(model.steps, 0)
    height = cursor + 20 - MARGIN
    widths = {"person": ACTOR_WIDTH} | dict.fromkeys(
        ("system", "database", "queue"), LIFELINE_WIDTH
    )
    lifelines = [
        _vertex(
            p.id,
            _html(p.label),
            LIFELINE_STYLE + LIFELINE_KINDS[p.type],
            Rect(center(p.id) - widths[p.type] // 2, MARGIN, widths[p.type], height),
        )
        for p in model.participants
    ]
    return [*lifelines, *frames, *arrows]


def to_drawio(model: DiagramModel) -> str:
    match model:
        case InfraCloudDiagram() | InfraOnpremDiagram():
            cells = _infra(model)
        case C4ContextDiagram() | C4ContainerDiagram():
            cells = _c4(model)
        case WorkflowDiagram():
            cells = _workflow(model)
        case SequenceDiagram():
            cells = _sequence(model)
    document = ET.Element("mxfile", host="plataforma")
    diagram = ET.SubElement(document, "diagram", id=model.kind, name=model.title)
    graph = ET.SubElement(
        diagram,
        "mxGraphModel",
        grid="1",
        gridSize="10",
        guides="1",
        tooltips="1",
        connect="1",
        arrows="1",
        fold="1",
        page="0",
        pageScale="1",
        math="0",
        shadow="0",
    )
    root = ET.SubElement(graph, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")
    root.extend(cells)
    ET.indent(document, space="  ")
    return ET.tostring(document, encoding="unicode") + "\n"
