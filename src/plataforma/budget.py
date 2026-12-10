"""Orçamento de custo: o uso de tokens de cada chamada ao modelo, por chave de orçamento, e o
teto diário (UTC) em USD de cada chave.

A chave é o id do agente que gastou, ou `builder` para o assistente do Builder. O uso fica no
banco (`llm_usage`), uma linha por gasto. O custo é resolvido linha a linha, na leitura: a linha
com o custo que o provedor informou vale esse custo; a linha sem custo vale os tokens × a
tabela `[prices]` vigente. Trocar um preço provisório pelo medido na 1B recalcula o gasto do dia
sem migrar nada. Alias sem preço conta como custo zero, com aviso no log: o fake não informa uso
e custa zero por isso, não por falta de preço.

O pedido novo também conta o trabalho que ainda vai gastar: cada run pendente (queued, running
ou waiting) da chave reserva `[budget] reserve_usd` dela, e o pai de workflow reserva pelos
passos que ainda não terminaram. A resposta do Builder em andamento reserva numa linha de
`llm_usage` que vira o gasto real quando ela chega. Checagem e entrada acontecem na mesma
transação, com uma trava por chave: pedidos simultâneos entram um de cada vez.
"""

import logging
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, time
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import Engine, Float, Index, Integer, String, Uuid, func, select, text, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from plataforma.config import BudgetConfig, Price
from plataforma.db import Base, UtcDateTime
from plataforma.domain import DomainError
from plataforma.evaluation.ports import Usage
from plataforma.modelo.medidor import medir
from plataforma.runs.lifecycle import FINAL
from plataforma.runs.store import RunRow
from plataforma.runs.types import JobInput, JobKind, RunStatus

logger = logging.getLogger(__name__)

TOKENS_PER_PRICE = 1_000_000
"""`[prices]` é em USD por milhão de tokens."""
BUILDER = "builder"
"""A chave de orçamento do assistente do Builder, que conversa na API, fora de qualquer run."""
PENDING: tuple[RunStatus, ...] = ("queued", "running", "waiting")
LOCK_SPACE = 0x6F72_6361
"""Primeiro inteiro do pg_advisory_xact_lock(int, int) do orçamento; o segundo é o hash da
chave."""
StepsOf = Callable[[str], list[str]]
"""Os agentes dos passos de um workflow, na ordem, pelo id dele."""
CasesOf = Callable[[str], int]
"""Os casos aceitos de uma suite, pelo id dela: quantos runs do agente um eval faz."""


class DayUsage(NamedTuple):
    budget_key: str
    model_alias: str
    usage: Usage


