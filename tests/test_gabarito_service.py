from datetime import UTC, datetime, timedelta
from itertools import count

import pytest
from builders import evaluation_agent, mandate, snapshot, sqlite_engine

from plataforma.db import make_engine
from plataforma.domain import DomainError
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.evaluation.ports import Claims
from plataforma.evaluation.types import ClaimedFinding, Quote
from plataforma.gabarito.bundle import Bundle, dump_bundle, load_bundle
from plataforma.gabarito.measure import AgentMeasure
from plataforma.gabarito.service import GabaritoService, NotFoundError, PermissionDeniedError
from plataforma.gabarito.store import Store
from plataforma.gabarito.types import Disputed, Stale, Suite, Thresholds, Unlabeled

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
        Store(sqlite_engine(tmp_path / "var" / "db.sqlite")),
        StaticCatalog(CATALOG),
        clock=lambda: T0 + timedelta(seconds=next(ticks)),
        new_id=lambda: f"id{next(ids)}",
    )


@pytest.fixture
def active(service):
    service.create_suite("ana", SUITE)
    service.update_suite("ana", SUITE.id, {"status": "active"})
    return service


def measure(evaluator):
    return AgentMeasure(evaluation_agent(SUITE.agent_id), evaluator)


LIMITS_GAP = pytest.mark.xfail(
    strict=True, reason="a suite aceita casos sem limite de número e tamanho"
)


def limited(tmp_path):
    """Suite ativa num serviço que aceita 2 casos de até 50 caracteres."""
    from plataforma.config import GabaritoConfig

    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "var" / "db.sqlite")),
        StaticCatalog(CATALOG),
        clock=lambda: T0,
        limits=GabaritoConfig(max_cases=2, max_snapshot_chars=50),
    )
    service.create_suite("ana", SUITE)
    service.update_suite("ana", SUITE.id, {"status": "active"})
    return service


@LIMITS_GAP
def test_a_suite_takes_up_to_max_cases_and_a_snapshot_up_to_max_snapshot_chars(tmp_path):
    service = limited(tmp_path)
    small = snapshot("PSR-1", description="Migrar.", acceptance_criteria="p95 < 200 ms")
    big = snapshot("PSR-2", description="x" * 51)

    with pytest.raises(DomainError, match="50 caracteres"):
        service.add_case("bia", SUITE.id, big, [])
    service.add_case("bia", SUITE.id, small, [])
    service.add_case("bia", SUITE.id, small, [])
    with pytest.raises(DomainError, match="no máximo 2 casos"):
        service.add_case("bia", SUITE.id, small, [])


