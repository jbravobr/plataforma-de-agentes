"""Cliente do Confluence (REST, contra o Confluence falso) e o modo local, pelo mesmo contrato;
comentários e remote links do Jira."""

import json

import httpx
import pytest
from atlassian import FakeJiraApi, api_token_transport
from fake_confluence import HOME, WIKI, FakeConfluenceApi, site_transport

from plataforma.config import ConfigError, Destination
from plataforma.confluence.client import ConfluenceClient, cql_text
from plataforma.confluence.local import ConfluenceLocal
from plataforma.confluence.ports import (
    ARTIFACT_PROPERTY,
    PAYLOAD_PROPERTY,
    ConfluenceError,
    ConfluenceRejectedError,
    PageConflictError,
)
from plataforma.generation.comments import JiraComments, LocalComments, link_adf
from plataforma.generation.ports import CommentGoneError, PageLink, comment_lines
from plataforma.generation.types import Attachment
from plataforma.jira.access import ApiTokenAccess, JiraClient, JiraError
from plataforma.jira.adf import adf_to_text

NOTE = Attachment(name="PSR-1-nota.md", media_type="text/markdown", content="# Nota\nção")
LINK = PageLink(
    title="[PSR-431] Nota — Migrar", url=f"{WIKI}/spaces/ARQ/pages/9", marker="plataforma:a"
)


def rest(fake: FakeConfluenceApi) -> ConfluenceClient:
    transport = site_transport(fake)
    return ConfluenceClient(
        lambda: httpx.Client(base_url="https://org.atlassian.net", transport=transport)
    )


@pytest.fixture(params=["rest", "local"])
def confluence(request, tmp_path):
    """O mesmo contrato nas duas implementações, com a página-pai `Arquitetura` no ARQ."""
    if request.param == "rest":
        return rest(FakeConfluenceApi())
    local = ConfluenceLocal(tmp_path / "confluence-local")
    local.parent_id(Destination(space_key="ARQ", parent_title="Arquitetura"))
    return local


def home(confluence) -> str:
    return confluence.parent_id(Destination(space_key="ARQ", parent_title="Arquitetura"))


def test_a_page_is_found_by_its_artifact_property_not_by_its_title(confluence):
    parent = home(confluence)
    title = "[PSR-1] Nota — Migrar"
    other = confluence.create("ARQ", parent, title, "<p>de outro artefato</p>")
    confluence.set_property(other.id, ARTIFACT_PROPERTY, "agente:PSR-9:nota")
    ours = confluence.create("ARQ", parent, "Renomeada por alguém", "<p>gerada</p>")
    confluence.set_property(ours.id, ARTIFACT_PROPERTY, "agente:PSR-1:nota")

    found = confluence.find_artifact(parent, "agente:PSR-1:nota", title)

    assert (found.id, found.title, found.version, found.payload_hash) == (
        ours.id,
        "Renomeada por alguém",
        1,
        None,
    )
    assert confluence.find_artifact(parent, "agente:PSR-2:nota", title) is None


def test_an_unmarked_page_with_the_exact_title_is_the_orphan_of_a_dead_worker(confluence):
    parent = home(confluence)
    orphan = confluence.create("ARQ", parent, "[PSR-1] Nota — Migrar", "<p>gerada</p>")

    assert confluence.find_artifact(parent, "agente:PSR-1:nota", "[PSR-1] Nota — Migrar").id == (
        orphan.id
    )
    assert confluence.find_artifact(parent, "agente:PSR-1:nota", "[PSR-1] Nota") is None


def test_update_needs_the_next_version_and_the_payload_hash_reads_back(confluence):
    page = confluence.create("ARQ", home(confluence), "[PSR-1] Nota", "<p>v1</p>")
    confluence.set_property(page.id, ARTIFACT_PROPERTY, "a")

    with pytest.raises(PageConflictError):
        confluence.update(page.id, page.title, "<p>v3</p>", 3)
    updated = confluence.update(page.id, page.title, "<p>v2</p>", 2)
    confluence.set_property(page.id, PAYLOAD_PROPERTY, "h1")
    confluence.set_property(page.id, PAYLOAD_PROPERTY, "h2")

    assert (updated.version, updated.body) == (2, "<p>v2</p>")
    assert confluence.page(page.id).body == "<p>v2</p>"
    assert confluence.find_artifact(home(confluence), "a", "x").payload_hash == "h2"
    assert confluence.page("424242") is None


def test_a_repeated_title_in_the_space_is_refused(confluence):
    confluence.create("ARQ", home(confluence), "[PSR-1] Nota", "<p>a</p>")

    with pytest.raises(ConfluenceRejectedError):
        confluence.create("ARQ", home(confluence), "[PSR-1] Nota", "<p>b</p>")


def test_rest_reads_pages_through_cql_search_and_writes_through_v2():
    fake = FakeConfluenceApi()
    client = rest(fake)

    page = client.create("ARQ", HOME, 'Título "com" aspas', "<p>corpo</p>")
    client.set_property(page.id, ARTIFACT_PROPERTY, "a")
    client.attach(page.id, NOTE)
    client.attach(page.id, NOTE.model_copy(update={"content": "outra"}))

    assert page.url == f"{WIKI}/spaces/ARQ/pages/{page.id}"
    assert client.parent_id(Destination(space_key="ARQ", parent_title='Título "com" aspas')) == (
        page.id
    )
    calls = [(r.method, r.url.path) for r in fake.requests]
    assert ("POST", "/wiki/api/v2/pages") in calls
    assert ("POST", f"/wiki/api/v2/pages/{page.id}/properties") in calls
    assert all(
        path == "/wiki/rest/api/content/search"
        for method, path in calls
        if method == "GET" and "properties" not in path
    )
    create = next(r for r in fake.requests if r.method == "POST" and r.url.path.endswith("/pages"))
    assert json.loads(create.content)["spaceId"] == "425988"
    assert fake.pages[page.id]["attachments"]["PSR-1-nota.md"] == [
        ("# Nota\nção", "text/markdown"),
        ("outra", "text/markdown"),
    ]


