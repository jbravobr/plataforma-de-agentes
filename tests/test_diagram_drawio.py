import xml.etree.ElementTree as ET
from html import escape

import pytest

from plataforma.diagrams.drawio import to_drawio
from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.layout import Box, Group, Rect, detours, layered
from plataforma.diagrams.model import DIAGRAM_ADAPTER, messages


def cells_of(model):
    root = ET.fromstring(to_drawio(model))
    assert root.tag == "mxfile"
    [diagram] = root.findall("diagram")
    assert diagram.get("name") == model.title
    return diagram.find("mxGraphModel").find("root").findall("mxCell")


def geometry(cell):
    box = cell.find("mxGeometry")
    return Rect(*(int(box.get(key)) for key in ("x", "y", "width", "height")))


def by_id(model):
    return {cell.get("id"): cell for cell in cells_of(model)}


def edges_of(model):
    return [cell for cell in cells_of(model) if cell.get("edge") == "1"]


@pytest.mark.parametrize("kind", list(EXAMPLES))
def test_xml_is_well_formed_with_geometry_and_valid_references(kind):
    cells = cells_of(EXAMPLES[kind])
    ids = [cell.get("id") for cell in cells]

    assert ids[:2] == ["0", "1"]
    assert len(ids) == len(set(ids))
    seen = set()
    vertices = {cell.get("id") for cell in cells if cell.get("vertex") == "1"}
    for cell in cells:
        if cell.get("id") != "0":
            assert cell.get("parent") in seen, f"{cell.get('id')} antes do pai"
        seen.add(cell.get("id"))
        if cell.get("vertex") == "1":
            rect = geometry(cell)
            assert rect.width > 0 and rect.height > 0
        if cell.get("edge") == "1":
            assert cell.get("source") in vertices
            assert cell.get("target") in vertices
            assert cell.find("mxGeometry").get("relative") == "1"


@pytest.mark.parametrize("kind", ["infra_cloud", "infra_onprem"])
def test_infra_has_every_group_node_and_edge_nested_in_place(kind):
    model = EXAMPLES[kind]
    cells = by_id(model)

    for group in model.groups:
        cell = cells[group.id]
        assert cell.get("parent") == (group.parent or "1")
        assert cell.get("value") == escape(group.label, quote=False)
        assert "container=1" in cell.get("style")
    for node in model.nodes:
        cell = cells[node.id]
        assert cell.get("parent") == (node.group or "1")
        assert cell.get("value").split("<br>") == node.caption.split("\n")
    links = [(c.get("source"), c.get("target"), c.get("value")) for c in edges_of(model)]
    assert links == [
        (e.source, e.target, escape(e.caption or "", quote=False)) for e in model.edges
    ]


@pytest.mark.parametrize("kind", list(EXAMPLES))
def test_children_fit_inside_their_group_and_siblings_do_not_overlap(kind):
    cells = [cell for cell in cells_of(EXAMPLES[kind]) if cell.get("vertex") == "1"]
    if kind == "sequence":
        cells = [cell for cell in cells if "umlLifeline" in cell.get("style")]
    rects = {cell.get("id"): geometry(cell) for cell in cells}
    parents = {cell.get("id"): cell.get("parent") for cell in cells}

    for cell_id, rect in rects.items():
        parent = parents[cell_id]
        if parent != "1":
            outer = rects[parent]
            assert rect.x >= 0 and rect.y >= 0
            assert rect.x + rect.width <= outer.width and rect.y + rect.height <= outer.height
    for first in rects:
        for second in rects:
            if first < second and parents[first] == parents[second]:
                a, b = rects[first], rects[second]
                apart = (
                    a.x + a.width <= b.x
                    or b.x + b.width <= a.x
                    or a.y + a.height <= b.y
                    or b.y + b.height <= a.y
                )
                assert apart, f"{first} e {second} se sobrepõem"


