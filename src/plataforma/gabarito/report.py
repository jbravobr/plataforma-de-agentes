from plataforma.gabarito.types import (
    OUTCOMES,
    Agreed,
    AgreementReport,
    CaseResult,
    Disputed,
    EvalRun,
    OutcomeStats,
    Stale,
)

WIDTH = {outcome: len(outcome) + 2 for outcome in OUTCOMES}


def _stats_row(name: str, stats: OutcomeStats) -> str:
    cells = "".join(f"{stats.counts[outcome]:>{WIDTH[outcome]}}" for outcome in OUTCOMES)
    return f"{name:<12}{stats.total:>7}{cells}"


def _expected(result) -> str:
    match result.expected:
        case Agreed(verdict=verdict):
            return verdict
        case Disputed(votes=votes):
            return "disputado (" + ", ".join(f"{a}={v}" for a, v in sorted(votes.items())) + ")"
        case Stale(versions=versions):
            old = ", ".join(f"v{version}" for version in versions)
            return f"rótulo de versão antiga ({old}): rotular de novo"
        case _:
            return "sem rótulo"


def pending(run: EvalRun) -> list[CaseResult]:
    """Disputados, sem rótulo ou com rótulo de versão antiga: ficam fora da métrica e pedem
    curadoria."""
    return [result for result in run.results if result.outcome == "excluded"]


def misses(run: EvalRun) -> list[CaseResult]:
    """Onde o avaliador errou contra o consenso."""
    return [result for result in run.results if result.outcome not in ("correct", "excluded")]


def render_run(run: EvalRun) -> str:
    metrics = run.metrics
    lines = [
        f"run {run.id} | suite {run.suite_id}",
        f"início {run.started_at.isoformat()} | modelo {run.model_alias} | "
        f"prompt {run.prompt_version} | git {run.git_sha or '-'}",
        "mandates: " + ", ".join(f"{key} v{value}" for key, value in run.mandate_versions.items()),
        f"casos pontuados: {metrics.cases_scored}",
        "",
        f"{'':<12}{'total':>7}" + "".join(f"{o:>{WIDTH[o]}}" for o in OUTCOMES),
        _stats_row("suite", metrics.suite),
        *(_stats_row(name, stats) for name, stats in metrics.by_mandate.items()),
        "",
        f"gate: {'PASSOU' if metrics.gate.passed else 'FALHOU'}",
    ]
    for check in metrics.gate.checks:
        mark = "ok  " if check.passed else "FALHA"
        lines.append(
            f"  [{mark}] {check.name:<22} {check.value:.3g} {check.operator} {check.limit:.3g}"
        )
    lines += ["", "regressões vs run anterior:"]
    lines += [
        f"  {item.case_id} {item.mandate_id}: {item.before} -> {item.after}"
        for item in metrics.regressions
    ] or ["  nenhuma"]
    lines += ["", "pendências (disputado, sem rótulo ou rótulo antigo, fora da métrica):"]
    lines += [
        f"  {result.case_id} {result.mandate_id}: {_expected(result)}" for result in pending(run)
    ] or ["  nenhuma"]
    lines += ["", "erros do avaliador:"]
    lines += [
        f"  {result.case_id} {result.mandate_id}: esperado {_expected(result)}, "
        f"previsto {result.predicted.status}"
        + (f" ({result.predicted.reason})" if result.predicted.reason else "")
        + f" -> {result.outcome}"
        for result in misses(run)
    ] or ["  nenhum"]
    return "\n".join(lines)


def render_agreement(report: AgreementReport) -> str:
    lines = [f"concordância entre autores | suite {report.suite_id}"]
    for item in report.mandates:
        rate = "-" if item.agreement_rate is None else f"{item.agreement_rate:.0%}"
        disputed = ", ".join(item.disputed) or "nenhum"
        lines.append(
            f"  {item.mandate_id}: {item.cases_with_multiple_authors} caso(s) com 2+ autores, "
            f"concordância {rate}, disputados: {disputed}"
        )
    return "\n".join(lines)