@LIMITS_GAP
def test_an_import_over_the_limits_is_refused_whole(tmp_path):
    service = limited(tmp_path)
    many = [raw_case(f"c{n}") for n in range(3)]

    with pytest.raises(DomainError, match="no máximo 2 casos"):
        service.import_bundle("ana", bundle(SUITE, many))

    assert service.list_cases(SUITE.id) == []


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

    def test_suite_covers_only_rules_of_its_agent(self, service):
        other = SUITE.model_copy(update={"id": "dor-smoke", "agent_id": "definition_of_ready"})

        with pytest.raises(DomainError, match="para o agente definition_of_ready: ARQ-014"):
            service.create_suite("ana", other)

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

    def test_refused_label_leaves_no_proposed_case(self, active):
        with pytest.raises(DomainError, match="não cobre o Mandate ARQ-999"):
            active.propose_case_from_run("bia", SUITE.id, "run-42", SNAP, "ARQ-999", "fail", "x")

        assert active.list_cases(SUITE.id) == []

    def test_case_queries_for_the_web(self, active):
        case = accepted_case(active)
        first = active.label("bia", case.id, "ARQ-014", "fail", "sem motivo")
        active.label("bia", case.id, "ARQ-014", "pass", "relendo, tem motivo")
        active.label("ana", case.id, "ARQ-014", "fail", "não vejo motivo")

        found, history = active.get_case(case.id)

        assert (found.id, found.status) == (case.id, "accepted")
        assert [label.verdict for label in history] == ["fail", "pass", "fail"]
        assert history[1].supersedes == first.id
        assert active.case_consensus(case.id) == {
            "ARQ-014": Disputed(votes={"bia": "pass", "ana": "fail"}),
            "ARQ-021": Unlabeled(),
        }
        assert [item.id for item in active.list_cases(SUITE.id, "accepted")] == [case.id]
        assert active.list_cases(SUITE.id, "proposed") == []
        with pytest.raises(NotFoundError):
            active.list_cases("nada")

    def test_consensus_asks_to_relabel_when_the_label_is_for_an_old_version(self, active, tmp_path):
        case = accepted_case(active)
        active.label("bia", case.id, "ARQ-014", "pass", "tem motivo")
        newer = StaticCatalog([CATALOG[0].model_copy(update={"version": 4}), CATALOG[1]])
        later = GabaritoService(Store(make_engine(f"sqlite:///{tmp_path}/var/db.sqlite")), newer)

        assert later.case_consensus(case.id)["ARQ-014"] == Stale(versions=[3])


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
        first = active.run_suite(SUITE.id, measure(both_pass), "abc")

        assert first.metrics.gate.passed
        assert first.metrics.suite.counts["correct"] == 2
        assert first.mandate_versions == {"ARQ-014": 3, "ARQ-021": 2}
        assert active.get_run(first.id) == first

        one_fail = FixedEvaluator({"ARQ-014": "fail", "ARQ-021": "pass"})
        second = active.run_suite(SUITE.id, measure(one_fail), None)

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
        run = active.run_suite(SUITE.id, measure(both_pass), None)

        assert {r.case_id for r in run.results} == {case.id}
        assert run.metrics.suite.counts["excluded"] == 2

    def test_run_refuses_non_active_suite(self, service):
        service.create_suite("ana", SUITE)

        with pytest.raises(DomainError, match="draft"):
            service.run_suite(SUITE.id, measure(FixedEvaluator({})), None)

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

        other = Store(sqlite_engine(tmp_path / "other.sqlite"))
        fresh = GabaritoService(other, StaticCatalog(CATALOG))
        first = fresh.import_bundle("ana", load_bundle(path))
        again = fresh.import_bundle("ana", load_bundle(path))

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
        service.import_bundle("ana", Bundle.model_validate(raw))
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
            service.import_bundle("ana", Bundle.model_validate(raw))


OTHER = SUITE.model_copy(update={"id": "outra"})


def raw_case(case_id, status="accepted", labels=()):
    return {
        "id": case_id,
        "snapshot": SNAP.model_dump(mode="json"),
        "status": status,
        "created_by": "bia",
        "created_at": T0.isoformat(),
        "labels": [
            {
                "mandate_id": "ARQ-014",
                "mandate_version": 3,
                "verdict": "pass",
                "rationale": "r",
                "author": "bia",
                **label,
            }
            for label in labels
        ],
    }


def raw_critique(target, target_id, suite_id=SUITE.id):
    return {
        "id": f"cr-{target}",
        "suite_id": suite_id,
        "target": target,
        "target_id": target_id,
        "kind": "other",
        "body": "b",
        "author": "bia",
        "created_at": T0.isoformat(),
    }


def bundle(suite=SUITE, cases=(), critiques=()):
    return Bundle.model_validate(
        {
            "suite": suite.model_dump(mode="json"),
            "cases": list(cases),
            "critiques": list(critiques),
        }
    )


