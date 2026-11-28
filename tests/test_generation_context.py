from datetime import date
from types import SimpleNamespace

import pytest
from builders import ports, snapshot

from plataforma.config import GenerationConfig
from plataforma.confluence.ports import Page
from plataforma.confluence.storage import paragraphs
from plataforma.domain import DomainError
from plataforma.generation.context import load_context, page_refs
from plataforma.generation.fake import FakeGenerator, NoteArtifact
from plataforma.generation.graph import open_proposal
from plataforma.generation.types import ContextPage, GenerationContext, SourcePage
from plataforma.ports import RunContext

WIKI = "https://org.atlassian.net/wiki/spaces/ARQ/pages"


class Pages:
    """Confluence que só lê: as páginas que a pessoa vê, e quais ids foram pedidos."""

    def __init__(self, **texts: str):
        self.pages = {
            pid.removeprefix("p"): Page(
                id=pid.removeprefix("p"),
                title=f"Página {pid}",
                version=1,
                body=paragraphs(text),
                url=f"{WIKI}/{pid.removeprefix('p')}",
            )
            for pid, text in texts.items()
        }
        self.asked: list[str] = []

    def page(self, page_id: str) -> Page | None:
        self.asked.append(page_id)
        return self.pages.get(page_id)


LIMITS = GenerationConfig(max_page_chars=10, max_context_chars=25)


def test_refs_come_from_remote_links_then_issue_text_each_page_once():
    issue = snapshot(
        "PSR-1",
        summary="Migrar",
        description=f"Ver {WIKI}/2/Visao e {WIKI}/1. Curto: https://org.atlassian.net/wiki/x/Ab",
    )
    links = [f"{WIKI}/1/Arq", "https://github.com/org/repo", "appId=abc&pageId=3"]

    ids, unresolved = page_refs(links, issue)

    assert ids == {"1": {"org.atlassian.net"}, "3": {None}, "2": {"org.atlassian.net"}}
    assert list(ids) == ["1", "3", "2"]
    assert unresolved == ["https://org.atlassian.net/wiki/x/Ab"]


def test_a_linked_page_the_person_cannot_read_stays_out_and_is_recorded():
    issue = snapshot("PSR-1", summary="Migrar", description=f"{WIKI}/1 e {WIKI}/2")
    confluence = Pages(p1="Visão geral.")

    context = load_context(issue, [], confluence, GenerationConfig())

    assert [page.page_id for page in context.pages] == ["1"]
    assert [(item.ref, item.reason) for item in context.skipped] == [("2", "unreadable")]
    assert [(s.page_id, s.title, s.url) for s in context.sources] == [
        ("1", "Página p1", f"{WIKI}/1")
    ]
    assert context.summary() == {
        "pages": "1",
        "truncated": "",
        "skipped": "2:unreadable",
        "chars": 12,
    }


def test_page_and_total_limits_cut_the_text_and_leave_the_rest_unread():
    issue = snapshot("PSR-1", description=" ".join(f"{WIKI}/{n}" for n in (1, 2, 3, 4)))
    confluence = Pages(p1="a" * 30, p2="b" * 5, p3="c" * 30, p4="d")

    context = load_context(issue, [], confluence, LIMITS)

    assert [(page.page_id, page.text, page.truncated) for page in context.pages] == [
        ("1", "a" * 10, True),
        ("2", "b" * 5, False),
        ("3", "c" * 10, True),
    ]
    assert [(item.ref, item.reason) for item in context.skipped] == [("4", "context_full")]
    assert confluence.asked == ["1", "2", "3"]


