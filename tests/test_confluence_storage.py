import pytest

from plataforma.confluence.storage import (
    code_block,
    heading,
    page_id,
    paragraphs,
    storage_to_text,
    wiki_urls,
)


def test_storage_to_text_keeps_one_line_per_block_with_lists_tables_and_code():
    body = (
        "<h2>Contexto</h2>"
        "<p>O banco de <strong>pedidos</strong>   está&nbsp;lento.</p>"
        "<ul><li><p>latência</p></li><li>custo</li></ul>"
        "<table><tbody><tr><th>Serviço</th><th>RTO</th></tr>"
        "<tr><td>pedidos</td><td>1h</td></tr></tbody></table>"
        '<ac:structured-macro ac:name="code"><ac:parameter ac:name="language">mermaid'
        "</ac:parameter><ac:plain-text-body><![CDATA[graph TD\n  A --> B]]>"
        "</ac:plain-text-body></ac:structured-macro>"
        "<p>linha um<br/>linha dois</p>"
    )

    assert storage_to_text(body) == "\n".join(
        [
            "Contexto",
            "O banco de pedidos está lento.",
            "- latência",
            "- custo",
            "Serviço | RTO",
            "pedidos | 1h",
            "graph TD",
            "A --> B",
            "linha um",
            "linha dois",
        ]
    )


def test_text_written_by_the_platform_reads_back_as_the_same_text():
    body = heading("Decisão & motivo") + paragraphs("Usar <Postgres>.\n\nPorque sim.\nE pronto.")

    assert storage_to_text(body) == "Decisão & motivo\nUsar <Postgres>.\nPorque sim.\nE pronto."


def test_code_block_survives_a_cdata_terminator_inside_the_code():
    body = code_block("a ]]> b", "mermaid")

    assert storage_to_text(body) == "a ]]> b"


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("https://org.atlassian.net/wiki/spaces/ARQ/pages/123456/Banco+de+pedidos", "123456"),
        ("https://org.atlassian.net/wiki/spaces/ARQ/pages/77", "77"),
        ("https://org.atlassian.net/wiki/pages/viewpage.action?pageId=987", "987"),
        ("appId=0d9a2e3c-1111&pageId=4242", "4242"),
        ("https://org.atlassian.net/wiki/x/AbCd", None),
        ("https://github.com/org/repo/pages/12", None),
    ],
)
def test_page_id_reads_the_id_from_urls_and_global_ids(ref, expected):
    assert page_id(ref) == expected


def test_wiki_urls_drop_the_punctuation_that_ends_the_sentence():
    text = (
        "Veja https://org.atlassian.net/wiki/spaces/ARQ/pages/1/Visao. "
        "E (https://org.atlassian.net/wiki/x/Ab), não https://github.com/x."
    )

    assert wiki_urls(text) == [
        "https://org.atlassian.net/wiki/spaces/ARQ/pages/1/Visao",
        "https://org.atlassian.net/wiki/x/Ab",
    ]