class TestImportCuration:
    @pytest.fixture
    def other(self, service):
        service.import_bundle(
            "ana", bundle(OTHER, [raw_case("c-outra", labels=[{"id": "l-outra"}])])
        )
        return service

    def assert_untouched(self, service):
        with pytest.raises(NotFoundError):
            service.get_suite(SUITE.id)

    def test_owner_imports_with_file_status(self, service):
        service.import_bundle("ana", bundle(cases=[raw_case("c1")]))

        _, counts = service.get_suite(SUITE.id)

        assert counts == {"accepted": 1}

    def test_new_suite_requires_actor_among_bundle_owners(self, service):
        with pytest.raises(PermissionDeniedError, match="bia"):
            service.import_bundle("bia", bundle(cases=[raw_case("c1")]))
        self.assert_untouched(service)

    def test_non_owner_proposes_cases_without_touching_suite(self, service):
        service.create_suite("ana", SUITE)
        takeover = SUITE.model_copy(update={"owners": ["bia"], "name": "tomada"})
        critiques = [raw_critique("label", "l1")]

        summary = service.import_bundle(
            "bia", bundle(takeover, [raw_case("c1", labels=[{"id": "l1"}])], critiques)
        )

        suite, counts = service.get_suite(SUITE.id)
        assert suite == SUITE
        assert counts == {"proposed": 1}
        assert (summary.suite_created, summary.cases, summary.labels, summary.critiques) == (
            False,
            1,
            1,
            1,
        )

    def test_non_owner_import_keeps_scope_checks(self, other):
        other.create_suite("ana", SUITE)
        cases = [raw_case("c-nova"), raw_case("c-outra")]

        with pytest.raises(DomainError, match="caso c-outra já existe na suite outra"):
            other.import_bundle("bia", bundle(cases=cases))
        assert other.get_suite(SUITE.id)[1] == {}

    def test_case_id_from_another_suite_refuses_whole_bundle(self, other):
        cases = [raw_case("c-nova"), raw_case("c-outra", labels=[{"verdict": "fail"}])]

        with pytest.raises(DomainError, match="caso c-outra já existe na suite outra"):
            other.import_bundle("ana", bundle(cases=cases))
        self.assert_untouched(other)
        assert len(other.export_bundle(OTHER.id).cases[0].labels) == 1

    def test_label_id_from_another_suite_is_refused(self, other):
        cases = [raw_case("c1", labels=[{"id": "l-outra"}])]

        with pytest.raises(DomainError, match="rótulo l-outra já existe em outra suite"):
            other.import_bundle("ana", bundle(cases=cases))
        self.assert_untouched(other)

    def test_label_superseding_label_of_another_suite_is_refused(self, other):
        cases = [raw_case("c1", labels=[{"supersedes": "l-outra"}])]

        with pytest.raises(DomainError, match="substitui rótulo fora da suite"):
            other.import_bundle("ana", bundle(cases=cases))
        self.assert_untouched(other)

    @pytest.mark.parametrize(
        ("target", "target_id"),
        [("case", "c-outra"), ("label", "l-outra"), ("suite", "outra"), ("mandate", "ARQ-999")],
    )
    def test_critique_target_outside_suite_is_refused(self, other, target, target_id):
        critiques = [raw_critique(target, target_id)]

        with pytest.raises(DomainError, match=f"aponta para {target} {target_id} fora da suite"):
            other.import_bundle("ana", bundle(cases=[raw_case("c1")], critiques=critiques))
        self.assert_untouched(other)

    def test_critique_id_from_another_suite_is_refused(self, service):
        service.import_bundle(
            "ana", bundle(OTHER, critiques=[raw_critique("suite", "outra", suite_id="outra")])
        )

        with pytest.raises(DomainError, match="crítica cr-suite é de outra suite"):
            service.import_bundle("ana", bundle(critiques=[raw_critique("suite", SUITE.id)]))
        self.assert_untouched(service)

    def test_critique_targets_inside_suite_are_accepted(self, service):
        label = {"id": "l1"}
        critiques = [
            raw_critique(target, target_id)
            for target, target_id in [
                ("case", "c1"),
                ("label", "l1"),
                ("suite", SUITE.id),
                ("mandate", "ARQ-021"),
            ]
        ]

        summary = service.import_bundle(
            "ana", bundle(cases=[raw_case("c1", labels=[label])], critiques=critiques)
        )

        assert summary.critiques == 4


NARROW = SUITE.model_copy(update={"mandate_ids": ["ARQ-014"]})
SEEDED = {"c1", "c-retirado", "l-ana"}
LAST_YEAR = T0 - timedelta(days=365)


@pytest.fixture
def curated(service):
    """Suite gravada de ana só com ARQ-014: c1 aceito com o rótulo de ana, c-retirado retirado."""
    service.import_bundle(
        "ana",
        bundle(
            NARROW,
            [
                raw_case("c1", labels=[{"id": "l-ana", "author": "ana"}]),
                raw_case("c-retirado", status="retired"),
            ],
        ),
    )
    return service


def added(service):
    exported = service.export_bundle(SUITE.id)
    cases = [case for case in exported.cases if case.id not in SEEDED]
    labels = [label for case in exported.cases for label in case.labels if label.id not in SEEDED]
    return cases, labels


