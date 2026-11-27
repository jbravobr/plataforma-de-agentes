from collections import Counter

from plataforma.evaluation.types import Evaluation, Finding
from plataforma.gabarito.types import (
    OUTCOMES,
    Agreed,
    AgreementReport,
    CaseResult,
    Consensus,
    Disputed,
    Gate,
    GateCheck,
    Label,
    MandateAgreement,
    Metrics,
    Outcome,
    OutcomeStats,
    Regression,
    Stale,
    Thresholds,
    Unlabeled,
)


def current_labels(labels: list[Label]) -> list[Label]:
    """Rótulo vigente de cada autor: o mais recente dele que nenhum outro rótulo substituiu."""
    superseded = {label.supersedes for label in labels if label.supersedes}
    latest: dict[str, Label] = {}
    for label in sorted(labels, key=lambda item: (item.created_at, item.id)):
        if label.id not in superseded:
            latest[label.author] = label
    return list(latest.values())


def consensus(labels: list[Label]) -> Consensus:
    votes = {label.author: label.verdict for label in current_labels(labels)}
    if not votes:
        return Unlabeled()
    if len(set(votes.values())) == 1:
        return Agreed(verdict=next(iter(votes.values())))
    return Disputed(votes=votes)


def expected(labels: list[Label], mandate_id: str, version: int | None) -> Consensus:
    """Consenso dos rótulos vigentes dados para a versão avaliada do Mandate (None: nenhuma
    versão vigente). O rótulo vigente de outra versão não conta; se só há desses, o caso pede
    rotular de novo."""
    current = current_labels([label for label in labels if label.mandate_id == mandate_id])
    same = [label for label in current if label.mandate_version == version]
    if current and not same:
        return Stale(versions=sorted({label.mandate_version for label in current}))
    return consensus(same)


def outcome(expected: Consensus, predicted: Finding) -> Outcome:
    if not isinstance(expected, Agreed):
        return "excluded"
    if predicted.reason == "invalid_evidence":
        return "invalid_evidence"
    if predicted.status == expected.verdict:
        return "correct"
    if predicted.status == "inconclusive":
        return "inconclusive"
    return "false_fail" if predicted.status == "fail" else "false_pass"


def not_applicable(mandate_id: str, mandate_version: int) -> Finding:
    return Finding(
        mandate_id=mandate_id,
        mandate_version=mandate_version,
        status="inconclusive",
        rationale="o mandate não se aplica a este caso",
        reason="no_applicable_mandates",
    )


def case_results(
    case_id: str,
    evaluation: Evaluation,
    mandate_versions: dict[str, int],
    labels: list[Label],
) -> list[CaseResult]:
    findings = {finding.mandate_id: finding for finding in evaluation.findings}
    results = []
    for mandate_id, version in mandate_versions.items():
        wanted = expected(labels, mandate_id, version)
        predicted = findings.get(mandate_id) or not_applicable(mandate_id, version)
        results.append(
            CaseResult(
                case_id=case_id,
                mandate_id=mandate_id,
                expected=wanted,
                predicted=predicted,
                outcome=outcome(wanted, predicted),
            )
        )
    return results


def outcome_stats(results: list[CaseResult]) -> OutcomeStats:
    """Taxas sobre os pontuados; só `excluded` é medido sobre o total."""
    counts = Counter(result.outcome for result in results)
    total = len(results)
    scored = total - counts["excluded"]

    def rate(name: Outcome) -> float:
        base = total if name == "excluded" else scored
        return counts[name] / base if base else 0.0

    return OutcomeStats(
        total=total,
        scored=scored,
        counts={name: counts[name] for name in OUTCOMES},
        rates={name: rate(name) for name in OUTCOMES},
    )


def gate(stats: OutcomeStats, cases_scored: int, thresholds: Thresholds) -> Gate:
    limits = [
        ("false_fail_rate", "false_fail", thresholds.max_false_fail_rate),
        ("false_pass_rate", "false_pass", thresholds.max_false_pass_rate),
        ("inconclusive_rate", "inconclusive", thresholds.max_inconclusive_rate),
        ("invalid_evidence_rate", "invalid_evidence", thresholds.max_invalid_evidence_rate),
    ]
    checks = [
        GateCheck(
            name=name,
            value=stats.rates[key],
            operator="<=",
            limit=limit,
            passed=stats.rates[key] <= limit,
        )
        for name, key, limit in limits
    ]
    checks.append(
        GateCheck(
            name="min_cases",
            value=cases_scored,
            operator=">=",
            limit=thresholds.min_cases,
            passed=cases_scored >= thresholds.min_cases,
        )
    )
    return Gate(passed=all(check.passed for check in checks), checks=checks)


def regressions(previous: list[CaseResult] | None, current: list[CaseResult]) -> list[Regression]:
    before = {(result.case_id, result.mandate_id): result.outcome for result in previous or []}
    return [
        Regression(
            case_id=result.case_id,
            mandate_id=result.mandate_id,
            before="correct",
            after=result.outcome,
        )
        for result in current
        if before.get((result.case_id, result.mandate_id)) == "correct"
        and result.outcome != "correct"
    ]


def compute_metrics(
    results: list[CaseResult],
    thresholds: Thresholds,
    previous: list[CaseResult] | None,
) -> Metrics:
    suite_stats = outcome_stats(results)
    mandate_ids = list(dict.fromkeys(result.mandate_id for result in results))
    cases_scored = len({result.case_id for result in results if result.outcome != "excluded"})
    return Metrics(
        suite=suite_stats,
        by_mandate={
            mandate_id: outcome_stats([r for r in results if r.mandate_id == mandate_id])
            for mandate_id in mandate_ids
        },
        cases_scored=cases_scored,
        gate=gate(suite_stats, cases_scored, thresholds),
        regressions=regressions(previous, results),
    )


def agreement(
    suite_id: str,
    mandate_ids: list[str],
    labels_by_case: dict[str, list[Label]],
    versions: dict[str, int],
) -> AgreementReport:
    """Concordância entre autores, só com os rótulos vigentes da versão em vigor de cada
    Mandate (`versions`); rótulo de outra versão não conta como voto."""
    report = []
    for mandate_id in mandate_ids:
        multi_author = 0
        disputed: list[str] = []
        for case_id, labels in sorted(labels_by_case.items()):
            current = [
                label
                for label in current_labels([lb for lb in labels if lb.mandate_id == mandate_id])
                if label.mandate_version == versions.get(mandate_id)
            ]
            if len(current) < 2:
                continue
            multi_author += 1
            if isinstance(consensus(current), Disputed):
                disputed.append(case_id)
        rate = (multi_author - len(disputed)) / multi_author if multi_author else None
        report.append(
            MandateAgreement(
                mandate_id=mandate_id,
                cases_with_multiple_authors=multi_author,
                agreement_rate=rate,
                disputed=disputed,
            )
        )
    return AgreementReport(suite_id=suite_id, mandates=report)