def test_aws_nodes_use_draw_io_resource_icons_and_others_fall_back_by_type():
    cloud = by_id(EXAMPLES["infra_cloud"])
    onprem = by_id(EXAMPLES["infra_onprem"])

    assert "resIcon=mxgraph.aws4.rds;" in cloud["banco"].get("style")
    assert "resIcon=mxgraph.aws4.lambda;" in cloud["cobranca"].get("style")
    assert "resIcon=mxgraph.aws4.sqs;" in cloud["fila"].get("style")
    assert "grIcon=mxgraph.aws4.group_vpc2;" in cloud["vpc"].get("style")
    assert "shape=umlActor" in cloud["clientes"].get("style")
    assert "shape=cylinder3" in onprem["banco"].get("style")
    assert "shape=process" in onprem["mensageria"].get("style")
    assert "shape=cloud" in onprem["erp"].get("style")
    assert "mxgraph.aws4.resourceIcon" not in to_drawio(EXAMPLES["infra_onprem"])


def test_explicit_icon_and_other_providers():
    model = DIAGRAM_ADAPTER.validate_python(
        {
            "kind": "infra_cloud",
            "title": "Ícones",
            "nodes": [
                {
                    "id": "a",
                    "label": "A",
                    "type": "database",
                    "provider": "aws",
                    "icon": "mxgraph.aws4.dynamodb",
                },
                {"id": "b", "label": "B", "type": "database", "provider": "azure"},
                {
                    "id": "c",
                    "label": "C",
                    "type": "compute",
                    "icon": "mxgraph.cisco.servers.server",
                },
            ],
        }
    )
    cells = by_id(model)

    assert "resIcon=mxgraph.aws4.dynamodb;" in cells["a"].get("style")
    assert "shape=cylinder3" in cells["b"].get("style")
    assert "shape=mxgraph.cisco.servers.server;" in cells["c"].get("style")


@pytest.mark.parametrize("kind", ["c4_context", "c4_container"])
def test_c4_has_every_element_with_c4_style_and_every_relationship(kind):
    model = EXAMPLES[kind]
    cells = by_id(model)

    for node in model.nodes:
        cell = cells[node.id]
        assert cell.get("value").startswith(f"<b>{node.label}</b><br>[")
        assert node.description in cell.get("value")
        style = cell.get("style")
        if node.type == "person":
            assert "shape=mxgraph.c4.person2" in style
        if node.type == "system":
            assert ("fillColor=#8C8496" if node.external else "fillColor=#1061B0") in style
    links = [(c.get("source"), c.get("target"), c.get("value")) for c in edges_of(model)]
    assert links == [
        (e.source, e.target, f"{e.label}<br>[{e.protocol}]" if e.protocol else e.label)
        for e in model.edges
    ]


def test_c4_container_puts_containers_inside_the_boundary_cell():
    model = EXAMPLES["c4_container"]
    cells = by_id(model)

    assert "dashPattern=8 4" in cells["pedidos"].get("style")
    for node in model.nodes:
        assert cells[node.id].get("parent") == ("pedidos" if node.is_container else "1")
    assert "shape=cylinder3" in cells["banco"].get("style")
    assert "direction=south" in cells["fila"].get("style")


def test_workflow_edges_carry_their_step_and_flow_downwards():
    model = EXAMPLES["workflow"]
    shuffled = model.model_copy(update={"edges": list(reversed(model.edges))})
    cells = by_id(shuffled)

    values = [cell.get("value") for cell in edges_of(shuffled)]
    assert [value.split(".")[0] for value in values] == [str(n) for n in range(1, 10)]
    assert "rhombus" in cells["valido"].get("style")
    for edge in model.edges:
        assert geometry(cells[edge.target]).y > geometry(cells[edge.source]).y
    assert to_drawio(shuffled) == to_drawio(model)