class TestImportByNonOwner:
    def test_forged_author_becomes_the_actor(self, curated):
        cases = [raw_case("c1", labels=[{"author": "ana", "verdict": "fail"}])]

        curated.import_bundle("bia", bundle(cases=cases))

        _, labels = added(curated)
        assert [(label.author, label.verdict) for label in labels] == [("bia", "fail")]

    def test_created_at_comes_from_the_server(self, curated):
        old = LAST_YEAR.isoformat()
        case = {**raw_case("c-nova", labels=[{"created_at": old}]), "created_at": old}

        curated.import_bundle("bia", bundle(cases=[case]))

        [new_case], [label] = added(curated)
        assert (new_case.status, new_case.created_by) == ("proposed", "bia")
        assert new_case.created_at >= T0 and label.created_at >= T0

    def test_supersedes_on_someone_elses_label_is_refused(self, curated):
        cases = [raw_case("c1", labels=[{"verdict": "fail", "supersedes": "l-ana"}])]

        with pytest.raises(DomainError, match="l-ana"):
            curated.import_bundle("bia", bundle(cases=cases))
        assert added(curated) == ([], [])

    def test_label_on_case_status_the_verb_refuses_is_refused(self, curated):
        cases = [raw_case("c-retirado", labels=[{}])]

        with pytest.raises(DomainError, match="retired"):
            curated.import_bundle("bia", bundle(cases=cases))
        assert added(curated) == ([], [])

    def test_resolved_critique_enters_open_without_resolution(self, curated):
        resolved = {
            **raw_critique("case", "c1"),
            "author": "ana",
            "status": "accepted",
            "resolution_note": "aceita",
            "resolved_by": "ana",
            "resolved_at": T0.isoformat(),
        }

        curated.import_bundle("bia", bundle(critiques=[resolved]))

        [critique] = curated.list_critiques(SUITE.id)
        assert (critique.status, critique.author) == ("open", "bia")
        assert (critique.resolution_note, critique.resolved_by, critique.resolved_at) == (
            None,
            None,
            None,
        )

    def test_label_on_mandate_outside_stored_suite_is_refused(self, curated):
        cases = [raw_case("c1", labels=[{"mandate_id": "ARQ-021", "mandate_version": 2}])]

        with pytest.raises(DomainError, match="fora da suite"):
            curated.import_bundle("bia", bundle(cases=cases))
        assert added(curated) == ([], [])

    def test_refused_bundle_writes_nothing(self, curated):
        before = curated.export_bundle(SUITE.id)
        cases = [raw_case("c-nova", labels=[{}]), raw_case("c-retirado", labels=[{}])]

        with pytest.raises(DomainError):
            curated.import_bundle(
                "bia", bundle(cases=cases, critiques=[raw_critique("case", "c1")])
            )
        assert curated.export_bundle(SUITE.id) == before
        assert curated.list_critiques(SUITE.id) == []


class TestImportByOwner:
    def test_restore_keeps_authors_status_and_dates(self, curated):
        old, later = LAST_YEAR.isoformat(), LAST_YEAR + timedelta(days=1)
        fix = {"id": "l-fix", "supersedes": "l-seed", "created_at": later.isoformat()}
        labels = [
            {"id": "l-seed", "author": "seed", "created_at": old},
            {**fix, "author": "seed"},
        ]
        case = {**raw_case("c2", labels=labels), "created_by": "seed", "created_at": old}
        critique = {
            **raw_critique("label", "l-seed"),
            "status": "accepted",
            "resolution_note": "ok",
            "resolved_by": "ana",
            "resolved_at": later.isoformat(),
        }

        curated.import_bundle("ana", bundle(cases=[case], critiques=[critique]))

        [restored], labels = added(curated)
        assert (restored.status, restored.created_by, restored.created_at) == (
            "accepted",
            "seed",
            LAST_YEAR,
        )
        restored_labels = [(lb.id, lb.author, lb.created_at, lb.supersedes) for lb in labels]
        assert restored_labels == [
            ("l-seed", "seed", LAST_YEAR, None),
            ("l-fix", "seed", later, "l-seed"),
        ]
        [stored] = curated.list_critiques(SUITE.id)
        assert (stored.status, stored.author, stored.resolved_by, stored.resolved_at) == (
            "accepted",
            "bia",
            "ana",
            later,
        )

    def test_restore_refuses_mandate_outside_stored_suite(self, curated):
        cases = [raw_case("c2", labels=[{"mandate_id": "ARQ-021", "mandate_version": 2}])]

        with pytest.raises(DomainError, match="fora da suite"):
            curated.import_bundle("ana", bundle(cases=cases))
        assert added(curated) == ([], [])
