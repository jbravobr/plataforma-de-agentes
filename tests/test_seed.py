from pathlib import Path

from builders import sqlite_engine

from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.mandates import StaticCatalog, load_mandates
from plataforma.gabarito.bundle import load_bundle
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "eval" / "seed" / "solution_architect.yaml"


def test_seed_has_twelve_accepted_cases_labeled_by_seed_for_both_mandates():
    bundle = load_bundle(SEED)

    assert bundle.suite.id == "solution_architect-smoke"
    assert bundle.suite.status == "active"
    assert len(bundle.cases) == 12
    assert all(case.status == "accepted" for case in bundle.cases)
    for case in bundle.cases:
        assert sorted(label.mandate_id for label in case.labels) == ["ARQ-014", "ARQ-021"]
        assert {label.author for label in case.labels} == {"seed"}
    borderline = [case.id for case in bundle.cases if "borderline" in case.tags]
    assert borderline == ["sa-11", "sa-12"]


def test_seed_runs_end_to_end_with_the_fake_evaluator(tmp_path):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")), StaticCatalog.from_yaml(ROOT / "mandates")
    )
    service.import_bundle("arquitetura", load_bundle(SEED))

    run = service.run_suite("solution_architect-smoke", HeuristicEvaluator(), None)

    outcomes = {(r.case_id, r.mandate_id): (r.outcome, r.predicted.reason) for r in run.results}
    assert run.metrics.cases_scored == 12
    assert run.metrics.gate.passed
    assert outcomes[("sa-06", "ARQ-021")] == ("correct", "field_unmapped")
    assert outcomes[("sa-07", "ARQ-014")] == ("correct", "no_applicable_mandates")
    assert outcomes[("sa-02", "ARQ-021")] == ("correct", None)
    assert outcomes[("sa-08", "ARQ-014")] == ("correct", None)


DOR_SEED = ROOT / "eval" / "seed" / "definition_of_ready.yaml"
DOR_RULES = ["DOR-001", "DOR-002", "DOR-003", "DOR-004"]


def test_dor_rules_are_examples_bound_only_to_the_definition_of_ready():
    rules = [m for m in load_mandates(ROOT / "mandates") if m.id.startswith("DOR-")]

    assert [m.id for m in rules] == DOR_RULES
    assert all(m.example and m.agents == ["definition_of_ready"] for m in rules)
    assert [m.fields[0] for m in rules] == [
        "acceptance_criteria",
        "description",
        "description",
        "summary",
    ]
    assert [m.severity for m in rules] == ["mandatory", "mandatory", "mandatory", "guidance"]


def test_dor_seed_has_twelve_accepted_cases_labeled_by_seed_for_the_four_rules():
    bundle = load_bundle(DOR_SEED)

    assert (bundle.suite.id, bundle.suite.agent_id) == (
        "definition_of_ready-smoke",
        "definition_of_ready",
    )
    assert bundle.suite.thresholds == load_bundle(SEED).suite.thresholds
    assert len(bundle.cases) == 12
    assert all(case.status == "accepted" for case in bundle.cases)
    for case in bundle.cases:
        assert sorted(label.mandate_id for label in case.labels) == DOR_RULES
        assert {label.author for label in case.labels} == {"seed"}
    [tie] = [case for case in bundle.cases if "empate-no-campo" in case.tags]
    verdicts = {label.mandate_id: label.verdict for label in tie.labels}
    assert (verdicts["DOR-002"], verdicts["DOR-003"]) == ("pass", "fail")


def test_dor_seed_gate_passes_with_the_fake_evaluator(tmp_path):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")), StaticCatalog.from_yaml(ROOT / "mandates")
    )
    service.import_bundle("arquitetura", load_bundle(DOR_SEED))

    run = service.run_suite("definition_of_ready-smoke", HeuristicEvaluator(), None)

    outcomes = {(r.case_id, r.mandate_id): (r.outcome, r.predicted.reason) for r in run.results}
    assert run.metrics.cases_scored == 12
    assert run.metrics.gate.passed
    assert run.mandate_versions == dict.fromkeys(DOR_RULES, 1)
    assert outcomes[("dor-02", "DOR-002")] == ("correct", None)
    assert outcomes[("dor-02", "DOR-003")] == ("correct", None)
    assert outcomes[("dor-07", "DOR-004")] == ("correct", "no_applicable_mandates")
    assert outcomes[("dor-08", "DOR-001")] == ("correct", "field_unmapped")
