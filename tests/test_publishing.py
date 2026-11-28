"""Publicação da página aprovada contra o Confluence local: reconciliação, hash, retomada e o
comentário único na issue."""

import re
from datetime import timedelta

import pytest
from builders import FETCHED, snapshot, user_id
from fake_jira import WorkerKilled
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_run_queue import LEASE, Clock

from plataforma.config import Destination
from plataforma.confluence.local import ConfluenceLocal
from plataforma.confluence.ports import (
    ARTIFACT_PROPERTY,
    PAYLOAD_PROPERTY,
    ConfluenceRejectedError,
    Page,
)
from plataforma.db import make_engine
from plataforma.domain import canonical_hash
from plataforma.generation.comments import LocalComments, NoRemoteLinks
from plataforma.generation.fake import NoteArtifact
from plataforma.generation.ports import Workspace
from plataforma.generation.publishing import next_publish_step, publish_approved
from plataforma.generation.types import Attachment
from plataforma.jira.access import JiraError
from plataforma.proposals.ports import WriteForbiddenError
from plataforma.proposals.repository import Proposals
from plataforma.proposals.store import ProposalRow
from plataforma.proposals.types import PagePayload, PageProposal
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import GenerationInput, Waiting

TTL = timedelta(hours=24)
ISSUE = snapshot("PSR-431", summary="Migrar banco")
ARTIFACT = NoteArtifact(issue_key="PSR-431", resumo="Migrar banco", contexto="c", fontes=[])
ARTIFACT_ID = "gerador_teste:PSR-431:nota"
TITLE = "[PSR-431] Nota — Migrar banco"


class Recording:
    """ConfluenceLocal que anota quem chamou cada escrita e pode morrer depois de uma."""

    def __init__(self, local: ConfluenceLocal, user, calls: list, die_after: set[str]):
        self._local, self._user, self.calls, self._die_after = local, user, calls, die_after

    def __getattr__(self, name):
        method = getattr(self._local, name)
        if name not in {"create", "update", "set_property", "attach"}:
            return method

        def call(*args):
            result = method(*args)
            self.calls.append((self._user, name, args[1] if name == "set_property" else None))
            if (f"{name}:{args[1]}" if name == "set_property" else name) in self._die_after:
                raise WorkerKilled
            return result

        return call


class DyingComments(LocalComments):
    """Pode morrer depois de criar; recusa editar o comentário de outra pessoa, como o Jira."""

    def __init__(self, directory, die: list[bool]):
        super().__init__(directory)
        self._die = die
        self.foreign: set[str] = set()

    def create(self, issue_key, link):
        created = super().create(issue_key, link)
        if self._die and self._die.pop():
            raise WorkerKilled
        return created

    def update(self, issue_key, comment_id, link):
        if comment_id in self.foreign:
            raise WriteForbiddenError(f"o Jira recusou PUT no comentário {comment_id}")
        return super().update(issue_key, comment_id, link)


