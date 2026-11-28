from datetime import UTC, date, datetime, timedelta
from itertools import count

import pytest
from builders import TODAY, mandate
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from workers import AGENT_IDS, CONFIG

from plataforma.db import make_engine
from plataforma.domain import DomainError, InvalidTransitionError
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.evaluation.types import MandateScope
from plataforma.gabarito.service import NotFoundError
from plataforma.jira.fields import load_fields_config
from plataforma.mandates.lifecycle import NotOwnerError, SameEditorError
from plataforma.mandates.repository import DbCatalog, Mandates, OpenDraftExistsError
from plataforma.mandates.rules import IncompleteMandateError, UnknownFieldError
from plataforma.mandates.store import MandateRow
from plataforma.mandates.types import MandateDraft, RovoPrompt

pytestmark = pytest.mark.postgres

T0 = datetime(2026, 11, 27, 12, tzinfo=UTC)
SA = "solution_architect"


def body(**changes) -> MandateDraft:
    values = {
        "title": "Riscos listados",
        "text": "A Story lista os riscos.",
        "severity": "mandatory",
        "scope": MandateScope(projects=["PSR"], issue_types=["Story"]),
        "fields": ["description"],
        "agents": ["solution_architect"],
        "valid_from": date(2026, 1, 1),
        "source": "teste",
        "owner": "arquitetura",
    }
    return MandateDraft(**{**values, **changes})


@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def repo(engine):
    ticks = count()
    return Mandates(
        engine,
        clock=lambda: T0 + timedelta(seconds=next(ticks)),
        fields=load_fields_config(CONFIG.paths.jira_fields),
        agents=AGENT_IDS,
    )


@pytest.fixture
def catalog(engine):
    return DbCatalog(engine)


def approve(repo, mandate_id, version=1, **changes):
    """Fluxo completo com duas pessoas: ana edita e envia, bia aprova."""
    if version == 1:
        repo.create("ana", mandate_id, body(**changes), owners=["bia"])
    else:
        repo.new_draft("ana", mandate_id)
        repo.edit("ana", mandate_id, version, body(**changes).model_dump(mode="json"))
    repo.transition("ana", mandate_id, version, "submit")
    return repo.transition("bia", mandate_id, version, "approve")


def ids_in(catalog):
    return [(m.id, m.version) for m in catalog.active(TODAY, SA) if m.id.startswith("T-")]


class TestCatalog:
    def test_only_approved_and_in_force_enter_and_only_the_highest_version(self, repo, catalog):
        repo.create("ana", "T-DRAFT", body(), owners=["bia"])
        repo.create("ana", "T-REVIEW", body(), owners=["bia"])
        repo.transition("ana", "T-REVIEW", 1, "submit")
        approve(repo, "T-OK")
        approve(repo, "T-RETIRED")
        repo.transition("bia", "T-RETIRED", 1, "retire")
        repo.create("ana", "T-DISCARDED", body())
        repo.transition("ana", "T-DISCARDED", 1, "discard")
        approve(repo, "T-EXPIRED", valid_to=TODAY)
        approve(repo, "T-FUTURE", valid_from=TODAY + timedelta(days=1))
        approve(repo, "T-TWO")
        approve(repo, "T-TWO", version=2, text="Nova redação.")

        assert ids_in(catalog) == [("T-OK", 1), ("T-TWO", 2)]
        assert catalog.get("T-TWO", 1).text == "A Story lista os riscos."
        assert catalog.get("T-DRAFT", 1) is None

    def test_static_catalog_keeps_the_highest_approved_version_in_force(self):
        static = StaticCatalog(
            [
                mandate("A", version=1),
                mandate("A", version=3),
                mandate("A", version=4, status="draft"),
                mandate("B", version=2, valid_to=TODAY),
            ]
        )

        assert [(m.id, m.version) for m in static.active(TODAY, SA)] == [("A", 3)]
        assert static.get("A", 1).version == 1


