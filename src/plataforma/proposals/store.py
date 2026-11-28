from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.identity import UserRow
from plataforma.runs.store import RunRow


class ProposalRow(Base):
    """Proposta e aprovação numa linha só: o id é o approval_id do plano. O payload fica em
    colunas, e o hash é sempre recalculado delas. `kind` diz quais colunas valem:
    field_update usa as do campo (mandate_id até base_hash, e cloud_id); page_publish usa
    `page` (o payload, com o cloud_id dentro), `attachments`, `findings`, `page_url` e as do
    comentário com o link na issue, `comment_nonce` e `comment_id`. Estas duas ficam fora do
    modelo da proposta: o nonce não sai na API."""

    __tablename__ = "proposals"
    __table_args__ = (
        Index("ix_proposals_status_expires_at", "status", "expires_at"),
        Index("ix_proposals_requested_by_created_at", "requested_by", "created_at"),
        Index("ix_proposals_decided_by_created_at", "decided_by", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey(RunRow.id), unique=True)
    kind: Mapped[str] = mapped_column(String(20), server_default=text("'field_update'"))
    source_run_id: Mapped[UUID | None] = mapped_column(ForeignKey(RunRow.id))
    mandate_id: Mapped[str | None] = mapped_column(String(50))
    mandate_version: Mapped[int | None] = mapped_column(Integer)
    issue_key: Mapped[str] = mapped_column(String(50))
    field_id: Mapped[str | None] = mapped_column(String(100))
    logical_field: Mapped[str | None] = mapped_column(String(100))
    field_name: Mapped[str | None] = mapped_column(String(200))
    value: Mapped[str | None] = mapped_column(Text)
    cloud_id: Mapped[str | None] = mapped_column(String(64))
    page: Mapped[dict | None] = mapped_column(JSON)
    attachments: Mapped[list | None] = mapped_column(JSON)
    findings: Mapped[list | None] = mapped_column(JSON)
    page_url: Mapped[str | None] = mapped_column(Text)
    comment_nonce: Mapped[str | None] = mapped_column(String(32))
    comment_id: Mapped[str | None] = mapped_column(String(64))
    payload_hash: Mapped[str] = mapped_column(String(64))
    base_hash: Mapped[str | None] = mapped_column(String(64))
    base_text: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(50))
    requested_by: Mapped[UUID] = mapped_column(ForeignKey(UserRow.id))
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey(UserRow.id))
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    decision_note: Mapped[str | None] = mapped_column(Text)
    approved_payload_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    applied_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    payload_purged_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    """Quando a retenção apagou os anexos e o texto-base; o payload aprovado fica."""


class ProposalEventRow(Base):
    __tablename__ = "proposal_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[UUID] = mapped_column(ForeignKey(ProposalRow.id), index=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime())
    kind: Mapped[str] = mapped_column(String(20))
    actor: Mapped[UUID | None] = mapped_column(ForeignKey(UserRow.id))
    detail: Mapped[dict] = mapped_column(JSON)
