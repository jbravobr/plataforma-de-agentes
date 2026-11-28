"""Contexto do agente gerador: a issue e as páginas do Confluence ligadas a ela."""

from collections.abc import Sequence
from urllib.parse import urlsplit

from plataforma.config import GenerationConfig
from plataforma.confluence.ports import Confluence
from plataforma.confluence.storage import page_id, storage_to_text, wiki_urls
from plataforma.evaluation.types import IssueSnapshot
from plataforma.generation.types import (
    ContextPage,
    GenerationContext,
    SkippedPage,
    SourcePage,
)


def page_refs(
    links: list[str], issue: IssueSnapshot
) -> tuple[dict[str, set[str | None]], list[str]]:
    """Os ids das páginas ligadas, na ordem dos remote links e depois das URLs `.../wiki/...`
    do texto da issue, cada id uma vez, com os hosts das referências que o citam (None no
    globalId do remote link, que não tem host); e as referências do Confluence que não dizem o
    id (link curto). Remote link para fora do Confluence não conta."""
    texts = [text for text in issue.fields.values() if text]
    refs = [ref for ref in links if "/wiki/" in ref or "pageId=" in ref]
    refs += [url for text in texts for url in wiki_urls(text)]
    ids: dict[str, set[str | None]] = {}
    unresolved: dict[str, None] = {}
    for ref in refs:
        found = page_id(ref)
        if found is None:
            unresolved[ref] = None
        else:
            ids.setdefault(found, set()).add(urlsplit(ref).hostname)
    return ids, list(unresolved)


def _fit(page: ContextPage, room: int, limits: GenerationConfig) -> ContextPage:
    kept = page.text[: min(limits.max_page_chars, room)]
    return page.model_copy(
        update={"text": kept, "truncated": page.truncated or len(kept) < len(page.text)}
    )


def _sources(pages: list[ContextPage]) -> list[SourcePage] | None:
    """As páginas do Confluence por trás do contexto, cada uma uma vez, na ordem em que
    aparecem; None se alguma página não diz de onde veio."""
    if any(page.sources is None for page in pages):
        return None
    found = {source.page_id: source for page in pages for source in page.sources or []}
    return list(found.values())


def load_context(
    issue: IssueSnapshot,
    links: list[str],
    confluence: Confluence,
    limits: GenerationConfig,
    given: Sequence[ContextPage] = (),
) -> GenerationContext:
    """Lê cada página ligada com o acesso de quem pediu. A que a pessoa não lê fica fora e
    registrada, e também a citada só por URL de outro host que o do site (o da URL que o
    Confluence devolve com a página). O texto de cada página é cortado em `max_page_chars`;
    quando a soma chega a `max_context_chars`, a página é cortada no que resta e as seguintes
    ficam fora sem serem lidas. `given` são páginas que o agente recebe prontas (os artefatos
    de passos anteriores de um workflow, ou as páginas de um caso do gabarito): entram antes
    das ligadas, com os mesmos limites, e trazem as páginas do Confluence de onde vieram."""
    ids, unresolved = page_refs(links, issue)
    pages: list[ContextPage] = []
    skipped = [SkippedPage(ref=ref, reason="unresolved") for ref in unresolved]
    room = limits.max_context_chars
    for ready in given:
        if room <= 0:
            skipped.append(SkippedPage(ref=ready.page_id, reason="context_full"))
            continue
        pages.append(_fit(ready, room, limits))
        room -= len(pages[-1].text)
    for found, hosts in ids.items():
        if room <= 0:
            skipped.append(SkippedPage(ref=found, reason="context_full"))
            continue
        page = confluence.page(found)
        if page is None:
            skipped.append(SkippedPage(ref=found, reason="unreadable"))
            continue
        if None not in hosts and urlsplit(page.url).hostname not in hosts:
            skipped.append(SkippedPage(ref=found, reason="foreign_site"))
            continue
        read = ContextPage(
            page_id=page.id,
            title=page.title,
            url=page.url,
            text=storage_to_text(page.body),
            truncated=False,
            sources=[SourcePage(page_id=page.id, title=page.title, url=page.url)],
        )
        pages.append(_fit(read, room, limits))
        room -= len(pages[-1].text)
    return GenerationContext(issue=issue, pages=pages, skipped=skipped, sources=_sources(pages))
