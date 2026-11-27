"""runs.resumed_at_attempt: tentativas contadas a partir da retomada do run de proposta

O run de proposta gasta tentativas antes de esperar a decisão. Sem esta coluna, um worker
morto antes da espera deixava a escrita sem nenhuma retomada com max_attempts = 3.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-27 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(
            sa.Column(
                "resumed_at_attempt", sa.Integer(), server_default=sa.text("0"), nullable=False
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_column("resumed_at_attempt")
