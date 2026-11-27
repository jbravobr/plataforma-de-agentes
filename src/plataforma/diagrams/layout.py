"""Layout determinístico em camadas, com contêineres aninhados.

Cada contêiner (a raiz ou um grupo) arruma só os filhos diretos: as arestas entre descendentes
sobem até o filho que os contém, o posto de cada filho é o caminho mais longo vindo dos
predecessores (ordem topológica, com ciclo quebrado no primeiro pendente na ordem do modelo), e
cada posto vira uma coluna (LR) ou uma linha (TB). O tamanho de um grupo sai do que está dentro
dele. As posições são relativas ao pai, como o draw.io espera.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Direction = Literal["LR", "TB"]

GAP = 40
RANK_GAP = 80
PADDING = 20
HEADER = 40
MARGIN = 20
EMPTY_GROUP = (160, 80)


@dataclass(frozen=True)
class Box:
    """Nó com tamanho fixo, ou grupo (`size=None`) dimensionado pelos filhos."""

    id: str
    parent: str | None
    size: tuple[int, int] | None = None


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int


def _ranks(items: list[str], links: list[tuple[str, str]]) -> dict[str, int]:
    predecessors: dict[str, list[str]] = {item: [] for item in items}
    for source, target in links:
        predecessors[target].append(source)
    rank: dict[str, int] = {}
    pending = list(items)
    while pending:
        ready = [item for item in pending if all(p in rank for p in predecessors[item])]
        chosen = ready[0] if ready else pending[0]
        rank[chosen] = max((rank[p] + 1 for p in predecessors[chosen] if p in rank), default=0)
        pending.remove(chosen)
    return rank


def _place(
    items: list[str],
    sizes: dict[str, tuple[int, int]],
    rank: dict[str, int],
    direction: Direction,
) -> tuple[dict[str, tuple[int, int]], tuple[int, int]]:
    along, across = (0, 1) if direction == "LR" else (1, 0)
    layers: list[list[str]] = [[] for _ in range(max(rank.values()) + 1)]
    for item in items:
        layers[rank[item]].append(item)
    depths = [max(sizes[item][along] for item in layer) for layer in layers]
    spans = [
        sum(sizes[item][across] for item in layer) + GAP * (len(layer) - 1) for layer in layers
    ]
    widest = max(spans)
    positions: dict[str, tuple[int, int]] = {}
    offset = 0
    for layer, depth, span in zip(layers, depths, spans, strict=True):
        cursor = (widest - span) // 2
        for item in layer:
            main = offset + (depth - sizes[item][along]) // 2
            positions[item] = (main, cursor) if direction == "LR" else (cursor, main)
            cursor += sizes[item][across] + GAP
        offset += depth + RANK_GAP
    total = offset - RANK_GAP
    return positions, ((total, widest) if direction == "LR" else (widest, total))


def layered(
    boxes: Sequence[Box], links: Sequence[tuple[str, str]], direction: Direction
) -> dict[str, Rect]:
    """Retângulo de cada caixa, relativo ao pai. Os pais têm de existir e não formar ciclo."""
    by_id = {box.id: box for box in boxes}
    children: dict[str | None, list[str]] = {}
    for box in boxes:
        children.setdefault(box.parent, []).append(box.id)

    def chain(box_id: str) -> list[str]:
        parent = by_id[box_id].parent
        return [box_id] if parent is None else [box_id, *chain(parent)]

    chains = {box.id: chain(box.id) for box in boxes}

    def owner(box_id: str, container: str | None) -> str | None:
        path = chains[box_id]
        for item, above in zip(path, [*path[1:], None], strict=True):
            if above == container:
                return item
        return None

    rects: dict[str, Rect] = {}

    def arrange(container: str | None) -> tuple[int, int]:
        items = children.get(container, [])
        if not items:
            return EMPTY_GROUP
        sizes = {item: by_id[item].size or arrange(item) for item in items}
        lifted: dict[tuple[str, str], None] = {}
        for source, target in links:
            pair = (owner(source, container), owner(target, container))
            if None not in pair and pair[0] != pair[1]:
                lifted[pair] = None
        positions, (width, height) = _place(items, sizes, _ranks(items, list(lifted)), direction)
        left, top = (MARGIN, MARGIN) if container is None else (PADDING, HEADER)
        for item, (x, y) in positions.items():
            rects[item] = Rect(left + x, top + y, *sizes[item])
        return width + 2 * PADDING, height + HEADER + PADDING

    arrange(None)
    return rects


LANE_GAP = 20
LANE_STEP = 12


@dataclass(frozen=True)
class Detour:
    """Rota por fora para a aresta cujo segmento reto atravessaria outro nó. Sai da origem para
    o vão depois dela, corre pela faixa lateral e entra no destino pelo vão antes dele; `exit` e
    `entry` são frações do nó e `points` são absolutos."""

    exit: tuple[float, float]
    entry: tuple[float, float]
    points: tuple[tuple[int, int], ...]


def absolute(boxes: Sequence[Box], rects: dict[str, Rect]) -> dict[str, Rect]:
    parents = {box.id: box.parent for box in boxes}
    placed: dict[str, Rect] = {}

    def resolve(box_id: str) -> Rect:
        if box_id not in placed:
            rect, parent = rects[box_id], parents[box_id]
            base = Rect(0, 0, 0, 0) if parent is None else resolve(parent)
            placed[box_id] = Rect(base.x + rect.x, base.y + rect.y, rect.width, rect.height)
        return placed[box_id]

    for box in boxes:
        resolve(box.id)
    return placed


def _center(rect: Rect) -> tuple[float, float]:
    return rect.x + rect.width / 2, rect.y + rect.height / 2


def _crosses(start: tuple[float, float], end: tuple[float, float], rect: Rect) -> bool:
    """Liang-Barsky: o segmento passa pelo interior do retângulo?"""
    (x, y), (dx, dy) = start, (end[0] - start[0], end[1] - start[1])
    low, high = 0.0, 1.0
    for p, q in (
        (-dx, x - rect.x),
        (dx, rect.x + rect.width - x),
        (-dy, y - rect.y),
        (dy, rect.y + rect.height - y),
    ):
        if p == 0:
            if q <= 0:
                return False
            continue
        t = q / p
        if p < 0:
            low = max(low, t)
        else:
            high = min(high, t)
    return low < high


def _interval(rect: Rect, axis: int) -> tuple[int, int]:
    return (rect.x, rect.x + rect.width) if axis == 0 else (rect.y, rect.y + rect.height)


def detours(
    boxes: Sequence[Box],
    rects: dict[str, Rect],
    links: Sequence[tuple[str, str]],
    direction: Direction,
) -> dict[int, Detour]:
    """Desvio por índice de aresta, só para as que atravessariam um nó no caminho reto. A faixa
    passa além de todos os nós do trecho, do lado mais perto da origem; faixas do mesmo lado
    ficam afastadas uma da outra."""
    placed = absolute(boxes, rects)
    solid = [box.id for box in boxes if box.size is not None]
    along, across = (0, 1) if direction == "LR" else (1, 0)
    used = {True: 0, False: 0}
    found: dict[int, Detour] = {}
    for index, (source, target) in enumerate(links):
        start, end = _center(placed[source]), _center(placed[target])
        others = [placed[box_id] for box_id in solid if box_id not in (source, target)]
        if source == target or not any(_crosses(start, end, rect) for rect in others):
            continue
        low, high = sorted((start[along], end[along]))
        between = [placed[source], placed[target]] + [
            rect
            for rect in others
            if _interval(rect, along)[0] < high and _interval(rect, along)[1] > low
        ]
        near = min(_interval(rect, across)[0] for rect in between)
        far = max(_interval(rect, across)[1] for rect in between)
        before = start[across] <= (near + far) / 2
        offset = LANE_GAP + LANE_STEP * used[before]
        used[before] += 1
        lane = near - offset if before else far + offset
        out = _interval(placed[source], along)[1] + LANE_GAP
        into = _interval(placed[target], along)[0] - LANE_GAP
        if direction == "LR":
            path = ((out, int(start[1])), (out, lane), (into, lane), (into, int(end[1])))
            found[index] = Detour((1.0, 0.5), (0.0, 0.5), path)
        else:
            path = ((int(start[0]), out), (lane, out), (lane, into), (int(end[0]), into))
            found[index] = Detour((0.5, 1.0), (0.5, 0.0), path)
    return found