def test_rest_treats_a_page_the_person_cannot_read_as_missing():
    fake = FakeConfluenceApi()
    fake.add_page("77", "Segredo", "<p>x</p>")
    fake.hidden["77"] = {None}
    fake.add_page("78", "Bloqueada", "<p>y</p>")

    assert rest(fake).page("77") is None
    fake.status["/wiki/rest/api/content/search"] = 403
    assert rest(fake).page("78") is None


@pytest.mark.parametrize(
    ("status", "error"),
    [(400, ConfluenceRejectedError), (500, ConfluenceError), (409, PageConflictError)],
)
def test_rest_maps_write_refusals_to_errors(status, error):
    fake = FakeConfluenceApi()
    fake.status["POST /wiki/api/v2/pages"] = status

    with pytest.raises(error):
        rest(fake).create("ARQ", HOME, "x", "<p>x</p>")


def test_rest_turns_a_transport_failure_into_a_confluence_error():
    def boom(request):
        raise httpx.ConnectTimeout("sem rede", request=request)

    client = ConfluenceClient(
        lambda: httpx.Client(
            base_url="https://org.atlassian.net", transport=httpx.MockTransport(boom)
        )
    )

    with pytest.raises(ConfluenceError, match="não respondeu"):
        client.find_artifact(HOME, "a", "x")


def test_a_missing_parent_title_is_a_config_error():
    with pytest.raises(ConfigError, match="não encontrada"):
        rest(FakeConfluenceApi()).parent_id(Destination(space_key="ARQ", parent_title="Nada"))


def test_cql_text_escapes_quotes_and_backslashes():
    assert cql_text('a "b" \\ c') == '"a \\"b\\" \\\\ c"'


def jira(fake: FakeJiraApi) -> ApiTokenAccess:
    return ApiTokenAccess("https://org.atlassian.net", "a@b", "t", api_token_transport(fake))


@pytest.fixture(params=["jira", "local"])
def comments(request, tmp_path):
    if request.param == "jira":
        return JiraComments(jira(FakeJiraApi()))
    return LocalComments(tmp_path / "comments")


def test_the_comment_with_the_marker_is_found_and_edited_in_place(comments):
    assert comments.find("PSR-431", "plataforma:a") is None
    created = comments.create("PSR-431", LINK)

    found = comments.find("PSR-431", "plataforma:a")
    comments.update("PSR-431", found, LINK.model_copy(update={"title": "Outro", "marker": "m2"}))

    assert found == created
    assert comments.find("PSR-431", "plataforma:a") is None
    assert comments.find("PSR-431", "m2") == created
    assert comments.find("PSR-431", "plataforma:") is None


def test_the_first_of_two_comments_with_the_same_marker_is_found(comments):
    first = comments.create("PSR-431", LINK)
    comments.create("PSR-431", LINK)

    assert comments.find("PSR-431", LINK.marker) == first


def test_editing_a_comment_that_is_gone_says_so(comments):
    created = comments.create("PSR-431", LINK)

    with pytest.raises(CommentGoneError):
        comments.update("PSR-431", f"{created}9", LINK)


def test_jira_comment_is_adf_with_the_url_as_a_link_and_reads_back_as_the_lines():
    fake = FakeJiraApi()
    for n in range(120):
        fake.comments["PSR-431"].append(
            {"id": str(n), "body": link_adf(LINK.model_copy(update={"marker": f"m{n}"}))}
        )

    assert JiraComments(jira(fake)).find("PSR-431", "m110") == "110"
    assert adf_to_text(link_adf(LINK)) == "\n".join(comment_lines(LINK))
    url = link_adf(LINK)["content"][0]["content"][2]
    assert url["marks"] == [{"type": "link", "attrs": {"href": LINK.url}}]


def test_jira_comments_reread_the_list_after_a_429_but_never_repeat_a_write():
    fake = FakeJiraApi()
    waits = []
    transport = api_token_transport(fake)
    comments = JiraComments(
        ApiTokenAccess("https://org.atlassian.net", "a@b", "t", transport, sleep=waits.append)
    )
    fake.status["GET /issue/PSR-431/comment"] = 429
    fake.status["POST /issue/PSR-431/comment"] = 429

    with pytest.raises(JiraError, match="429"):
        comments.find("PSR-431", "plataforma:a")
    with pytest.raises(JiraError, match="429"):
        comments.create("PSR-431", LINK)

    assert [request.method for request in fake.requests] == ["GET", "GET", "GET", "POST"]
    assert waits == [5, 5]


def test_remote_links_give_the_url_and_the_global_id():
    fake = FakeJiraApi()
    fake.remote_links["PSR-431"] = [
        {
            "globalId": "appId=abc&pageId=123",
            "application": {"type": "com.atlassian.confluence", "name": "Confluence"},
            "object": {"url": f"{WIKI}/pages/viewpage.action?pageId=123", "title": "Visão"},
        },
        {"object": {"url": "https://github.com/org/repo"}},
    ]

    assert JiraClient(jira(fake)).remote_links("PSR-431") == [
        f"{WIKI}/pages/viewpage.action?pageId=123",
        "https://github.com/org/repo",
        "appId=abc&pageId=123",
    ]
