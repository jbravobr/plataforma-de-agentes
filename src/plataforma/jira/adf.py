from typing import Any

Node = dict[str, Any]

INLINE_ATTRS = {
    "mention": "text",
    "emoji": "text",
    "status": "text",
    "inlineCard": "url",
    "date": "timestamp",
}
INLINE_TYPES = {"text", "hardBreak", *INLINE_ATTRS}


def _inline(node: Node) -> str:
    kind = node.get("type")
    if kind == "text":
        return node.get("text", "")
    if kind == "hardBreak":
        return "\n"
    if kind in INLINE_ATTRS:
        attrs = node.get("attrs", {})
        return str(attrs.get(INLINE_ATTRS[kind]) or attrs.get("shortName") or "")
    return "".join(_inline(child) for child in node.get("content", []))


def _list_lines(node: Node) -> list[str]:
    ordered = node.get("type") == "orderedList"
    start = node.get("attrs", {}).get("order", 1)
    lines: list[str] = []
    for index, item in enumerate(node.get("content", [])):
        item_lines = _block_lines(item)
        if not item_lines:
            continue
        marker = f"{start + index}. " if ordered else "- "
        lines.append(marker + item_lines[0])
        lines.extend("  " + line for line in item_lines[1:])
    return lines


def _table_lines(node: Node) -> list[str]:
    return [
        " | ".join(" ".join(_block_lines(cell)) for cell in row.get("content", []))
        for row in node.get("content", [])
    ]


def _block_lines(node: Node) -> list[str]:
    kind = node.get("type")
    children = node.get("content", [])
    if kind in ("bulletList", "orderedList"):
        return _list_lines(node)
    if kind == "table":
        return _table_lines(node)
    if any(child.get("type") in INLINE_TYPES for child in children):
        text = "".join(_inline(child) for child in children)
        return [line for line in text.split("\n") if line.strip()]
    return [line for child in children for line in _block_lines(child)]


def adf_to_text(document: Node) -> str:
    return "\n".join(_block_lines(document)).strip()


def jira_value_to_text(value: Any) -> str | None:
    """Converte o valor bruto de um campo do Jira em texto plano; vazio vira None."""
    match value:
        case None:
            text = ""
        case str():
            text = value
        case {"type": "doc"}:
            text = adf_to_text(value)
        case {"value": inner} | {"displayName": inner} | {"name": inner}:
            text = str(inner)
        case list():
            text = ", ".join(filter(None, (jira_value_to_text(item) for item in value)))
        case _:
            text = str(value)
    return text if text.strip() else None
