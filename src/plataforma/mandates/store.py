from datetime import datetime

from sqlalchemy import JSON, ForeignKeyConstraint, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from plataforma.db import Base, UtcDateTime

OPEN_WHERE = text("status IN ('draft', 'review')")
APPROVED_WHERE = text("status = 'approved'")


class MandateRow(Base):
    """Uma versão de um Mandate. O banco garante no máximo uma versão aberta (rascunho ou
    revisão) e uma aprovada por id."""

    __tablename__ = "mandates"
    __table_args__ = (
        Index(
            "ux_mandates_open",
            "id",
            unique=True,
            postgresql_where=OPEN_WHERE,
            sqlite_where=OPEN_WHERE,
        ),
        Index(
            "ux_mandates_approved",
            "id",
            unique=True,
            postgresql_where=APPROVED_WHERE,
            sqlite_where=APPROVED_WHERE,
        ),
    )
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    status: Mapped[str] = mapped_column(String(20))
    body: Mapped[dict] = mapped_column(JSON)
    owners: Mapped[list] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(255))
    edited_by: Mapped[str] = mapped_column(String(255))
    approved_by: Mapped[str | None] = mapped_column(String(255))
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    superseded_by: Mapped[int | None] = mapped_column(Integer)
    review_note: Mapped[str | None] = mapped_column(Text)
    provenance: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime())


class MandateEventRow(Base):
    __tablename__ = "mandate_events"
    __table_args__ = (
        ForeignKeyConstraint(["mandate_id", "version"], ["mandates.id", "mandates.version"]),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mandate_id: Mapped[str] = mapped_column(String(50), index=True)
    version: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(UtcDateTime())
    kind: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