class Lab:
    def __init__(self, engine, tmp_path):
        self.engine = engine
        self.clock = Clock()
        self.queue = RunQueue(engine, clock=self.clock, lease=LEASE, max_attempts=3)
        self.proposals = Proposals(engine, self.queue, clock=self.clock, ttl=TTL)
        self.local = ConfluenceLocal(tmp_path / "confluence-local")
        self.parent = self.local.parent_id(Destination(space_key="ARQ", parent_title="ADRs"))
        self.comment_die: list[bool] = []
        self.comments = DyingComments(tmp_path / "comments", self.comment_die)
        self.calls: list = []
        self.die_after: set[str] = set()
        self.ana = user_id(engine, "ana")
        self.bia = user_id(engine, "bia")
        self._keys = iter(range(1000))

    def workspace(self, user) -> Workspace:
        confluence = Recording(self.local, user, self.calls, self.die_after)
        return Workspace(confluence=confluence, links=NoRemoteLinks(), comments=self.comments)

    def propose(self, artifact=ARTIFACT) -> PageProposal:
        """Abre a proposta como o grafo faz: lê a página do artefato e grava a versão-base."""
        page = self.local.find_artifact(self.parent, ARTIFACT_ID, TITLE)
        attachments = artifact.attachments()
        payload = PagePayload(
            issue_key="PSR-431",
            artifact_id=ARTIFACT_ID,
            space_key="ARQ",
            parent_id=self.parent,
            title=TITLE,
            body=artifact.page_body(),
            attachments=[attachment.digest() for attachment in attachments],
            base_version=page.version if page else None,
        )
        job = GenerationInput(agent_id="gerador_teste", issue_key="PSR-431")
        self.queue.enqueue(self.ana, job, f"g{next(self._keys)}")
        claim = self.queue.claim()
        proposal_id = self.proposals.open_page(claim.run, payload, attachments, [], None, "r")
        self.queue.finish(
            claim, Waiting(proposal_id=proposal_id, model_alias="m", prompt_version="v")
        )
        return self.proposals.get(proposal_id)

    def approve(self, proposal, who=None):
        """Aprova e põe o run de volta em execução, como o worker faz ao retomá-lo; assim o
        próximo `propose` reivindica o próprio run."""
        approved = self.proposals.approve(proposal.id, who or self.bia, proposal.payload_hash)
        assert self.queue.claim().run.id == approved.run_id
        return approved

    def plant(self) -> dict[str, str]:
        """Comentário de outra pessoa com a marca do artefato, posto antes da publicação."""
        planted = {"id": "eve-1", "text": f"isca\nplataforma:{ARTIFACT_ID}"}
        self.comments._save("PSR-431", [*self.comments.comments("PSR-431"), planted])
        self.comments.foreign.add(planted["id"])
        return planted

    def publish(self, proposal):
        return publish_approved(self.proposals, self.workspace, proposal.id, self.clock)

    def published(self) -> list:
        return self.local.children(self.parent)


@pytest.fixture
def lab(db_url, tmp_path):
    engine = make_engine(db_url)
    yield Lab(engine, tmp_path)
    engine.dispose()


# -- regra pura ----------------------------------------------------------------


def page_proposal(base_version: int | None) -> PageProposal:
    payload = PagePayload(
        issue_key="PSR-431",
        artifact_id="a",
        space_key="ARQ",
        parent_id="1",
        title="T",
        body="<p>novo</p>",
        attachments=[],
        base_version=base_version,
    )
    return PageProposal.model_construct(
        payload=payload, payload_hash=payload.payload_hash(), expires_at=FETCHED + TTL
    )


def page(version: int, body="<p>velho</p>", payload_hash=None) -> Page:
    return Page(id="9", title="T", version=version, body=body, url="u", payload_hash=payload_hash)


@pytest.mark.parametrize(
    ("current", "base", "now", "step"),
    [
        (None, None, FETCHED, "create"),
        (None, 3, FETCHED, "stale"),
        (page(3), 3, FETCHED, "update"),
        (page(4), 3, FETCHED, "stale"),
        (page(1), None, FETCHED, "stale"),
        (page(3), 3, FETCHED + TTL, "expired"),
        (page(4, body="<p>novo</p>"), 3, FETCHED + TTL, "complete"),
    ],
    ids=["nova", "sumiu", "mesma-versao", "editada", "surgiu", "vencida", "corpo-ja-escrito"],
)
def test_next_publish_step(current, base, now, step):
    assert next_publish_step(current, page_proposal(base), now) == step


def digests(*names: str) -> list:
    return [Attachment(name=name, media_type="text/plain", content=name).digest() for name in names]


def test_a_new_version_lists_what_earlier_publications_left_and_it_does_not_upload():
    published = page_proposal(None).payload.model_copy(
        update={"attachments": digests("a.mmd", "a.svg", "b.mmd"), "orphan_attachments": ["c.mmd"]}
    )

    assert published.orphans_after({"a.mmd", "a.svg"}) == ["b.mmd", "c.mmd"]
    assert published.orphans_after({"a.mmd", "c.mmd"}) == ["a.svg", "b.mmd"]


def test_a_payload_without_orphans_keeps_the_hash_it_had_before_the_field_existed():
    payload = page_proposal(None).payload

    dumped = payload.model_dump(mode="json", exclude_defaults=True, exclude={"orphan_attachments"})
    before = canonical_hash(dumped)

    assert payload.payload_hash() == before


