"""mandates e mandate_events: o catálogo de Mandates passa a viver no banco, com versões

Os índices parciais garantem no máximo uma versão aberta (draft ou review) e uma aprovada
por id. Os YAML de mandates/ entram por `plataforma mandates load-yaml`, não por aqui.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-27 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN_WHERE = sa.text("status IN ('draft', 'review')")
APPROVED_WHERE = sa.text("status = 'approved'")


def upgrade() -> None:
    op.create_table(
        "mandates",
        sa.Column("id", sa.String(length=50), nullable=False),
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("owners", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=False),
        sa.Column("edited_by", sa.String(length=255), nullable=False),
        sa.Column("approved_by", sa.String(length=255), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_by", sa.Integer(), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", "version"),
    )
    op.create_index(
        "ux_mandates_open",
        "mandates",
        ["id"],
        unique=True,
        postgresql_where=OPEN_WHERE,
        sqlite_where=OPEN_WHERE,
    )
    op.create_index(
        "ux_mandates_approved",
        "mandates",
        ["id"],
        unique=True,
        postgresql_where=APPROVED_WHERE,
        sqlite_where=APPROVED_WHERE,
    )
    op.create_table(
        "mandate_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("mandate_id", sa.String(length=50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("actor", sa.String(length=255), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["mandate_id", "version"], ["mandates.id", "mandates.version"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_mandate_events_mandate_id"), "mandate_events", ["mandate_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_mandate_events_mandate_id"), table_name="mandate_events")
    op.drop_table("mandate_events")
    op.drop_index("ux_mandates_approved", table_name="mandates")
    op.drop_index("ux_mandates_open", table_name="mandates")
    op.drop_table("mandates")
