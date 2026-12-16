"""Execuções de workflow: uma linha por execução, com o documento inteiro dela em JSON.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "execucoes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("criada_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dados", sa.JSON, nullable=False),
        sqlite_autoincrement=True,
    )


def downgrade() -> None:
    op.drop_table("execucoes")
