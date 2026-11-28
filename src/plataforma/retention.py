"""Retenção: uma varredura por dia apaga o que passou do prazo de config/platform.toml.

Sai o conteúdo, fica o registro:
- Run final, depois de `payload_days`: saem o snapshot, a avaliação, os eventos e os
  checkpoints do LangGraph do thread dele. Ficam o run, a definição fixada, os passos, as
  opções, o uso e os ids. Cada run de workflow, pai ou passo, conta o prazo do próprio fim; os
  checkpoints dos subgrafos dos passos vivem no thread do pai e saem com ele.
- Proposta final, depois de `payload_days`: saem os anexos e o texto-base (a cópia do campo ou
  da página quando a proposta abriu). Ficam o payload aprovado e os hashes.
- Linhas de auditoria e de uso de tokens, depois de `audit_days`.
- O gabarito e os pedidos ao Builder ficam fora: são curadoria e pedido de mudança de
  definição, sem texto de issue.
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy import JSON, Date, Engine, delete, func, null, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from plataforma.audit import FindingAuditRow, ProposalAuditRow
from plataforma.budget import LlmUsageRow
from plataforma.config import RetentionConfig
from plataforma.db import Base, UtcDateTime
from plataforma.domain import Frozen
from plataforma.proposals.lifecycle import FINAL as PROPOSAL_FINAL
from plataforma.proposals.store import ProposalRow
from plataforma.runs.lifecycle import FINAL
from plataforma.runs.store import RunEventRow, RunRow

SWEEP_LOCK = 0x706C_6174_7265_7465
"""Chave do pg_try_advisory_xact_lock da varredura: um worker por vez, os outros pulam."""
CHECK_EVERY = timedelta(minutes=10)
"""De quanto em quanto o worker pergunta ao banco se a varredura do dia já rodou."""
CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")
AUDITED = (FindingAuditRow, ProposalAuditRow, LlmUsageRow)
"""As tabelas que só guardam o registro e saem depois de `audit_days`, por `created_at`."""


class RetentionSweepRow(Base):
    """A varredura de um dia (UTC). A linha do dia é o que impede uma segunda varredura."""

    __tablename__ = "retention_sweeps"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    ran_at: Mapped[datetime] = mapped_column(UtcDateTime())
    report: Mapped[dict] = mapped_column(JSON)


class SweepReport(Frozen):
    """Quantos runs e propostas perderam o conteúdo e quantas linhas saíram, por tabela."""

    day: date
    purged_runs: int
    purged_proposals: int
    deleted: dict[str, int]


class Retention:
    def __init__(self, engine: Engine, config: RetentionConfig, clock: Callable[[], datetime]):
        self._engine = engine
        self._config = config
        self._clock = clock
        self._next_check: datetime | None = None

    def __call__(self) -> SweepReport | None:
        """No ciclo do worker: consulta o banco no máximo a cada CHECK_EVERY. Uma falha só volta
        a tentar na consulta seguinte, sem segurar a fila."""
        now = self._clock()
        if self._next_check is not None and now < self._next_check:
            return None
        self._next_check = now + CHECK_EVERY
        return self.sweep(now)

    def sweep(self, now: datetime) -> SweepReport | None:
        """Apaga o que venceu em `now`, numa transação só. None se outro worker está varrendo
        ou se a varredura do dia já rodou."""
        with Session(self._engine) as session, session.begin():
            if not session.scalar(select(func.pg_try_advisory_xact_lock(SWEEP_LOCK))):
                return None
            claimed = session.scalar(
                insert(RetentionSweepRow)
                .values(day=now.date(), ran_at=now, report={})
                .on_conflict_do_nothing(index_elements=["day"])
                .returning(RetentionSweepRow.day)
            )
            if claimed is None:
                return None
            payload_cutoff = now - timedelta(days=self._config.payload_days)
            audit_cutoff = now - timedelta(days=self._config.audit_days)
            report = SweepReport(
                day=claimed,
                purged_runs=self._purge_runs(session, payload_cutoff, now),
                purged_proposals=self._purge_proposals(session, payload_cutoff, now),
                deleted={
                    table.__tablename__: session.execute(
                        delete(table).where(table.created_at < audit_cutoff)
                    ).rowcount
                    for table in AUDITED
                },
            )
            session.execute(
                update(RetentionSweepRow)
                .where(RetentionSweepRow.day == claimed)
                .values(report=report.model_dump(mode="json", exclude={"day"}))
            )
            return report

    @staticmethod
    def _purge_runs(session: Session, cutoff: datetime, now: datetime) -> int:
        expired = select(RunRow.id, RunRow.thread_id).where(
            RunRow.status.in_(FINAL),
            RunRow.finished_at < cutoff,
            RunRow.payload_purged_at.is_(None),
        )
        runs = session.execute(expired.with_for_update(of=RunRow, skip_locked=True)).all()
        if not runs:
            return 0
        run_ids = [run.id for run in runs]
        threads = [str(run.thread_id) for run in runs]
        session.execute(delete(RunEventRow).where(RunEventRow.run_id.in_(run_ids)))
        for table in CHECKPOINT_TABLES:
            session.execute(
                text(f"DELETE FROM {table} WHERE thread_id = ANY(:threads)"),
                {"threads": threads},
            )
        session.execute(
            update(RunRow)
            .where(RunRow.id.in_(run_ids))
            .values(snapshot=null(), evaluation=null(), payload_purged_at=now)
        )
        return len(run_ids)

    @staticmethod
    def _purge_proposals(session: Session, cutoff: datetime, now: datetime) -> int:
        rows = session.scalars(
            select(ProposalRow)
            .where(
                ProposalRow.status.in_(PROPOSAL_FINAL),
                ProposalRow.created_at < cutoff,
                ProposalRow.payload_purged_at.is_(None),
            )
            .with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            row.attachments = None if row.attachments is None else []
            row.base_text = None
            row.payload_purged_at = now
        return len(rows)