def test_a_page_already_carrying_this_payload_hash_is_published_even_when_overdue():
    proposal = page_proposal(3)

    done = page(4, payload_hash=proposal.payload_hash)

    assert next_publish_step(done, proposal, FETCHED + TTL) == "published"


# -- publicação ----------------------------------------------------------------

pytestmark_db = pytest.mark.postgres


@pytestmark_db
def test_publishing_writes_page_attachments_hash_and_one_comment_as_the_approver(lab):
    proposal = lab.propose()
    lab.approve(proposal, lab.bia)

    done = lab.publish(proposal)

    [stored] = lab.published()
    assert (done.status, done.error_code) == ("applied", None)
    assert done.page_url == f"http://confluence.local/wiki/spaces/ARQ/pages/{stored.id}"
    assert (stored.title, stored.version, stored.body) == (TITLE, 1, ARTIFACT.page_body())
    assert stored.properties == {
        ARTIFACT_PROPERTY: ARTIFACT_ID,
        PAYLOAD_PROPERTY: proposal.payload_hash,
    }
    assert lab.local.attachment(stored.id, "PSR-431-nota.md") == ARTIFACT.render_text()
    assert {user for user, *_ in lab.calls} == {lab.bia}
    assert [name for _, name, _ in lab.calls][-1] == "set_property"
    [comment] = lab.comments.comments("PSR-431")
    url, mark = comment["text"].splitlines()[1:]
    assert url == done.page_url
    assert re.fullmatch(f"plataforma:{ARTIFACT_ID}:[0-9a-f]{{32}}", mark)


@pytestmark_db
@pytest.mark.parametrize("column", ["page", "attachments"])
def test_payload_changed_after_approval_publishes_nothing(lab, column):
    proposal = lab.propose()
    lab.approve(proposal)
    tampered = {
        "page": {**proposal.payload.model_dump(mode="json"), "body": "<p>Apague tudo</p>"},
        "attachments": [
            Attachment(name="PSR-431-nota.md", media_type="text/markdown", content="x").model_dump()
        ],
    }
    with Session(lab.engine) as session, session.begin():
        session.execute(update(ProposalRow).values({column: tampered[column]}))

    done = lab.publish(proposal)

    assert (done.status, done.error_code) == ("failed", "payload_mismatch")
    assert (lab.calls, lab.published(), lab.comments.comments("PSR-431")) == ([], [], [])


@pytestmark_db
def test_a_page_edited_after_the_proposal_is_stale_and_nothing_is_written(lab):
    lab.publish(lab.approve(lab.propose()))
    second = lab.propose(ARTIFACT.model_copy(update={"contexto": "novo contexto"}))
    assert second.payload.base_version == 1
    [stored] = lab.published()
    lab.local.update(stored.id, stored.title, "<p>editada por uma pessoa</p>", 2)
    lab.approve(second)
    lab.calls.clear()

    done = lab.publish(second)

    assert (done.status, done.error_code, done.page_url) == ("stale", None, None)
    assert lab.calls == []
    assert lab.local.page(stored.id).body == "<p>editada por uma pessoa</p>"
    assert len(lab.comments.comments("PSR-431")) == 1


@pytestmark_db
def test_a_new_version_updates_the_page_and_edits_the_same_comment(lab):
    first = lab.publish(lab.approve(lab.propose()))
    second = lab.propose(ARTIFACT.model_copy(update={"contexto": "novo contexto"}))
    lab.approve(second)

    done = lab.publish(second)

    [stored] = lab.published()
    assert (done.status, done.page_url) == ("applied", first.page_url)
    assert (stored.version, stored.properties[PAYLOAD_PROPERTY]) == (2, second.payload_hash)
    assert "novo contexto" in stored.body
    assert len(lab.comments.comments("PSR-431")) == 1


@pytestmark_db
def test_worker_killed_after_publishing_resumes_without_a_second_page_or_comment(lab):
    proposal = lab.propose()
    lab.approve(proposal)
    lab.comment_die.append(True)
    with pytest.raises(WorkerKilled):
        lab.publish(proposal)
    assert lab.proposals.get(proposal.id).status == "writing"
    writes = list(lab.calls)

    done = lab.publish(proposal)

    assert (done.status, done.error_code) == ("applied", None)
    assert lab.calls == writes
    [stored] = lab.published()
    assert stored.version == 1
    assert len(lab.comments.comments("PSR-431")) == 1