class LlmUsageRow(Base):
    """Um gasto de tokens: o run que gastou (run da fila ou passo de workflow) ou o pedido ao
    Builder cuja resposta gastou. `reserved_usd` só é maior que zero enquanto a resposta do
    Builder está em andamento. Sem chave estrangeira, como a auditoria."""

    __tablename__ = "llm_usage"
    __table_args__ = (Index("ix_llm_usage_budget_key_created_at", "budget_key", "created_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    budget_key: Mapped[str] = mapped_column(String(100))
    model_alias: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    reserved_usd: Mapped[float] = mapped_column(Float, server_default=text("0"))
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    builder_request_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())


def spent_since(before: Usage | None, after: Usage | None) -> Usage | None:
    """O que um run gastou entre dois resultados gravados. O uso de um run é cumulativo: o
    resultado de quem retoma depois da espera repete o uso de antes, e só a diferença é gasto
    novo. None quando nada foi gasto."""
    if after is None:
        return None
    base = before or Usage(input_tokens=0, output_tokens=0)
    cost = None if after.cost_usd is None else max(after.cost_usd - (base.cost_usd or 0.0), 0.0)
    spent = Usage(
        input_tokens=max(after.input_tokens - base.input_tokens, 0),
        output_tokens=max(after.output_tokens - base.output_tokens, 0),
        cost_usd=cost,
    )
    return spent if spent.input_tokens or spent.output_tokens or cost else None


def usage_row(
    budget_key: str,
    model_alias: str | None,
    usage: Usage,
    at: datetime,
    *,
    run_id: UUID | None = None,
    builder_request_id: UUID | None = None,
) -> LlmUsageRow:
    return LlmUsageRow(
        budget_key=budget_key,
        model_alias=model_alias or "",
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=usage.cost_usd,
        reserved_usd=0.0,
        run_id=run_id,
        builder_request_id=builder_request_id,
        created_at=at,
    )


def cost_usd(prices: Mapping[str, Price], model_alias: str, usage: Usage) -> float:
    if usage.cost_usd is not None:
        return usage.cost_usd
    price = prices.get(model_alias)
    if price is None:
        if usage.input_tokens or usage.output_tokens:
            logger.warning("alias sem preço em [prices]; custo zero", extra={"model": model_alias})
        return 0.0
    return (
        usage.input_tokens * price.input + usage.output_tokens * price.output
    ) / TOKENS_PER_PRICE


DEMAND: dict[JobKind, Callable[[Any, StepsOf, CasesOf], Counter[str]]] = {
    "agent_run": lambda job, _steps, _cases: Counter({job.agent_id: 1}),
    "suite_eval": lambda job, _steps, cases: Counter({job.agent_id: cases(job.suite_id)}),
    "proposal": lambda job, _steps, _cases: Counter({job.agent_id: 1}),
    "generation": lambda job, _steps, _cases: Counter({job.agent_id: 1}),
    "workflow": lambda job, steps, _cases: Counter(steps(job.workflow_id)),
    "builder": lambda _job, _steps, _cases: Counter(),
}
"""Quantos runs de cada chave um pedido põe para gastar: um do agente do job; no gabarito, um
por caso aceito da suite; no workflow, um por passo, no orçamento do agente do passo (o pai
não gasta). O run do Builder só fala com o GitHub; quem gasta é a conversa, na chave
`builder`."""


class BudgetExceededError(DomainError):
    def __init__(
        self, budget_key: str, spent: float, reserved: float, limit: float, provisional: bool
    ):
        note = " (valores provisórios)" if provisional else ""
        held = f", mais US$ {reserved:.4f} reservados para o que está pendente" if reserved else ""
        super().__init__(
            f"o orçamento diário de {budget_key} acabou: US$ {spent:.4f} gastos hoje (UTC)"
            f"{held}, de um limite de US$ {limit:.4f}{note}"
        )
        self.budget_key = budget_key
        self.spent = spent
        self.reserved = reserved
        self.limit = limit


def day_start(now: datetime) -> datetime:
    return datetime.combine(now.astimezone(UTC).date(), time(), UTC)


class Budget:
    """O gasto do dia por chave e a recusa do pedido que passaria do teto. O run que já está na
    fila nunca é cancelado: o teto só barra a entrada. `reserve`: o custo estimado de um run
    pendente por chave; vazio com o avaliador fake, que custa zero."""

    def __init__(
        self,
        engine: Engine,
        config: BudgetConfig,
        prices: Mapping[str, Price],
        clock: Callable[[], datetime],
        steps: StepsOf = lambda _workflow_id: [],
        reserve: Mapping[str, float] | None = None,
        cases: CasesOf = lambda _suite_id: 1,
    ):
        self._engine = engine
        self._config = config
        self._prices = prices
        self._clock = clock
        self._steps = steps
        self._cases = cases
        self._reserve = config.reserve_usd if reserve is None else reserve

    @property
    def provisional(self) -> bool:
        return self._config.provisional

    @property
    def limits(self) -> Mapping[str, float]:
        return self._config.daily_usd

    @property
    def prices(self) -> Mapping[str, Price]:
        return self._prices

    def demand(self, job: JobInput) -> Counter[str]:
        return DEMAND[job.kind](job, self._steps, self._cases)

    # -- leitura -----------------------------------------------------------

    def _today(self, session: Session) -> tuple[list[DayUsage], Counter[str]]:
        query = (
            select(
                LlmUsageRow.budget_key,
                LlmUsageRow.model_alias,
                func.sum(LlmUsageRow.input_tokens),
                func.sum(LlmUsageRow.output_tokens),
                func.sum(LlmUsageRow.cost_usd),
                func.sum(LlmUsageRow.reserved_usd),
            )
            .where(LlmUsageRow.created_at >= day_start(self._clock()))
            .group_by(
                LlmUsageRow.budget_key, LlmUsageRow.model_alias, LlmUsageRow.cost_usd.is_(None)
            )
        )
        usage: list[DayUsage] = []
        reserved: Counter[str] = Counter()
        for key, alias, spent_in, spent_out, cost, held in session.execute(query):
            used = Usage(input_tokens=spent_in, output_tokens=spent_out, cost_usd=cost)
            usage.append(DayUsage(key, alias, used))
            reserved[key] += held or 0.0
        return usage, reserved

    def usage_today(self) -> list[DayUsage]:
        with Session(self._engine) as session:
            return self._today(session)[0]

    def _spent(self, usage: list[DayUsage]) -> Counter[str]:
        spent: Counter[str] = Counter()
        for key, alias, used in usage:
            spent[key] += cost_usd(self._prices, alias, used)
        return spent

    def spent_today(self) -> dict[str, float]:
        """O custo do dia (UTC) em USD por chave, só do que já foi gasto."""
        return dict(self._spent(self.usage_today()))

    def _pending(self, session: Session) -> Counter[str]:
        """Os runs que ainda vão gastar, por chave. Run de agente pendente fora de workflow
        conta um; o de gabarito, um por caso aceito da suite; pai de workflow pendente conta um
        por passo, menos os passos que já terminaram (o gasto deles já está em `llm_usage`)."""
        alone = session.execute(
            select(RunRow.agent_id, func.count())
            .where(
                RunRow.status.in_(PENDING),
                RunRow.parent_run_id.is_(None),
                RunRow.agent_id.is_not(None),
                RunRow.kind != "suite_eval",
            )
            .group_by(RunRow.agent_id)
        )
        pending: Counter[str] = Counter({agent_id: total for agent_id, total in alone})
        suites = session.execute(
            select(RunRow.agent_id, RunRow.suite_id).where(
                RunRow.status.in_(PENDING), RunRow.kind == "suite_eval"
            )
        )
        for agent_id, suite_id in suites:
            pending[agent_id] += self._cases(suite_id)
        parents = dict(
            session.execute(
                select(RunRow.id, RunRow.workflow_id).where(
                    RunRow.status.in_(PENDING), RunRow.kind == "workflow"
                )
            ).all()
        )
        for workflow_id in parents.values():
            pending.update(self._steps(workflow_id))
        if parents:
            done = session.execute(
                select(RunRow.agent_id).where(
                    RunRow.parent_run_id.in_(parents), RunRow.status.in_(FINAL)
                )
            )
            pending.subtract(agent_id for (agent_id,) in done)
        return pending

    # -- entrada -----------------------------------------------------------

    def _lock(self, session: Session, keys: list[str]) -> None:
        for key in sorted(keys):
            session.execute(select(func.pg_advisory_xact_lock(LOCK_SPACE, func.hashtext(key))))

    def _refuse_over(self, session: Session, keys: list[str], extra: Counter[str]) -> None:
        usage, reserved = self._today(session)
        spent = self._spent(usage)
        pending = self._pending(session)
        for key in sorted(keys):
            held = reserved[key] + self._reserve.get(key, 0.0) * (pending[key] + extra[key])
            if spent[key] >= self.limits[key] or spent[key] + held > self.limits[key]:
                raise BudgetExceededError(
                    key, spent[key], held, self.limits[key], self._config.provisional
                )

    def admit(self, session: Session, job: JobInput) -> None:
        """Na transação que acabou de pôr o run na fila: trava as chaves que ele gasta e recusa
        (BudgetExceededError, que desfaz a transação) se o gasto do dia, mais a reserva dos
        runs pendentes, já contando este, passa do teto de alguma delas."""
        keys = [key for key in self.demand(job) if key in self.limits]
        if keys:
            self._lock(session, keys)
            self._refuse_over(session, keys, Counter())

    def check_room(self, budget_key: str, model_alias: str, spent: Usage | None) -> None:
        """No meio de um run que gasta em partes (o gabarito, caso a caso): BudgetExceededError
        se o gasto do dia da chave, mais o que o run já gastou e ainda não gravou, chegou ao
        teto. Chave sem teto não para."""
        if budget_key not in self.limits:
            return
        used = cost_usd(self._prices, model_alias, spent) if spent is not None else 0.0
        today = self.spent_today().get(budget_key, 0.0) + used
        if today >= self.limits[budget_key]:
            raise BudgetExceededError(
                budget_key, today, 0.0, self.limits[budget_key], self._config.provisional
            )

    @contextmanager
    def spending(
        self, budget_key: str, builder_request_id: UUID
    ) -> Iterator[Callable[[str | None, Usage | None], None]]:
        at = self._clock()
        with Session(self._engine) as session, session.begin():
            if budget_key in self.limits:
                self._lock(session, [budget_key])
                self._refuse_over(session, [budget_key], Counter({budget_key: 1}))
            row = usage_row(
                budget_key,
                None,
                Usage(input_tokens=0, output_tokens=0),
                at,
                builder_request_id=builder_request_id,
            )
            row.reserved_usd = self._reserve.get(budget_key, 0.0)
            session.add(row)
            session.flush()
            row_id = row.id
        spent: dict[str, Any] = {}
        with medir(None) as medidor:
            try:
                yield lambda alias, usage: spent.update(model_alias=alias, usage=usage)
            finally:
                spent = spent or medidor.gasto()
                usage = spent.get("usage") or Usage(input_tokens=0, output_tokens=0)
                with Session(self._engine) as session, session.begin():
                    session.execute(
                        update(LlmUsageRow)
                        .where(LlmUsageRow.id == row_id)
                        .values(
                            model_alias=spent.get("model_alias") or "",
                            input_tokens=usage.input_tokens,
                            output_tokens=usage.output_tokens,
                            cost_usd=usage.cost_usd,
                            reserved_usd=0.0,
                        )
                    )
