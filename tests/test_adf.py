import random

import pytest

from plataforma.jira.adf import adf_to_text, jira_value_to_text, text_to_adf
from plataforma.proposals.rules import same_text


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


# -- texto plano -> ADF --------------------------------------------------------

ROUND_TRIP = [
    "",
    "Migrar o banco.",
    "Migrar o banco.\nMotivo: o Oracle 12 sai de suporte.",
    "Primeiro parágrafo.\n\nSegundo parágrafo.",
    "Critérios:\n- ação concluída\n- migração validada em homologação\nFim.",
    "- só lista\n- sem parágrafo",
    "um\n   \ndois\n\t\ntrês",
    "\n\n  começo com linhas vazias\n\n\n",
    "- \n-\n-x\n- ",
    "linha com espaços no fim   \n   linha com espaços no começo",
    "Windows\r\nquebra\r\n\r\nde linha",
    "acentuação: ção, ã, é, ü, Ç; símbolos → ✓ e emoji 🚀",
    "- - item que começa com traço",
]


def nodes_of(node, kind):
    found = [node] if node.get("type") == kind else []
    return found + [n for child in node.get("content", []) for n in nodes_of(child, kind)]


def check_round_trip(value: str) -> None:
    document = text_to_adf(value)
    assert same_text(adf_to_text(document), value), (value, document)
    assert all(node["text"] for node in nodes_of(document, "text")), document


@pytest.mark.parametrize("value", ROUND_TRIP)
def test_text_to_adf_round_trips_through_adf_to_text(value):
    check_round_trip(value)


ATOMS = [
    "palavra",
    "ação",
    "Ünïcödé",
    "🚀",
    "- ",
    "-",
    " ",
    "\t",
    "\n",
    "\n\n",
    "\n   \n",
    "\n- item",
    "\r\n",
    "1. ",
]


def test_text_to_adf_round_trips_random_texts():
    """Propriedade sem hypothesis (não é dependência): textos montados de pedaços que
    exercitam listas, linhas em branco, linhas só com espaço e acentos, com semente fixa."""
    rng = random.Random(20261127)
    for _ in range(2000):
        check_round_trip("".join(rng.choices(ATOMS, k=rng.randint(0, 25))))


def test_text_to_adf_builds_paragraphs_breaks_and_bullet_lists():
    document = text_to_adf("Intro\nsegunda linha\n\n- um\n- dois\nFim")

    assert document == doc(
        paragraph(text("Intro"), {"type": "hardBreak"}, text("segunda linha")),
        {
            "type": "bulletList",
            "content": [
                {"type": "listItem", "content": [paragraph(text("um"))]},
                {"type": "listItem", "content": [paragraph(text("dois"))]},
            ],
        },
        paragraph(text("Fim")),
    )


def test_text_to_adf_of_blank_text_is_an_empty_document():
    assert text_to_adf(" \n\t\n") == doc()
