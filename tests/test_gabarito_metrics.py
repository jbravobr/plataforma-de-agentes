from datetime import UTC, datetime, timedelta

import pytest

from plataforma.evaluation.types import Evaluation, Finding
from plataforma.gabarito.metrics import (
    agreement,
    case_results,
    compute_metrics,
    consensus,
    current_labels,
    gate,
    outcome,
    outcome_stats,
    regressions,
)
from plataforma.gabarito.types import (
    Agreed,
    CaseResult,
    Disputed,
    Label,
    Thresholds,
    Unlabeled,
)

T0 = datetime(2026, 11, 27, tzinfo=UTC)
VERSIONS = {"ARQ-014": 3, "ARQ-021": 2}


def label(
    label_id, author, verdict, minute=0, supersedes=None, mandate="ARQ-014", case="c1", version=3
):
    return Label(
        id=label_id,
        case_id=case,
        mandate_id=mandate,
        mandate_version=version,
        verdict=verdict,
        rationale="r",
        author=author,
        created_at=T0 + timedelta(minutes=minute),
        supersedes=supersedes,
    )


def finding(status, reason=None, mandate="ARQ-014"):
    return Finding(
        mandate_id=mandate, mandate_version=3, status=status, rationale="r", reason=reason
    )


class TestConsensus:
    def test_latest_label_per_author_counts(self):
        labels = [label("a1", "ana", "fail"), label("a2", "ana", "pass", 1, supersedes="a1")]

        assert current_labels(labels) == [labels[1]]
        assert consensus(labels) == Agreed(verdict="pass")

    def test_label_superseded_by_another_author_drops_out(self):
        labels = [label("s1", "seed", "fail"), label("r1", "ana", "pass", 1, supersedes="s1")]

        assert consensus(labels) == Agreed(verdict="pass")

    def test_divergent_authors_are_disputed(self):
        labels = [label("a1", "ana", "fail"), label("b1", "bia", "pass", 1)]

        assert consensus(labels) == Disputed(votes={"ana": "fail", "bia": "pass"})

    def test_no_labels_is_unlabeled(self):
        assert consensus([]) == Unlabeled()

    def test_agreeing_authors(self):
        labels = [label("a1", "ana", "fail"), label("b1", "bia", "fail", 1)]

        assert consensus(labels) == Agreed(verdict="fail")


@pytest.mark.parametrize(
    ("expected", "predicted", "result"),
    [
        (Agreed(verdict="fail"), finding("fail"), "correct"),
        (Agreed(verdict="pass"), finding("pass"), "correct"),
        (Agreed(verdict="inconclusive"), finding("inconclusive", "field_unmapped"), "correct"),
        (Agreed(verdict="pass"), finding("fail"), "false_fail"),
        (Agreed(verdict="inconclusive"), finding("fail"), "false_fail"),
        (Agreed(verdict="fail"), finding("pass"), "false_pass"),
        (Agreed(verdict="fail"), finding("inconclusive", "llm_refusal"), "inconclusive"),
        (Agreed(verdict="fail"), finding("inconclusive", "invalid_evidence"), "invalid_evidence"),
        (
            Agreed(verdict="inconclusive"),
            finding("inconclusive", "invalid_evidence"),
            "invalid_evidence",
        ),
        (Disputed(votes={"a": "pass", "b": "fail"}), finding("fail"), "excluded"),
        (Unlabeled(), finding("pass"), "excluded"),
    ],
)
def test_outcome(expected, predicted, result):
    assert outcome(expected, predicted) == result


def test_case_results_fill_not_applicable_mandates():
    evaluation = Evaluation(
        issue_key="PSR-9",
        overall="inconclusive",
        overall_reason="no_applicable_mandates",
        findings=[],
        mandates_used=[],
        model_alias="m",
        prompt_version="p",
        snapshot_hash="h",
    )
    labels = [
        label("s1", "seed", "inconclusive"),
        label("s2", "seed", "pass", mandate="ARQ-021", version=2),
    ]

    results = case_results("c1", evaluation, {"ARQ-014": 3, "ARQ-021": 2}, labels)

    assert [(r.mandate_id, r.predicted.reason, r.outcome) for r in results] == [
        ("ARQ-014", "no_applicable_mandates", "correct"),
        ("ARQ-021", "no_applicable_mandates", "inconclusive"),
    ]
    assert results[1].predicted.mandate_version == 2


def evaluated(*findings):
    return Evaluation(
        issue_key="PSR-9",
        overall="pass",
        overall_reason=None,
        findings=list(findings),
        mandates_used=[(item.mandate_id, item.mandate_version) for item in findings],
        model_alias="m",
        prompt_version="p",
        snapshot_hash="h",
    )


def test_label_for_an_old_version_is_not_expected_for_the_new_one():
    labels = [label("v2", "seed", "fail", version=2)]

    [only] = case_results("c1", evaluated(finding("pass")), {"ARQ-014": 3}, labels)

    assert (only.expected.kind, only.outcome) == ("stale", "excluded")