def test_fake_generator_summarizes_the_issue_and_the_pages_it_read():
    issue = snapshot("PSR-1", summary="Migrar banco", description=f"{WIKI}/1")
    context = load_context(issue, [], Pages(p1="Visão geral.\nMais."), GenerationConfig())

    artifact, usage = FakeGenerator().generate(context, {})

    assert usage is None
    assert isinstance(artifact, NoteArtifact)
    assert artifact.sections() == {
        "resumo": "Migrar banco",
        "contexto": "Página p1: Visão geral.",
        "fontes": f"{WIKI}/1",
    }
    [attachment] = artifact.attachments()
    assert (attachment.name, attachment.content) == ("PSR-1-nota.md", artifact.render_text())
    assert artifact.problems() == []
    assert NoteArtifact.model_validate(artifact.model_dump(mode="json")) == artifact


def test_given_pages_come_first_and_share_the_limits_with_the_linked_ones():
    issue = snapshot("PSR-1", description=f"{WIKI}/1 {WIKI}/2")
    given = [
        ContextPage(page_id="passo:adr", title="ADR", url="", text="x" * 12, truncated=False),
        ContextPage(page_id="caso:9", title="Nota", url="", text="y" * 5, truncated=True),
    ]
    confluence = Pages(p1="a" * 30, p2="b")

    context = load_context(issue, [], confluence, LIMITS, given)

    assert [(page.page_id, page.text, page.truncated) for page in context.pages] == [
        ("passo:adr", "x" * 10, True),
        ("caso:9", "y" * 5, True),
        ("1", "a" * 10, True),
    ]
    assert [(item.ref, item.reason) for item in context.skipped] == [("2", "context_full")]
    assert confluence.asked == ["1"]
    assert [source.page_id for source in context.sources] == ["1"]


def test_a_link_to_another_site_does_not_bring_the_page_with_that_id_from_this_one():
    other = "https://outro.atlassian.net/wiki/spaces/X/pages"
    issue = snapshot("PSR-1", description=f"{other}/1/Restrita e {WIKI}/2")
    links = [f"{other}/3", "appId=abc&pageId=4"]
    confluence = Pages(p1="Restrita.", p2="Visão.", p3="Outra restrita.", p4="Do remote link.")

    context = load_context(issue, links, confluence, GenerationConfig())

    assert [page.page_id for page in context.pages] == ["4", "2"]
    assert sorted((item.ref, item.reason) for item in context.skipped) == [
        ("1", "foreign_site"),
        ("3", "foreign_site"),
    ]


TRANSITIVE_GAP = pytest.mark.xfail(
    strict=True, reason="página dada pronta entra no contexto sem as páginas de onde veio"
)


@TRANSITIVE_GAP
def test_a_given_page_brings_the_confluence_pages_it_came_from():
    issue = snapshot("PSR-1", description=f"{WIKI}/1")
    origin = SourcePage(page_id="9", title="Restrita", url=f"{WIKI}/9")
    adr = ContextPage(
        page_id="passo:adr", title="ADR", url="", text="x" * 30, truncated=False, sources=[origin]
    )

    context = load_context(issue, [], Pages(p1="a", p9="b"), LIMITS, [adr])

    assert [source.page_id for source in context.sources] == ["9", "1"]


@TRANSITIVE_GAP
def test_a_given_page_without_origin_leaves_the_context_without_sources():
    issue = snapshot("PSR-1", description=f"{WIKI}/1")
    case = ContextPage(page_id="caso:9", title="Nota", url="", text="y", truncated=False)

    context = load_context(issue, [], Pages(p1="a"), GenerationConfig(), [case])

    assert context.sources is None


@TRANSITIVE_GAP
def test_no_page_proposal_opens_from_a_context_with_a_page_of_unknown_origin():
    agent = SimpleNamespace(id="adr_writer", name="ADR")
    run = SimpleNamespace(requested_by=None)
    given = ports(generators={"adr_writer": object()})
    node = open_proposal(RunContext(agent, run, given, date(2026, 11, 28)))
    issue = snapshot("PSR-1", description="x")
    unknown = GenerationContext(issue=issue, pages=[], skipped=[], sources=None)

    with pytest.raises(DomainError, match="procedência"):
        node({"context": unknown, "artifact": {}, "findings": []})
