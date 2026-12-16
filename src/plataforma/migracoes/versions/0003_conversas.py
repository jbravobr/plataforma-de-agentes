"""Conversas com um agente isolado e as mensagens delas, cada uma com o JSON validado.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversas",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("agente", sa.Integer, nullable=False),
        sa.Column("versao", sa.Integer, nullable=False),
        sa.Column("nome_do_agente", sa.String(200), nullable=False),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("criada_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizada_em", sa.DateTime(timezone=True), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_table(
        "mensagens",
        sa.Column("conversa", sa.Integer, primary_key=True),
        sa.Column("ordem", sa.Integer, primary_key=True),
        sa.Column("dados", sa.JSON, nullable=False),
        sa.ForeignKeyConstraint(["conversa"], ["conversas.id"], name="fk_mensagens_conversa"),
    )


def downgrade() -> None:
    op.drop_table("mensagens")
    op.drop_table("conversas")