def test_old_version_label_of_one_author_does_not_dispute_the_current_one():
    labels = [label("a1", "ana", "fail", version=2), label("b1", "bia", "pass", 1)]

    [only] = case_results("c1", evaluated(finding("pass")), {"ARQ-014": 3}, labels)

    assert (only.expected, only.outcome) == (Agreed(verdict="pass"), "correct")


def result(outcome_name, case="c1", mandate="ARQ-014"):
    return CaseResult(
        case_id=case,
        mandate_id=mandate,
        expected=Agreed(verdict="pass"),
        predicted=finding("pass"),
        outcome=outcome_name,
    )


def test_stats_rates_use_scored_base_and_excluded_uses_total():
    stats = outcome_stats(
        [result("correct"), result("false_fail"), result("excluded"), result("correct")]
    )

    assert (stats.total, stats.scored) == (4, 3)
    assert stats.counts["correct"] == 2
    assert stats.rates["false_fail"] == pytest.approx(1 / 3)
    assert stats.rates["excluded"] == pytest.approx(1 / 4)


def test_stats_of_nothing_are_zero():
    stats = outcome_stats([])

    assert stats.rates["false_fail"] == 0.0 and stats.scored == 0


THRESHOLDS = Thresholds(
    max_false_fail_rate=0.25,
    max_false_pass_rate=0.0,
    max_inconclusive_rate=0.5,
    max_invalid_evidence_rate=0.0,
    min_cases=2,
)


def test_gate_passes_at_the_limits():
    stats = outcome_stats(
        [result("correct"), result("false_fail"), result("inconclusive"), result("correct")]
    )

    checked = gate(stats, cases_scored=2, thresholds=THRESHOLDS)

    assert checked.passed
    assert [c.name for c in checked.checks] == [
        "false_fail_rate",
        "false_pass_rate",
        "inconclusive_rate",
        "invalid_evidence_rate",
        "min_cases",
    ]


@pytest.mark.parametrize(
    ("outcomes", "cases", "failed"),
    [
        (["false_pass", "correct"], 2, "false_pass_rate"),
        (["false_fail", "correct"], 2, "false_fail_rate"),
        (["invalid_evidence", "correct", "correct", "correct"], 2, "invalid_evidence_rate"),
        (["inconclusive", "inconclusive", "correct"], 2, "inconclusive_rate"),
        (["correct"], 1, "min_cases"),
    ],
)
def test_gate_fails_on_each_threshold(outcomes, cases, failed):
    checked = gate(outcome_stats([result(name) for name in outcomes]), cases, THRESHOLDS)

    assert not checked.passed
    assert [c.name for c in checked.checks if not c.passed] == [failed]


def test_regressions_are_pairs_that_were_correct_and_are_not_anymore():
    previous = [result("correct", "c1"), result("false_fail", "c2"), result("correct", "c3")]
    current = [result("false_pass", "c1"), result("correct", "c2"), result("correct", "c3")]
    current.append(result("false_fail", "c4"))

    found = regressions(previous, current)

    assert [(r.case_id, r.before, r.after) for r in found] == [("c1", "correct", "false_pass")]
    assert regressions(None, current) == []


def test_compute_metrics_groups_by_mandate_and_counts_scored_cases():
    results = [
        result("correct", "c1", "ARQ-014"),
        result("excluded", "c1", "ARQ-021"),
        result("excluded", "c2", "ARQ-014"),
        result("excluded", "c2", "ARQ-021"),
    ]

    metrics = compute_metrics(results, THRESHOLDS, None)

    assert list(metrics.by_mandate) == ["ARQ-014", "ARQ-021"]
    assert metrics.cases_scored == 1
    assert not metrics.gate.passed


def test_agreement_report():
    labels_by_case = {
        "c1": [label("a", "ana", "fail"), label("b", "bia", "fail", 1)],
        "c2": [label("c", "ana", "fail", case="c2"), label("d", "bia", "pass", 1, case="c2")],
        "c3": [label("e", "ana", "pass", case="c3")],
    }

    report = agreement("s", ["ARQ-014", "ARQ-021"], labels_by_case, VERSIONS)

    first, second = report.mandates
    assert (first.cases_with_multiple_authors, first.agreement_rate) == (2, 0.5)
    assert first.disputed == ["c2"]
    assert (second.cases_with_multiple_authors, second.agreement_rate) == (0, None)


def test_agreement_compares_only_labels_of_the_version_in_force():
    labels_by_case = {"c1": [label("a", "ana", "fail", version=2), label("b", "bia", "pass", 1)]}

    [report] = agreement("s", ["ARQ-014"], labels_by_case, VERSIONS).mandates

    assert (report.cases_with_multiple_authors, report.disputed) == (0, [])
