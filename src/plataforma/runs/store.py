from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.gabarito.store import CaseRow, SuiteRow
from plataforma.identity import UserRow


class RunRow(Base):
    """Uma execução e também o item da fila: o worker reivindica linhas `queued`."""

    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("requested_by", "idempotency_key"),
        UniqueConstraint("parent_run_id", "step_id", name="uq_runs_parent_run_id_step_id"),
        Index("ix_runs_status_created_at", "status", "created_at"),
        Index("ix_runs_requested_by_created_at", "requested_by", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    thread_id: Mapped[UUID] = mapped_column(Uuid, unique=True)
    agent_id: Mapped[str | None] = mapped_column(String(100))
    workflow_id: Mapped[str | None] = mapped_column(String(100))
    issue_key: Mapped[str | None] = mapped_column(String(50))
    suite_id: Mapped[str | None] = mapped_column(ForeignKey(SuiteRow.id))
    source_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("runs.id"))
    mandate_id: Mapped[str | None] = mapped_column(String(50))
    options: Mapped[dict | None] = mapped_column(JSON)
    """Run de geração: as opções que o agente aceita (ex.: os tipos de diagrama). Run de
    workflow: as opções de cada passo que o pedido troca, por id do passo."""
    parent_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("runs.id", name="fk_runs_parent_run_id")
    )
    """Passo de workflow: o run do workflow que o roda."""
    step_id: Mapped[str | None] = mapped_column(String(50))
    steps: Mapped[dict | None] = mapped_column(JSON)
    """Run de workflow: como cada passo terminou, por id do passo (StepRecord)."""
    builder_request_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("builder_requests.id", name="fk_runs_builder_request_id")
    )
    """Run do Builder: o pedido aprovado cujo PR ou issue ele abre."""
    definition: Mapped[dict | None] = mapped_column(JSON)
    """A definição que o run roda, gravada na primeira execução (PinnedDefinition)."""
    requested_by: Mapped[UUID] = mapped_column(ForeignKey(UserRow.id))
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(Integer)
    resumed_at_attempt: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    """`attempts` quando o run voltou da espera: o reaper conta as tentativas a partir dele."""
    lease_until: Mapped[datetime | None] = mapped_column(UtcDateTime())
    error_code: Mapped[str | None] = mapped_column(String(50))
    evaluation: Mapped[dict | None] = mapped_column(JSON)
    snapshot: Mapped[dict | None] = mapped_column(JSON)
    model_alias: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(50))
    usage: Mapped[dict | None] = mapped_column(JSON)
    proposal_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    payload_purged_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    """Quando a retenção apagou `snapshot` e `evaluation`; o resto do run fica."""


class RunEventRow(Base):
    __tablename__ = "run_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id"), index=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime())
    kind: Mapped[str] = mapped_column(String(20))
    node: Mapped[str | None] = mapped_column(String(50))
    detail: Mapped[dict] = mapped_column(JSON)


class FindingFeedbackRow(Base):
    __tablename__ = "finding_feedback"
    __table_args__ = (UniqueConstraint("run_id", "mandate_id", "user_id"),)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id"), index=True)
    mandate_id: Mapped[str] = mapped_column(String(50))
    user_id: Mapped[UUID] = mapped_column(ForeignKey(UserRow.id))
    agree: Mapped[bool] = mapped_column(Boolean)
    verdict: Mapped[str | None] = mapped_column(String(20))
    comment: Mapped[str] = mapped_column(Text)
    suite_id: Mapped[str | None] = mapped_column(String(100))
    case_id: Mapped[str | None] = mapped_column(ForeignKey(CaseRow.id))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