class TestApproval:
    def test_approving_version_n_retires_n_minus_1(self, repo):
        approve(repo, "T-1")
        approve(repo, "T-1", version=2, text="Nova redação.")

        first, second = repo.versions("T-1")
        assert (first.status, first.superseded_by) == ("retired", 2)
        assert (second.status, second.approved_by) == ("approved", "bia")
        assert [(e.version, e.kind, e.actor) for e in repo.events("T-1")][-3:] == [
            (2, "review", "ana"),
            (1, "retired", "bia"),
            (2, "approved", "bia"),
        ]

    def test_retiring_n_minus_1_rolls_back_with_a_failed_approval(self, repo, monkeypatch):
        approve(repo, "T-1")
        repo.new_draft("ana", "T-1")
        repo.transition("ana", "T-1", 2, "submit")
        original = Mandates._event

        def fail_on_approved(session, row, *args):
            if row.status == "approved":
                raise RuntimeError("queda no meio da aprovação")
            original(session, row, *args)

        monkeypatch.setattr(Mandates, "_event", staticmethod(fail_on_approved))
        with pytest.raises(RuntimeError):
            repo.transition("bia", "T-1", 2, "approve")

        assert [record.status for record in repo.versions("T-1")] == ["approved", "review"]

    def test_last_editor_does_not_approve(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia"])
        repo.transition("ana", "T-1", 1, "submit")

        with pytest.raises(SameEditorError):
            repo.transition("ana", "T-1", 1, "approve")

    def test_submit_does_not_make_the_submitter_the_editor(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia"])
        repo.transition("bia", "T-1", 1, "submit")

        assert repo.transition("bia", "T-1", 1, "approve").approved_by == "bia"

    def test_non_owner_does_not_approve_ask_changes_or_retire(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia"])
        repo.transition("ana", "T-1", 1, "submit")

        for event in ("approve", "request_changes"):
            with pytest.raises(NotOwnerError):
                repo.transition("caio", "T-1", 1, event)
        repo.transition("bia", "T-1", 1, "approve")
        with pytest.raises(NotOwnerError):
            repo.transition("caio", "T-1", 1, "retire")

    def test_request_changes_returns_to_draft_with_the_note(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia"])
        repo.transition("ana", "T-1", 1, "submit")

        back = repo.transition("bia", "T-1", 1, "request_changes", "explique o risco")

        assert (back.status, back.review_note, back.edited_by) == (
            "draft",
            "explique o risco",
            "ana",
        )


TWO_PEOPLE_GAP = pytest.mark.xfail(
    strict=True,
    reason="aprovar não confere a versão exibida, a regra das duas pessoas só olha o último "
    "editor, e qualquer pessoa edita e descarta o rascunho",
)


class TestTwoPeople:
    @TWO_PEOPLE_GAP
    def test_approval_is_bound_to_the_version_the_approver_saw(self, repo):
        from plataforma.mandates.lifecycle import MandateChangedError

        repo.create("ana", "T-1", body(), owners=["bia"])
        shown = repo.transition("ana", "T-1", 1, "submit")
        repo.transition("bia", "T-1", 1, "request_changes", "explique o risco")
        repo.edit("ana", "T-1", 1, {"text": "Outra redação, que a bia não leu."})
        repo.transition("ana", "T-1", 1, "submit")

        with pytest.raises(MandateChangedError):
            repo.transition("bia", "T-1", 1, "approve", shown_updated_at=shown.updated_at)
        with pytest.raises(MandateChangedError):
            repo.transition("bia", "T-1", 1, "approve")
        current = repo.version("T-1", 1)
        approved = repo.transition(
            "bia", "T-1", 1, "approve", shown_updated_at=current.updated_at
        )
        assert (approved.status, approved.body.text) == (
            "approved",
            "Outra redação, que a bia não leu.",
        )

    @TWO_PEOPLE_GAP
    def test_whoever_wrote_any_part_of_the_version_does_not_approve(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia", "caio"])
        repo.edit("ana", "T-1", 1, {"text": "Texto da ana."})
        repo.edit("bia", "T-1", 1, {"title": "Título da bia"})
        shown = repo.transition("bia", "T-1", 1, "submit")

        for author in ("ana", "bia"):
            with pytest.raises(SameEditorError):
                repo.transition(author, "T-1", 1, "approve", shown_updated_at=shown.updated_at)
        approved = repo.transition("caio", "T-1", 1, "approve", shown_updated_at=shown.updated_at)
        assert approved.approved_by == "caio"

    @TWO_PEOPLE_GAP
    def test_the_creator_who_never_edited_does_not_approve_either(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia", "caio"])
        repo.edit("bia", "T-1", 1, {"title": "Título da bia"})
        shown = repo.transition("bia", "T-1", 1, "submit")

        with pytest.raises(SameEditorError):
            repo.transition("ana", "T-1", 1, "approve", shown_updated_at=shown.updated_at)

    @TWO_PEOPLE_GAP
    def test_only_owners_and_the_creator_edit_or_discard_the_draft(self, repo):
        repo.create("ana", "T-1", body(), owners=["bia"])

        with pytest.raises(NotOwnerError):
            repo.edit("caio", "T-1", 1, {"text": "Texto do caio."})
        with pytest.raises(NotOwnerError):
            repo.transition("caio", "T-1", 1, "discard")
        assert repo.edit("bia", "T-1", 1, {"text": "Texto da bia."}).edited_by == "bia"
        assert repo.transition("ana", "T-1", 1, "discard").status == "discarded"
        assert repo.version("T-1", 1).body.text == "Texto da bia."


class TestDrafts:
    def test_approved_version_is_immutable(self, repo):
        approve(repo, "T-1")

        with pytest.raises(InvalidTransitionError):
            repo.edit("ana", "T-1", 1, {"text": "outra"})
        assert repo.version("T-1", 1).body.text == "A Story lista os riscos."

    def test_editing_an_approved_rule_opens_version_plus_one_and_only_one(self, repo):
        approve(repo, "T-1")

        draft = repo.new_draft("caio", "T-1")

        assert (draft.version, draft.status, draft.owners, draft.edited_by) == (
            2,
            "draft",
            ["ana", "bia"],
            "caio",
        )
        assert draft.body == repo.version("T-1", 1).body
        with pytest.raises(OpenDraftExistsError):
            repo.new_draft("caio", "T-1")

    def test_database_refuses_a_second_open_version(self, repo, engine):
        repo.create("ana", "T-1", body())
        row = MandateRow(
            id="T-1",
            version=2,
            status="review",
            body=body().model_dump(mode="json"),
            owners=["ana"],
            created_by="ana",
            edited_by="ana",
            provenance={"kind": "manual", "imported_by": "ana", "imported_at": T0.isoformat()},
            created_at=T0,
            updated_at=T0,
        )
        with pytest.raises(IntegrityError), Session(engine) as session, session.begin():
            session.add(row)

    def test_draft_accepts_missing_fields_and_submit_refuses_them(self, repo):
        repo.create("ana", "T-1", MandateDraft(title="Só o título", text="texto"))

        with pytest.raises(IncompleteMandateError, match="falta a severidade"):
            repo.transition("ana", "T-1", 1, "submit")
        assert repo.version("T-1", 1).status == "draft"

    def test_submit_refuses_a_logical_field_outside_the_toml(self, repo):
        repo.create("ana", "T-1", body(fields=["description", "riscos"]))

        with pytest.raises(UnknownFieldError, match="riscos"):
            repo.transition("ana", "T-1", 1, "submit")

    def test_project_field_counts_only_for_that_project(self, repo):
        other = MandateScope(projects=["OPS"], issue_types=None)
        repo.create("ana", "T-1", body(fields=["acceptance_criteria"], scope=other))
        repo.create("ana", "T-2", body(fields=["acceptance_criteria"]))

        with pytest.raises(UnknownFieldError):
            repo.transition("ana", "T-1", 1, "submit")
        assert repo.transition("ana", "T-2", 1, "submit").status == "review"

    def test_edit_merges_sent_fields_and_only_owners_change_owners(self, repo):
        repo.create("ana", "T-1", MandateDraft(title="t", text="x"))

        edited = repo.edit("caio", "T-1", 1, {"severity": "guidance"})
        assert (edited.body.title, edited.body.severity, edited.edited_by) == (
            "t",
            "guidance",
            "caio",
        )
        with pytest.raises(NotOwnerError):
            repo.edit("caio", "T-1", 1, {}, owners=["caio"])
        assert repo.edit("ana", "T-1", 1, {}, owners=["ana", "bia"]).owners == ["ana", "bia"]

    def test_create_refuses_an_existing_id_and_reads_report_missing(self, repo):
        repo.create("ana", "T-1", body())

        with pytest.raises(DomainError, match="já existe"):
            repo.create("bia", "T-1", body())
        with pytest.raises(NotFoundError):
            repo.version("T-1", 9)
        with pytest.raises(NotFoundError):
            repo.versions("T-9")

    def test_latest_lists_the_last_version_of_each_id(self, repo):
        approve(repo, "T-1")
        repo.new_draft("ana", "T-1")
        repo.create("ana", "T-2", body(title="Outra coisa"))

        latest = {r.id: (r.version, r.status) for r in repo.latest() if r.id.startswith("T-")}
        assert latest == {"T-1": (2, "draft"), "T-2": (1, "draft")}
        assert [r.id for r in repo.latest(q="outra")] == ["T-2"]
        assert [r.id for r in repo.latest(status="approved") if r.id.startswith("T-")] == []


def rovo(prompt="Aponte falha se faltar o plano de rollback.", **extra) -> RovoPrompt:
    return RovoPrompt(
        confluence_url="https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/1003/Rollback",
        page_title="Plano de rollback",
        prompt=prompt,
        captured_at=T0,
        **extra,
    )


class TestRovoImport:
    def test_a_new_prompt_for_an_imported_page_is_the_next_draft_of_the_same_id(self, repo):
        [first] = repo.import_rovo("ana", [rovo()], SA)
        repo.transition("ana", first.mandate_id, 1, "discard")

        [second] = repo.import_rovo("ana", [rovo("Aponte falha sem rollback testado.")], SA)
        [same] = repo.import_rovo("bia", [rovo("Aponte falha sem rollback testado.")], SA)

        assert (second.mandate_id, second.version, second.result) == (
            first.mandate_id,
            2,
            "created",
        )
        assert (same.version, same.result) == (2, "unchanged")
        record = repo.version(first.mandate_id, 2)
        assert (record.status, record.provenance.prompt) == (
            "draft",
            "Aponte falha sem rollback testado.",
        )

    def test_a_new_prompt_while_the_draft_is_open_is_refused(self, repo):
        repo.import_rovo("ana", [rovo()], SA)

        with pytest.raises(OpenDraftExistsError):
            repo.import_rovo("ana", [rovo("Outro texto.")], SA)

    def test_import_into_an_approved_rule_opens_a_draft_and_keeps_the_approved_one(
        self, repo, catalog
    ):
        [loaded] = repo.import_rovo("ana", [rovo(id="ARQ-014")], SA)

        assert (loaded.mandate_id, loaded.version, loaded.result) == ("ARQ-014", 4, "created")
        draft = repo.version("ARQ-014", 4)
        assert (draft.status, draft.body.title, draft.body.fields) == (
            "draft",
            "Plano de rollback",
            ["description"],
        )
        assert ("ARQ-014", 3) in [(m.id, m.version) for m in catalog.active(TODAY, SA)]

    def test_the_provenance_survives_the_edits_of_the_draft(self, repo):
        [loaded] = repo.import_rovo("ana", [rovo()], SA)

        repo.edit("bia", loaded.mandate_id, 1, {"title": "Rollback testado", "text": "outra"})

        record = repo.version(loaded.mandate_id, 1)
        assert record.provenance.prompt == "Aponte falha se faltar o plano de rollback."
        assert record.provenance.page_title == "Plano de rollback"
