"""Artefatos entregues pelos agentes e as versões deles, presos a uma origem (conversa ou
execução), com o PNG do diagrama que o navegador gera.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artefatos",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("origem_tipo", sa.String(20), nullable=False),
        sa.Column("origem_id", sa.Integer, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_artefatos_origem", "artefatos", ["origem_tipo", "origem_id"])
    op.create_table(
        "versoes_de_artefatos",
        sa.Column("artefato", sa.Integer, primary_key=True),
        sa.Column("versao", sa.Integer, primary_key=True),
        sa.Column("em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("nota", sa.String(500), nullable=False),
        sa.Column("autor", sa.JSON, nullable=False),
        sa.Column("conteudo", sa.JSON, nullable=False),
        sa.Column("png", sa.LargeBinary),
        sa.Column("png_de", sa.String(64)),
        sa.ForeignKeyConstraint(["artefato"], ["artefatos.id"], name="fk_versoes_artefato"),
    )


def downgrade() -> None:
    op.drop_table("versoes_de_artefatos")
    op.drop_index("ix_artefatos_origem", "artefatos")
    op.drop_table("artefatos")
