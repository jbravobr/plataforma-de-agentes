from datetime import UTC, datetime, timedelta
from itertools import count

import pytest
from builders import mandate, snapshot

from plataforma.domain import DomainError
from plataforma.evaluation.ports import Claims
from plataforma.evaluation.types import ClaimedFinding, Quote
from plataforma.gabarito.bundle import Bundle, dump_bundle, load_bundle
from plataforma.gabarito.service import GabaritoService, NotFoundError, PermissionDeniedError
from plataforma.gabarito.store import Store, init_db
from plataforma.gabarito.types import Suite, Thresholds

T0 = datetime(2026, 11, 27, 12, tzinfo=UTC)
CATALOG = [
    mandate("ARQ-014", version=3, projects=["PSR"], issue_types=["Story"]),
    mandate(
        "ARQ-021",
        version=2,
        fields=("acceptance_criteria",),
        projects=["PSR"],
        issue_types=["Story"],
    ),
]
THRESHOLDS = Thresholds(
    max_false_fail_rate=0.0,
    max_false_pass_rate=0.0,
    max_inconclusive_rate=0.0,
    min_cases=1,
)
SUITE = Suite(
    id="sa-smoke",
    name="Smoke",
    agent_id="solution_architect",
    owners=["ana"],
    mandate_ids=["ARQ-014", "ARQ-021"],
    thresholds=THRESHOLDS,
)
SNAP = snapshot(
    "PSR-1", description="Migrar porque o suporte acaba.", acceptance_criteria="p95 < 200 ms"
)


@pytest.fixture
def service(tmp_path):
    ticks = count()
    ids = count(1)
    return GabaritoService(
        Store(init_db(tmp_path / "var" / "db.sqlite")),
        CATALOG,
        clock=lambda: T0 + timedelta(seconds=next(ticks)),
        new_id=lambda: f"id{next(ids)}",
    )


@pytest.fixture
def active(service):
    service.create_suite("ana", SUITE)
    service.update_suite("ana", SUITE.id, {"status": "active"})
    return service


def accepted_case(service, snap=SNAP):
    case = service.add_case("bia", SUITE.id, snap, ["tag"])
    service.transition_case("ana", case.id, "accept")
    return case


class FixedEvaluator:
    model_alias = "roteiro"
    prompt_version = "roteiro-v1"

    def __init__(self, status_by_mandate):
        self.status_by_mandate = status_by_mandate

    def evaluate(self, snap, mandates):
        return Claims(
            findings=[
                ClaimedFinding(
                    mandate_id=m.id,
                    status=self.status_by_mandate[m.id],
                    rationale="r",
                    evidence=[Quote(field=m.fields[0], excerpt=snap.fields[m.fields[0]][:5])],
                )
                for m in mandates
            ]
        )


class TestConfigure:
    def test_create_requires_actor_among_owners(self, service):
        with pytest.raises(PermissionDeniedError):
            service.create_suite("bia", SUITE)

    def test_create_rejects_unknown_mandate_and_duplicates(self, service):
        with pytest.raises(DomainError, match="ARQ-999"):
            service.create_suite("ana", SUITE.model_copy(update={"mandate_ids": ["ARQ-999"]}))
        service.create_suite("ana", SUITE)
        with pytest.raises(DomainError, match="já existe"):
            service.create_suite("ana", SUITE)

    def test_update_merges_thresholds_and_follows_state_machine(self, service):
        service.create_suite("ana", SUITE)

        updated = service.update_suite(
            "ana", SUITE.id, {"status": "active", "thresholds": {"min_cases": 5}}
        )

        assert updated.thresholds.min_cases == 5
        assert updated.thresholds.max_false_fail_rate == 0.0
        service.archive_suite("ana", SUITE.id)
        with pytest.raises(DomainError):
            service.update_suite("ana", SUITE.id, {"status": "active"})

    def test_only_owner_updates(self, service):
        service.create_suite("ana", SUITE)

        with pytest.raises(PermissionDeniedError):
            service.update_suite("bia", SUITE.id, {"name": "x"})

    def test_show_counts_cases_by_status(self, active):
        accepted_case(active)
        active.add_case("bia", SUITE.id, SNAP, [])

        _, counts = active.get_suite(SUITE.id)

        assert counts == {"accepted": 1, "proposed": 1}


