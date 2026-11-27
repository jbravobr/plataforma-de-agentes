import pytest

from plataforma.jira.adf import adf_to_text, jira_value_to_text


def doc(*content):
    return {"type": "doc", "version": 1, "content": list(content)}


def paragraph(*inline):
    return {"type": "paragraph", "content": list(inline)}


def text(value):
    return {"type": "text", "text": value}


def test_paragraphs_become_lines():
    document = doc(paragraph(text("Migrar o "), text("banco.")), paragraph(text("Motivo: custo.")))

    assert adf_to_text(document) == "Migrar o banco.\nMotivo: custo."


def test_hard_break_splits_line_and_empty_paragraph_is_dropped():
    document = doc(paragraph(text("a"), {"type": "hardBreak"}, text("b")), paragraph())

    assert adf_to_text(document) == "a\nb"


def test_bullet_and_ordered_lists_with_nesting():
    def item(*blocks):
        return {"type": "listItem", "content": list(blocks)}

    nested = {"type": "bulletList", "content": [item(paragraph(text("sub")))]}
    document = doc(
        {"type": "bulletList", "content": [item(paragraph(text("um")), nested)]},
        {
            "type": "orderedList",
            "attrs": {"order": 3},
            "content": [item(paragraph(text("três"))), item(paragraph(text("quatro")))],
        },
    )

    assert adf_to_text(document) == "- um\n  - sub\n3. três\n4. quatro"


def test_inline_nodes_with_attributes():
    document = doc(
        paragraph(
            {"type": "mention", "attrs": {"id": "1", "text": "@ana"}},
            text(" "),
            {"type": "emoji", "attrs": {"shortName": ":ok:"}},
            text(" "),
            {"type": "inlineCard", "attrs": {"url": "https://x"}},
        )
    )

    assert adf_to_text(document) == "@ana :ok: https://x"


def test_heading_code_block_and_table():
    cell = {"type": "tableCell", "content": [paragraph(text("c"))]}
    document = doc(
        {"type": "heading", "attrs": {"level": 2}, "content": [text("Título")]},
        {"type": "codeBlock", "content": [text("x = 1")]},
        {"type": "table", "content": [{"type": "tableRow", "content": [cell, cell]}]},
        {"type": "rule"},
    )

    assert adf_to_text(document) == "Título\nx = 1\nc | c"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("texto", "texto"),
        (doc(paragraph(text("adf"))), "adf"),
        (doc(), None),
        ({"value": "Alta"}, "Alta"),
        ({"displayName": "Ana"}, "Ana"),
        ([{"value": "a"}, {"value": "b"}, None], "a, b"),
        (3, "3"),
    ],
)
def test_jira_value_to_text(value, expected):
    assert jira_value_to_text(value) == expected