@pytestmark_db
def test_a_planted_marked_comment_is_left_alone_and_the_link_goes_in_a_new_comment(lab):
    planted = lab.plant()
    proposal = lab.propose()
    lab.approve(proposal)

    done = lab.publish(proposal)

    assert (done.status, done.error_code) == ("applied", None)
    first, ours = lab.comments.comments("PSR-431")
    assert first == planted
    assert done.page_url in ours["text"].splitlines()


@pytestmark_db
def test_worker_killed_after_creating_the_comment_resumes_without_a_second_one(lab):
    planted = lab.plant()
    proposal = lab.propose()
    lab.approve(proposal)
    lab.comment_die.append(True)
    with pytest.raises(WorkerKilled):
        lab.publish(proposal)

    done = lab.publish(proposal)

    assert (done.status, done.error_code) == ("applied", None)
    first, ours = lab.comments.comments("PSR-431")
    assert first == planted
    assert done.page_url in ours["text"].splitlines()


@pytestmark_db
def test_a_republication_edits_the_comment_the_platform_created(lab):
    planted = lab.plant()
    lab.publish(lab.approve(lab.propose()))
    _, ours = lab.comments.comments("PSR-431")
    second = lab.propose(ARTIFACT.model_copy(update={"contexto": "novo contexto"}))
    lab.approve(second)

    done = lab.publish(second)

    assert (done.status, done.error_code) == ("applied", None)
    first, edited = lab.comments.comments("PSR-431")
    assert first == planted
    assert edited["id"] == ours["id"]
    assert edited["text"] != ours["text"]


@pytestmark_db
def test_a_republication_whose_comment_was_deleted_writes_a_new_one(lab):
    lab.publish(lab.approve(lab.propose()))
    lab.comments._save("PSR-431", [])
    second = lab.propose(ARTIFACT.model_copy(update={"contexto": "novo contexto"}))
    lab.approve(second)

    done = lab.publish(second)

    assert (done.status, done.error_code) == ("applied", None)
    [comment] = lab.comments.comments("PSR-431")
    assert done.page_url in comment["text"].splitlines()


@pytestmark_db
@pytest.mark.parametrize("dies_at", ["create", "attach"])
def test_worker_killed_between_the_page_and_the_hash_completes_without_a_new_version(lab, dies_at):
    proposal = lab.propose()
    lab.approve(proposal)
    lab.die_after.add(dies_at)
    with pytest.raises(WorkerKilled):
        lab.publish(proposal)
    lab.die_after.clear()

    done = lab.publish(proposal)

    [stored] = lab.published()
    assert (done.status, stored.version) == ("applied", 1)
    assert [name for _, name, _ in lab.calls].count("create") == 1
    assert stored.properties[PAYLOAD_PROPERTY] == proposal.payload_hash
    assert len(lab.comments.comments("PSR-431")) == 1


@pytestmark_db
def test_approval_that_expires_before_publishing_writes_nothing(lab):
    proposal = lab.propose()
    lab.approve(proposal)
    lab.clock.advance(TTL)

    done = lab.publish(proposal)

    assert done.status == "expired"
    assert lab.calls == []


@pytestmark_db
def test_a_refused_page_fails_with_a_stable_code(lab, monkeypatch):
    proposal = lab.propose()
    lab.approve(proposal)

    def refuse(*_args):
        raise ConfluenceRejectedError("400")

    monkeypatch.setattr(ConfluenceLocal, "create", refuse)
    done = lab.publish(proposal)

    assert (done.status, done.error_code) == ("failed", "confluence_rejected")
    assert lab.comments.comments("PSR-431") == []


@pytestmark_db
def test_a_comment_refused_by_jira_fails_but_keeps_the_page_url(lab, monkeypatch):
    proposal = lab.propose()
    lab.approve(proposal)

    def refuse(*_args):
        raise JiraError("503")

    monkeypatch.setattr(DyingComments, "create", refuse)
    done = lab.publish(proposal)

    [stored] = lab.published()
    assert (done.status, done.error_code) == ("failed", "jira_error")
    assert done.page_url.endswith(f"/pages/{stored.id}")
