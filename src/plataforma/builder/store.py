from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.identity import UserRow


class BuilderRequestRow(Base):
    """Um pedido ao Builder: a conversa, o rascunho atual e, depois da aprovação, o PR ou a
    issue. `payload_hash` é o do `draft.payload` (vazio quando o rascunho não é aprovável) e é
    sempre conferido contra o recalculado dele."""

    __tablename__ = "builder_requests"
    __table_args__ = (
        UniqueConstraint("requested_by", "idempotency_key"),
        Index("ix_builder_requests_requested_by_created_at", "requested_by", "created_at"),
        Index("ix_builder_requests_status", "status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    requested_by: Mapped[UUID] = mapped_column(ForeignKey(UserRow.id))
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))
    messages: Mapped[list] = mapped_column(JSON)
    draft: Mapped[dict | None] = mapped_column(JSON)
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey(UserRow.id))
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    approved_hash: Mapped[str | None] = mapped_column(String(64))
    link: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime())
