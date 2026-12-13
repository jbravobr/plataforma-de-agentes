"""Métricas de operação no formato texto do Prometheus, calculadas do banco a cada leitura.

API e worker são processos diferentes, então nada fica em contador na memória: cada série sai
de uma consulta. Nas séries de run, `agent` é o agente do run; no run de workflow, o id do
workflow; no run do Builder, `builder`. `kind` diz qual dos três é.
"""

from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta
from math import ceil

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from plataforma.budget import Budget, cost_usd
from plataforma.builder.store import BuilderRequestRow
from plataforma.domain import Frozen
from plataforma.evaluation.ports import Usage
from plataforma.jira.connection import JiraConnectionRow
from plataforma.proposals.store import ProposalRow
from plataforma.runs.store import RunEventRow, RunRow

WINDOW = timedelta(hours=24)
QUANTILES = (0.5, 0.95)
SERIES: dict[str, tuple[str, str]] = {
    "plataforma_runs": ("gauge", "Runs por agente, tipo e status."),
    "plataforma_queue_depth": ("gauge", "Runs na fila (queued)."),
    "plataforma_queue_oldest_seconds": ("gauge", "Idade do run mais antigo na fila."),
    "plataforma_run_duration_seconds": (
        "gauge",
        "Duração dos runs terminados nas últimas 24 h, do início ao fim, por quantil.",
    ),
    "plataforma_run_errors_total": ("gauge", "Runs que falharam nas últimas 24 h, por erro."),
    "plataforma_llm_tokens": ("gauge", "Tokens gastos no dia (UTC), por orçamento e direção."),
    "plataforma_llm_cost_usd": ("gauge", "Custo do dia (UTC) em USD, por orçamento."),
    "plataforma_budget_limit_usd": ("gauge", "Teto diário em USD, por orçamento."),
    "plataforma_budget_provisional": (
        "gauge",
        "1 enquanto os tetos e os preços não vêm da medição da fase 1B.",
    ),
    "plataforma_proposals": ("gauge", "Propostas por tipo e status."),
    "plataforma_jira_connections": ("gauge", "Conexões do Jira por status."),
    "plataforma_builder_requests": ("gauge", "Pedidos ao Builder por status."),
    "plataforma_lease_reaped_total": (
        "gauge",
        "Runs devolvidos à fila por lease vencido nas últimas 24 h (eventos requeued).",
    ),
}


class Sample(Frozen):
    name: str
    labels: dict[str, str] = {}
    value: float


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _line(sample: Sample) -> str:
    labels = ",".join(f'{key}="{_escape(value)}"' for key, value in sample.labels.items())
    value = repr(float(sample.value))
    return f"{sample.name}{{{labels}}} {value}" if labels else f"{sample.name} {value}"


def render(samples: Iterable[Sample]) -> str:
    """O texto do Prometheus: HELP e TYPE de cada série de SERIES, na ordem dela, e as
    amostras da série embaixo."""
    by_name: dict[str, list[Sample]] = {}
    for sample in samples:
        by_name.setdefault(sample.name, []).append(sample)
    lines: list[str] = []
    for name, (kind, text) in SERIES.items():
        lines += [f"# HELP {name} {text}", f"# TYPE {name} {kind}"]
        lines += [_line(sample) for sample in by_name.get(name, [])]
    return "\n".join(lines) + "\n"


def quantile(values: list[float], q: float) -> float:
    """Quantil pelo posto mais próximo, sobre os valores já ordenados."""
    return values[max(ceil(q * len(values)) - 1, 0)]


def _subject(agent_id: str | None, workflow_id: str | None) -> str:
    return agent_id or workflow_id or "builder"


