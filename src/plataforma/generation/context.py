"""Contexto do agente gerador: a issue e as páginas do Confluence ligadas a ela."""

from plataforma.config import GenerationConfig
from plataforma.confluence.ports import Confluence
from plataforma.confluence.storage import page_id, storage_to_text, wiki_urls
from plataforma.evaluation.types import IssueSnapshot
from plataforma.generation.types import ContextPage, GenerationContext, SkippedPage


def page_refs(links: list[str], issue: IssueSnapshot) -> tuple[list[str], list[str]]:
    """Os ids das páginas ligadas, na ordem dos remote links e depois das URLs `.../wiki/...`
    do texto da issue, cada id uma vez; e as referências do Confluence que não dizem o id
    (link curto). Remote link para fora do Confluence não conta."""
    texts = [text for text in issue.fields.values() if text]
    refs = [ref for ref in links if "/wiki/" in ref or "pageId=" in ref]
    refs += [url for text in texts for url in wiki_urls(text)]
    ids: dict[str, None] = {}
    unresolved: dict[str, None] = {}
    for ref in refs:
        found = page_id(ref)
        if found is None:
            unresolved[ref] = None
        else:
            ids[found] = None
    return list(ids), list(unresolved)


def load_context(
    issue: IssueSnapshot, links: list[str], confluence: Confluence, limits: GenerationConfig
) -> GenerationContext:
    """Lê cada página ligada com o acesso de quem pediu. A que a pessoa não lê fica fora e
    registrada. O texto de cada página é cortado em `max_page_chars`; quando a soma chega a
    `max_context_chars`, a página é cortada no que resta e as seguintes ficam fora sem
    serem lidas."""
    ids, unresolved = page_refs(links, issue)
    pages: list[ContextPage] = []
    skipped = [SkippedPage(ref=ref, reason="unresolved") for ref in unresolved]
    room = limits.max_context_chars
    for found in ids:
        if room <= 0:
            skipped.append(SkippedPage(ref=found, reason="context_full"))
            continue
        page = confluence.page(found)
        if page is None:
            skipped.append(SkippedPage(ref=found, reason="unreadable"))
            continue
        text = storage_to_text(page.body)
        kept = text[: min(limits.max_page_chars, room)]
        room -= len(kept)
        pages.append(
            ContextPage(
                page_id=page.id,
                title=page.title,
                url=page.url,
                text=kept,
                truncated=len(kept) < len(text),
            )
        )
    return GenerationContext(issue=issue, pages=pages, skipped=skipped)