def test_sequence_has_lifelines_and_ordered_messages_with_blocks():
    model = EXAMPLES["sequence"]
    cells = by_id(model)
    flat = list(messages(model.steps))

    for participant in model.participants:
        assert "shape=umlLifeline" in cells[participant.id].get("style")
    assert "participant=umlActor" in cells["cliente"].get("style")
    heights = []
    for number, message in enumerate(flat, start=1):
        cell = cells[f"msg-{number}"]
        assert (cell.get("source"), cell.get("target")) == (message.source, message.target)
        assert cell.get("value") == f"{number}. {message.label}"
        style = dict(part.split("=", 1) for part in cell.get("style").strip(";").split(";"))
        heights.append(int(style["exitDy"]))
        assert style["dashed" if message.type == "return" else "endArrow"] in ("1", "block", "open")
    assert heights == sorted(heights) and len(set(heights)) == len(heights)
    assert cells["loop-1"].get("value") == "loop"
    assert cells["loop-1-cond-1"].get("value") == "[para cada item]"
    assert cells["alt-2"].get("value") == "alt"
    assert cells["alt-2-cond-2"].get("value") == "[recusado]"
    assert "alt-2-else-2" in cells
    loop = geometry(cells["loop-1"])
    assert loop.y < heights[3] + 20 < loop.y + loop.height


def test_self_message_loops_out_with_waypoints():
    model = DIAGRAM_ADAPTER.validate_python(
        {
            "kind": "sequence",
            "title": "Self",
            "participants": [{"id": "api", "label": "API"}],
            "steps": [{"kind": "message", "source": "api", "target": "api", "label": "valida"}],
        }
    )
    [cell] = edges_of(model)

    assert (cell.get("source"), cell.get("target")) == ("api", "api")
    assert len(cell.find("mxGeometry").find("Array").findall("mxPoint")) == 2


def test_labels_are_escaped_for_html_and_xml():
    model = DIAGRAM_ADAPTER.validate_python(
        {
            "kind": "workflow",
            "title": 'Fluxo "<x>"',
            "nodes": [
                {"id": "a", "label": 'Pedido <b>"&"</b>\nlinha 2', "type": "start"},
                {"id": "b", "label": "Fim", "type": "end"},
            ],
            "edges": [{"step": 1, "source": "a", "target": "b", "label": "a < b"}],
        }
    )
    output = to_drawio(model)
    cells = by_id(model)

    assert cells["a"].get("value") == 'Pedido &lt;b&gt;"&amp;"&lt;/b&gt;<br>linha 2'
    assert cells["a-b"].get("value") == "1. a &lt; b"
    assert "<b>" not in output


@pytest.mark.parametrize("kind", list(EXAMPLES))
def test_same_input_gives_the_same_bytes(kind):
    model = EXAMPLES[kind]
    rebuilt = DIAGRAM_ADAPTER.validate_json(DIAGRAM_ADAPTER.dump_json(model))

    assert to_drawio(rebuilt).encode() == to_drawio(model).encode()


def test_layered_layout_puts_each_node_after_its_predecessors():
    boxes = [Box(name, None, (100, 50)) for name in "abcd"]
    rects = layered(boxes, [("a", "b"), ("b", "c"), ("a", "c"), ("d", "a")], "LR")

    assert rects["d"].x < rects["a"].x < rects["b"].x < rects["c"].x
    tb = layered(boxes, [("a", "b")], "TB")
    assert tb["a"].y < tb["b"].y


def test_layered_layout_breaks_cycles_and_sizes_groups_by_content():
    boxes = [
        Group("g", None),
        Box("a", "g", (100, 50)),
        Box("b", "g", (100, 50)),
        Box("c", None, (100, 50)),
        Group("vazio", None),
    ]
    rects = layered(boxes, [("a", "b"), ("b", "a"), ("b", "c")], "LR")

    assert rects["a"].x < rects["b"].x
    assert rects["g"].width >= rects["b"].x + rects["b"].width
    assert rects["g"].x < rects["c"].x
    assert (rects["vazio"].width, rects["vazio"].height) == (160, 80)


def test_long_edge_through_a_node_gets_a_detour_and_short_ones_do_not():
    boxes = [Box(name, None, (100, 50)) for name in "abc"]
    links = [("a", "b"), ("b", "c"), ("a", "c")]
    rects = layered(boxes, links, "TB")

    routes = detours(boxes, rects, links, "TB")

    assert [route is not None for route in routes] == [False, False, True]
    [first, *_, last] = routes[2].absolute_points
    assert first[1] > rects["a"].y + rects["a"].height
    assert last[1] < rects["c"].y
    lane = routes[2].absolute_points[1][0]
    assert lane < rects["b"].x or lane > rects["b"].x + rects["b"].width
