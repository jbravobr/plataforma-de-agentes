"""Orçamento de custo: o uso de tokens de cada chamada ao modelo, por chave de orçamento, e o
teto diário (UTC) em USD de cada chave.

A chave é o id do agente que gastou, ou `builder` para o assistente do Builder. O uso fica no
banco (`llm_usage`), uma linha por gasto; o custo sai dos tokens × a tabela `[prices]` vigente,
na leitura. Trocar um preço provisório pelo medido na 1B recalcula o gasto do dia sem migrar
nada. Alias sem preço conta como custo zero, com aviso no log: o fake não informa uso e custa
zero por isso, não por falta de preço.
"""

import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, time
from uuid import UUID

from sqlalchemy import Engine, Index, Integer, String, Uuid, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from plataforma.config import BudgetConfig, Price
from plataforma.db import Base, UtcDateTime
from plataforma.domain import DomainError
from plataforma.evaluation.ports import Usage

logger = logging.getLogger(__name__)

TOKENS_PER_PRICE = 1_000_000
"""`[prices]` é em USD por milhão de tokens."""
BUILDER = "builder"
"""A chave de orçamento do assistente do Builder, que conversa na API, fora de qualquer run."""


class LlmUsageRow(Base):
    """Um gasto de tokens: o run que gastou (run da fila ou passo de workflow) ou o pedido ao
    Builder cuja resposta gastou. Sem chave estrangeira, como a auditoria."""

    __tablename__ = "llm_usage"
    __table_args__ = (Index("ix_llm_usage_budget_key_created_at", "budget_key", "created_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    budget_key: Mapped[str] = mapped_column(String(100))
    model_alias: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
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
    spent = Usage(
        input_tokens=max(after.input_tokens - base.input_tokens, 0),
        output_tokens=max(after.output_tokens - base.output_tokens, 0),
    )
    return spent if spent.input_tokens or spent.output_tokens else None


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
        run_id=run_id,
        builder_request_id=builder_request_id,
        created_at=at,
    )


def cost_usd(prices: Mapping[str, Price], model_alias: str, usage: Usage) -> float:
    price = prices.get(model_alias)
    if price is None:
        if usage.input_tokens or usage.output_tokens:
            logger.warning("alias sem preço em [prices]; custo zero", extra={"model": model_alias})
        return 0.0
    return (
        usage.input_tokens * price.input + usage.output_tokens * price.output
    ) / TOKENS_PER_PRICE


class BudgetExceededError(DomainError):
    def __init__(self, budget_key: str, spent: float, limit: float, provisional: bool):
        note = " (valores provisórios)" if provisional else ""
        super().__init__(
            f"o orçamento diário de {budget_key} acabou: US$ {spent:.4f} gastos hoje (UTC) de "
            f"um limite de US$ {limit:.4f}{note}"
        )
        self.budget_key = budget_key
        self.spent = spent
        self.limit = limit


def day_start(now: datetime) -> datetime:
    return datetime.combine(now.astimezone(UTC).date(), time(), UTC)


class Budget:
    """O gasto do dia por chave e a recusa do pedido que passaria do teto. Um pedido com o
    gasto do dia já no teto é recusado; o run que já está na fila não é cancelado."""

    def __init__(
        self,
        engine: Engine,
        config: BudgetConfig,
        prices: Mapping[str, Price],
        clock: Callable[[], datetime],
    ):
        self._engine = engine
        self._config = config
        self._prices = prices
        self._clock = clock

    @property
    def provisional(self) -> bool:
        return self._config.provisional

    @property
    def limits(self) -> Mapping[str, float]:
        return self._config.daily_usd

    def usage_today(self) -> dict[tuple[str, str], Usage]:
        """Os tokens do dia (UTC) por (chave, alias)."""
        query = (
            select(
                LlmUsageRow.budget_key,
                LlmUsageRow.model_alias,
                func.sum(LlmUsageRow.input_tokens),
                func.sum(LlmUsageRow.output_tokens),
            )
            .where(LlmUsageRow.created_at >= day_start(self._clock()))
            .group_by(LlmUsageRow.budget_key, LlmUsageRow.model_alias)
        )
        with Session(self._engine) as session:
            return {
                (key, alias): Usage(input_tokens=spent_in, output_tokens=spent_out)
                for key, alias, spent_in, spent_out in session.execute(query)
            }

    def spent_today(self) -> dict[str, float]:
        """O custo do dia (UTC) em USD por chave."""
        spent: dict[str, float] = {}
        for (key, alias), usage in self.usage_today().items():
            spent[key] = spent.get(key, 0.0) + cost_usd(self._prices, alias, usage)
        return spent

    def record(
        self, budget_key: str, model_alias: str | None, usage: Usage, builder_request_id: UUID
    ) -> None:
        """O gasto de uma resposta do assistente do Builder, já feito: grava numa transação
        própria, antes de gravar a conversa, para contar mesmo se a gravação dela falhar."""
        at = self._clock()
        row = usage_row(budget_key, model_alias, usage, at, builder_request_id=builder_request_id)
        with Session(self._engine) as session, session.begin():
            session.add(row)

    def check(self, keys: Iterable[str]) -> None:
        """BudgetExceededError para a primeira chave cujo gasto do dia já chegou ao teto."""
        limited = sorted(key for key in set(keys) if key in self.limits)
        if not limited:
            return
        spent = self.spent_today()
        for key in limited:
            if spent.get(key, 0.0) >= self.limits[key]:
                raise BudgetExceededError(
                    key, spent.get(key, 0.0), self.limits[key], self._config.provisional
                )
