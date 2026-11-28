"""pedidos ao Builder: builder_requests e runs.builder_request_id

Um pedido ao Builder guarda a conversa, o rascunho atual (a resposta do assistente, o
resultado dos checks, o diff e o payload que vai ao GitHub), a aprovação presa ao hash do
payload e o PR ou a issue aberto. O run `builder` que abre o PR ou a issue aponta para o
pedido por `builder_request_id`.

Revision ID: 0011w3
Revises: 0010w3
Create Date: 2026-11-28 03:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011w3"
down_revision: str | None = "0010w3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "builder_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("messages", sa.JSON(), nullable=False),
        sa.Column("draft", sa.JSON(), nullable=True),
        sa.Column("payload_hash", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_hash", sa.String(64), nullable=True),
        sa.Column("link", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("requested_by", "idempotency_key"),
    )
    op.create_index(
        "ix_builder_requests_requested_by_created_at",
        "builder_requests",
        ["requested_by", "created_at"],
    )
    op.create_index("ix_builder_requests_status", "builder_requests", ["status"])
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("builder_request_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_runs_builder_request_id", "builder_requests", ["builder_request_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_constraint("fk_runs_builder_request_id", type_="foreignkey")
        batch.drop_column("builder_request_id")
    op.drop_index("ix_builder_requests_status", table_name="builder_requests")
    op.drop_index("ix_builder_requests_requested_by_created_at", table_name="builder_requests")
    op.drop_table("builder_requests")
