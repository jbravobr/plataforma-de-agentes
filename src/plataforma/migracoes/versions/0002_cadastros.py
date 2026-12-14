"""Mandates, skills e agentes com o histórico de versões, num só formato para os três.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cadastros",
        sa.Column("tipo", sa.String(20), primary_key=True),
        sa.Column("numero", sa.Integer, primary_key=True),
        sa.Column("chave", sa.String(200)),
        sa.UniqueConstraint("tipo", "chave", name="uq_cadastros_nome"),
    )
    op.create_table(
        "versoes",
        sa.Column("tipo", sa.String(20), primary_key=True),
        sa.Column("numero", sa.Integer, primary_key=True),
        sa.Column("versao", sa.Integer, primary_key=True),
        sa.Column("conteudo", sa.JSON, nullable=False),
        sa.Column("nota", sa.String(200), nullable=False),
        sa.Column("criada_em", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tipo", "numero"], ["cadastros.tipo", "cadastros.numero"], name="fk_versoes_cadastro"
        ),
    )
    op.create_table(
        "sequencias",
        sa.Column("tipo", sa.String(20), primary_key=True),
        sa.Column("ultimo", sa.Integer, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("versoes")
    op.drop_table("cadastros")
    op.drop_table("sequencias")