class TestIncrement:
    def test_any_architect_proposes_only_owner_accepts(self, active):
        case = active.add_case("bia", SUITE.id, SNAP, ["x"])

        assert (case.status, case.created_by, case.source.kind) == ("proposed", "bia", "manual")
        with pytest.raises(PermissionDeniedError):
            active.transition_case("bia", case.id, "accept")
        assert active.transition_case("ana", case.id, "accept").status == "accepted"
        with pytest.raises(DomainError):
            active.transition_case("ana", case.id, "reject")

    def test_relabel_by_same_author_supersedes_previous(self, active):
        case = accepted_case(active)

        first = active.label("bia", case.id, "ARQ-014", "fail", "sem motivação")
        second = active.label("bia", case.id, "ARQ-014", "pass", "relendo, tem motivo")
        other = active.label("caio", case.id, "ARQ-014", "pass", "ok")

        assert first.supersedes is None
        assert second.supersedes == first.id
        assert other.supersedes is None
        assert second.mandate_version == 3

    def test_label_rules(self, active):
        case = active.add_case("bia", SUITE.id, SNAP, [])
        with pytest.raises(DomainError, match="não cobre"):
            active.label("bia", case.id, "ARQ-999", "fail", "r")
        active.transition_case("ana", case.id, "reject")
        with pytest.raises(DomainError, match="rejected"):
            active.label("bia", case.id, "ARQ-014", "fail", "r")
        with pytest.raises(NotFoundError):
            active.label("bia", "nada", "ARQ-014", "fail", "r")

    def test_propose_case_from_run(self, active):
        case, label = active.propose_case_from_run(
            "bia", SUITE.id, "run-42", SNAP, "ARQ-014", "fail", "o agente errou"
        )

        assert (case.status, case.source.kind, case.source.ref) == (
            "proposed",
            "run_feedback",
            "run-42",
        )
        assert (label.case_id, label.author, label.verdict) == (case.id, "bia", "fail")


class TestCritique:
    def test_label_wrong_accepted_changes_consensus(self, active):
        case = accepted_case(active)
        seed = active.label("seed", case.id, "ARQ-014", "fail", "semente")
        critique = active.open_critique(
            "bia", "label", seed.id, "label_wrong", "tem motivação", proposed_verdict="pass"
        )

        resolved = active.resolve_critique("ana", critique.id, True, "concordo")

        assert (resolved.status, resolved.resolved_by, resolved.resolution_note) == (
            "accepted",
            "ana",
            "concordo",
        )
        bundle = active.export_bundle(SUITE.id)
        labels = [label for item in bundle.cases for label in item.labels]
        relabel = labels[-1]
        assert (relabel.author, relabel.verdict, relabel.supersedes) == ("ana", "pass", seed.id)

    def test_case_critiques_move_the_case(self, active):
        irrelevant = accepted_case(active)
        thin = accepted_case(active)
        first = active.open_critique("bia", "case", irrelevant.id, "case_irrelevant", "fora")
        second = active.open_critique("bia", "case", thin.id, "snapshot_insufficient", "falta")

        active.resolve_critique("ana", first.id, True, "ok")
        active.resolve_critique("ana", second.id, True, "ok")

        _, counts = active.get_suite(SUITE.id)
        assert counts == {"retired": 1, "proposed": 1}

    def test_rejecting_has_no_effect_and_resolution_rules_hold(self, active):
        case = accepted_case(active)
        critique = active.open_critique("bia", "case", case.id, "case_irrelevant", "fora")

        with pytest.raises(DomainError, match="nota"):
            active.resolve_critique("ana", critique.id, False, "  ")
        with pytest.raises(PermissionDeniedError):
            active.resolve_critique("bia", critique.id, False, "não")
        active.resolve_critique("ana", critique.id, False, "o caso é relevante")
        with pytest.raises(DomainError, match="já resolvida"):
            active.resolve_critique("ana", critique.id, True, "mudei de ideia")
        assert active.get_suite(SUITE.id)[1] == {"accepted": 1}

    def test_mandate_critique_needs_suite_and_list_filters(self, active):
        with pytest.raises(DomainError, match="--suite"):
            active.open_critique("bia", "mandate", "ARQ-014", "mandate_ambiguous", "vago")
        active.open_critique(
            "bia", "mandate", "ARQ-014", "mandate_ambiguous", "vago", suite_id=SUITE.id
        )

        assert len(active.list_critiques(SUITE.id, "open")) == 1
        assert active.list_critiques(SUITE.id, "accepted") == []


