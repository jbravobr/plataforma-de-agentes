"""Retenção: uma varredura por dia apaga o que passou do prazo de config/platform.toml.

O run fica para sempre; o snapshot e a avaliação dele, os eventos e os checkpoints do LangGraph
saem depois de `payload_days`. As linhas de auditoria saem depois de `audit_days`.
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy import Date, Engine, Integer, delete, func, null, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from plataforma.audit import FindingAuditRow, ProposalAuditRow
from plataforma.config import RetentionConfig
from plataforma.db import Base, UtcDateTime
from plataforma.domain import Frozen
from plataforma.runs.lifecycle import FINAL
from plataforma.runs.store import RunEventRow, RunRow

SWEEP_LOCK = 0x706C_6174_7265_7465
"""Chave do pg_try_advisory_xact_lock da varredura: um worker por vez, os outros pulam."""
CHECK_EVERY = timedelta(minutes=10)
"""De quanto em quanto o worker pergunta ao banco se a varredura do dia já rodou."""
CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


class RetentionSweepRow(Base):
    """A varredura de um dia (UTC). A linha do dia é o que impede uma segunda varredura."""

    __tablename__ = "retention_sweeps"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    ran_at: Mapped[datetime] = mapped_column(UtcDateTime())
    purged_runs: Mapped[int] = mapped_column(Integer)
    deleted_findings: Mapped[int] = mapped_column(Integer)
    deleted_proposals: Mapped[int] = mapped_column(Integer)


class SweepReport(Frozen):
    day: date
    purged_runs: int
    deleted_findings: int
    deleted_proposals: int


class Retention:
    def __init__(
        self, engine: Engine, config: RetentionConfig, clock: Callable[[], datetime]
    ):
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
                .values(
                    day=now.date(),
                    ran_at=now,
                    purged_runs=0,
                    deleted_findings=0,
                    deleted_proposals=0,
                )
                .on_conflict_do_nothing(index_elements=["day"])
                .returning(RetentionSweepRow.day)
            )
            if claimed is None:
                return None
            report = SweepReport(
                day=claimed,
                purged_runs=self._purge_payloads(session, now),
                deleted_findings=self._expire(session, FindingAuditRow, now),
                deleted_proposals=self._expire(session, ProposalAuditRow, now),
            )
            session.execute(
                update(RetentionSweepRow)
                .where(RetentionSweepRow.day == claimed)
                .values(**report.model_dump(exclude={"day"}))
            )
            return report

    def _expire(self, session: Session, table, now: datetime) -> int:
        cutoff = now - timedelta(days=self._config.audit_days)
        return session.execute(delete(table).where(table.created_at < cutoff)).rowcount

    def _purge_payloads(self, session: Session, now: datetime) -> int:
        """Runs finais mais velhos que `payload_days`: snapshot e avaliação somem, e com eles os
        eventos e os checkpoints do thread. O run fica, marcado com `payload_purged_at`."""
        cutoff = now - timedelta(days=self._config.payload_days)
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