def collect(engine: Engine, budget: Budget, now: datetime) -> list[Sample]:
    since = now - WINDOW
    samples: list[Sample] = []
    with Session(engine) as session:
        counted = session.execute(
            select(
                RunRow.agent_id, RunRow.workflow_id, RunRow.kind, RunRow.status, func.count()
            ).group_by(RunRow.agent_id, RunRow.workflow_id, RunRow.kind, RunRow.status)
        )
        for agent_id, workflow_id, kind, status, total in counted:
            labels = {"agent": _subject(agent_id, workflow_id), "kind": kind, "status": status}
            samples.append(Sample(name="plataforma_runs", labels=labels, value=total))

        depth, oldest = session.execute(
            select(func.count(), func.min(RunRow.created_at)).where(RunRow.status == "queued")
        ).one()
        age = (now - oldest).total_seconds() if oldest is not None else 0.0
        samples.append(Sample(name="plataforma_queue_depth", value=depth))
        samples.append(Sample(name="plataforma_queue_oldest_seconds", value=max(age, 0.0)))

        ended = session.execute(
            select(
                RunRow.agent_id,
                RunRow.workflow_id,
                RunRow.kind,
                RunRow.status,
                RunRow.error_code,
                RunRow.started_at,
                RunRow.finished_at,
            ).where(RunRow.finished_at >= since)
        ).all()
        durations: dict[tuple[str, str], list[float]] = {}
        errors: Counter[tuple[str, str, str]] = Counter()
        for agent_id, workflow_id, kind, status, code, started, finished in ended:
            subject = _subject(agent_id, workflow_id)
            if started is not None:
                seconds = (finished - started).total_seconds()
                durations.setdefault((subject, kind), []).append(seconds)
            if status == "failed":
                errors[(subject, kind, code or "internal_error")] += 1
        for (subject, kind), values in sorted(durations.items()):
            values.sort()
            for q in QUANTILES:
                samples.append(
                    Sample(
                        name="plataforma_run_duration_seconds",
                        labels={"agent": subject, "kind": kind, "quantile": str(q)},
                        value=quantile(values, q),
                    )
                )
        for (subject, kind, code), total in sorted(errors.items()):
            labels = {"agent": subject, "kind": kind, "error_code": code}
            samples.append(Sample(name="plataforma_run_errors_total", labels=labels, value=total))

        for name, query in (
            (
                "plataforma_proposals",
                select(ProposalRow.kind, ProposalRow.status, func.count()).group_by(
                    ProposalRow.kind, ProposalRow.status
                ),
            ),
        ):
            for kind, status, total in session.execute(query):
                labels = {"kind": kind, "status": status}
                samples.append(Sample(name=name, labels=labels, value=total))
        for name, column in (
            ("plataforma_jira_connections", JiraConnectionRow.status),
            ("plataforma_builder_requests", BuilderRequestRow.status),
        ):
            for status, total in session.execute(select(column, func.count()).group_by(column)):
                samples.append(Sample(name=name, labels={"status": status}, value=total))

        reaped = session.scalar(
            select(func.count())
            .select_from(RunEventRow)
            .where(RunEventRow.kind == "requeued", RunEventRow.at >= since)
        )
        samples.append(Sample(name="plataforma_lease_reaped_total", value=reaped))

    spent: dict[str, float] = {}
    tokens_of: dict[tuple[str, str], Usage] = {}
    for key, alias, usage in budget.usage_today():
        previous = tokens_of.get((key, alias))
        tokens_of[(key, alias)] = usage if previous is None else previous + usage
        spent[key] = spent.get(key, 0.0) + cost_usd(budget.prices, alias, usage)
    for (key, alias), usage in sorted(tokens_of.items()):
        for direction, tokens in (("input", usage.input_tokens), ("output", usage.output_tokens)):
            labels = {"agent": key, "model": alias, "direction": direction}
            samples.append(Sample(name="plataforma_llm_tokens", labels=labels, value=tokens))
    for key, cost in sorted(spent.items()):
        samples.append(Sample(name="plataforma_llm_cost_usd", labels={"agent": key}, value=cost))
    for key, limit in sorted(budget.limits.items()):
        labels = {"agent": key}
        samples.append(Sample(name="plataforma_budget_limit_usd", labels=labels, value=limit))
    samples.append(Sample(name="plataforma_budget_provisional", value=int(budget.provisional)))
    return samples