class TestMeasure:
    def test_run_scores_saves_and_detects_regressions(self, active):
        case = accepted_case(active)
        active.label("seed", case.id, "ARQ-014", "pass", "r")
        active.label("seed", case.id, "ARQ-021", "pass", "r")

        both_pass = FixedEvaluator({"ARQ-014": "pass", "ARQ-021": "pass"})
        first = active.run_suite(SUITE.id, both_pass, "abc")

        assert first.metrics.gate.passed
        assert first.metrics.suite.counts["correct"] == 2
        assert first.mandate_versions == {"ARQ-014": 3, "ARQ-021": 2}
        assert active.get_run(first.id) == first

        one_fail = FixedEvaluator({"ARQ-014": "fail", "ARQ-021": "pass"})
        second = active.run_suite(SUITE.id, one_fail, None)

        assert not second.metrics.gate.passed
        assert [(r.mandate_id, r.after) for r in second.metrics.regressions] == [
            ("ARQ-014", "false_fail")
        ]
        assert active.last_run(SUITE.id).id == second.id

    def test_run_only_counts_accepted_cases_and_excludes_disputes(self, active):
        case = accepted_case(active)
        active.add_case("bia", SUITE.id, SNAP, [])
        active.label("ana", case.id, "ARQ-014", "pass", "r")
        active.label("bia", case.id, "ARQ-014", "fail", "r")

        both_pass = FixedEvaluator({"ARQ-014": "pass", "ARQ-021": "pass"})
        run = active.run_suite(SUITE.id, both_pass, None)

        assert {r.case_id for r in run.results} == {case.id}
        assert run.metrics.suite.counts["excluded"] == 2

    def test_run_refuses_non_active_suite(self, service):
        service.create_suite("ana", SUITE)

        with pytest.raises(DomainError, match="draft"):
            service.run_suite(SUITE.id, FixedEvaluator({}), None)

    def test_agreement(self, active):
        case = accepted_case(active)
        active.label("ana", case.id, "ARQ-014", "pass", "r")
        active.label("bia", case.id, "ARQ-014", "fail", "r")

        report = active.agreement(SUITE.id)

        assert report.mandates[0].disputed == [case.id]


class TestYaml:
    def test_export_import_round_trip_is_idempotent(self, active, tmp_path):
        case = accepted_case(active)
        label = active.label("seed", case.id, "ARQ-014", "pass", "r")
        active.open_critique("bia", "label", label.id, "label_wrong", "x", proposed_verdict="fail")
        exported = active.export_bundle(SUITE.id)
        path = tmp_path / "suite.yaml"
        path.write_text(dump_bundle(exported), encoding="utf-8")

        fresh = GabaritoService(Store(init_db(tmp_path / "other.sqlite")), CATALOG)
        first = fresh.import_bundle(load_bundle(path))
        again = fresh.import_bundle(load_bundle(path))

        assert (first.suite_created, first.cases, first.labels, first.critiques) == (True, 1, 1, 1)
        assert (again.suite_created, again.cases, again.labels, again.skipped) == (False, 0, 0, 3)
        assert fresh.export_bundle(SUITE.id) == exported

    def test_bundle_keeps_mapped_empty_fields_and_generates_stable_label_ids(self, service):
        raw = {
            "suite": SUITE.model_dump(mode="json"),
            "cases": [
                {
                    "id": "c1",
                    "snapshot": snapshot(acceptance_criteria=None).model_dump(mode="json"),
                    "status": "accepted",
                    "created_by": "seed",
                    "created_at": T0.isoformat(),
                    "labels": [
                        {
                            "mandate_id": "ARQ-021",
                            "mandate_version": 2,
                            "verdict": "fail",
                            "rationale": "vazio",
                            "author": "seed",
                        }
                    ],
                }
            ],
        }
        service.import_bundle(Bundle.model_validate(raw))
        exported = service.export_bundle(SUITE.id)

        assert exported.cases[0].snapshot.fields == {"acceptance_criteria": None}
        assert exported.cases[0].source.kind == "import"
        label = exported.cases[0].labels[0]
        assert label.created_at == T0 and len(label.id) == 12

    def test_import_rejects_label_outside_suite(self, service):
        raw = {
            "suite": SUITE.model_dump(mode="json"),
            "cases": [
                {
                    "id": "c1",
                    "snapshot": SNAP.model_dump(mode="json"),
                    "created_by": "seed",
                    "created_at": T0.isoformat(),
                    "labels": [
                        {
                            "mandate_id": "ARQ-999",
                            "mandate_version": 1,
                            "verdict": "fail",
                            "rationale": "r",
                            "author": "seed",
                        }
                    ],
                }
            ],
        }

        with pytest.raises(DomainError, match="fora da suite"):
            service.import_bundle(Bundle.model_validate(raw))
