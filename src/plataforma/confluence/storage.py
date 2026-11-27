"""Storage format do Confluence (XHTML com as tags `ac:`/`ri:`): texto plano de uma página,
pedaços de corpo escritos pela plataforma e o id da página por trás de uma URL."""

import html
import re
from html.parser import HTMLParser

LINE_TAGS = {
    "p", "div", "pre", "blockquote", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr",
    "table", "ul", "ol", "ac:structured-macro", "ac:task",
}  # fmt: skip
CELL_TAGS = {"td", "th"}
SKIPPED_TAGS = {"ac:parameter"}
"""Nome de macro, linguagem do bloco de código: configuração, não conteúdo."""

_PAGE_PATH = re.compile(r"/wiki/spaces/[^/?#\s]+/pages/(\d+)")
_PAGE_PARAM = re.compile(r"[?&]pageId=(\d+)")
_WIKI_URL = re.compile(r"https?://[^\s<>\"'()\[\]{}|]+/wiki/[^\s<>\"'()\[\]{}|]*")
_TRAILING = ".,;:!?"


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0
        self._first_cell = True

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in SKIPPED_TAGS:
            self._skipping += 1
        elif tag in LINE_TAGS:
            self.parts.append("\n")
            self._first_cell = True
            if tag == "li":
                self.parts.append("- ")
        elif tag in CELL_TAGS:
            self.parts.append("" if self._first_cell else " | ")
            self._first_cell = False

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED_TAGS:
            self._skipping = max(0, self._skipping - 1)
        elif tag in LINE_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)

    def unknown_decl(self, data: str) -> None:
        if data.startswith("CDATA[") and not self._skipping:
            self.parts.append(data.removeprefix("CDATA["))


def storage_to_text(body: str) -> str:
    """Texto plano de um corpo em storage format: uma linha por bloco, itens de lista com
    `- `, células separadas por ` | `, o código de macros (CDATA) como texto, espaços de cada
    linha colapsados e linhas vazias fora."""
    parser = _Text()
    parser.feed(body)
    parser.close()
    lines: list[str] = []
    bullet = ""
    for raw in "".join(parser.parts).split("\n"):
        line = " ".join(raw.split())
        if line == "-":
            bullet = "- "
        elif line:
            lines.append(bullet + line if not line.startswith("- ") else line)
            bullet = ""
    return "\n".join(lines)


def escape(text: str) -> str:
    return html.escape(text, quote=False)


def heading(text: str, level: int = 2) -> str:
    return f"<h{level}>{escape(text)}</h{level}>"


def paragraphs(text: str) -> str:
    """Linha em branco separa parágrafos; linhas seguidas ficam no mesmo, com `<br/>`."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    return "".join(
        "<p>" + "<br/>".join(escape(line.strip()) for line in block.splitlines()) + "</p>"
        for block in blocks
    )


def bullets(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>" if items else ""


def table(headers: list[str], rows: list[list[str]]) -> str:
    def row(cells: list[str], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{escape(cell)}</{tag}>" for cell in cells) + "</tr>"

    body = row(headers, "th") + "".join(row(cells, "td") for cells in rows)
    return f"<table><tbody>{body}</tbody></table>"


def attached_image(filename: str, alt: str) -> str:
    """Imagem de um anexo da própria página."""
    return (
        f'<p><ac:image ac:alt="{html.escape(alt)}">'
        f'<ri:attachment ri:filename="{html.escape(filename)}"/></ac:image></p>'
    )


def code_block(code: str, language: str) -> str:
    """Macro de código do Confluence. `]]>` dentro do código é partido entre dois CDATA."""
    safe = code.replace("]]>", "]]]]><![CDATA[>")
    return (
        '<ac:structured-macro ac:name="code">'
        f'<ac:parameter ac:name="language">{escape(language)}</ac:parameter>'
        f"<ac:plain-text-body><![CDATA[{safe}]]></ac:plain-text-body>"
        "</ac:structured-macro>"
    )


def wiki_urls(text: str) -> list[str]:
    """As URLs `.../wiki/...` de um texto, sem a pontuação que fecha a frase."""
    return [url.rstrip(_TRAILING) for url in _WIKI_URL.findall(text)]


def page_id(ref: str) -> str | None:
    """O id da página numa URL do Confluence (`/wiki/spaces/<K>/pages/<id>` ou `pageId=<id>`)
    ou num globalId de remote link (`appId=...&pageId=<id>`). Link curto (`/wiki/x/...`) e
    URL de outra coisa: None."""
    found = _PAGE_PATH.search(ref) or _PAGE_PARAM.search(ref)
    return found.group(1) if found else None
