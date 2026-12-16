"""Tabela das configurações da instalação: uma linha por assunto, com o JSON validado.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "configuracoes",
        sa.Column("nome", sa.String(40), primary_key=True),
        sa.Column("dados", sa.JSON, nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("configuracoes")
