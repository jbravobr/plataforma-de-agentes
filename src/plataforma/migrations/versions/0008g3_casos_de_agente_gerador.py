"""casos de agente gerador: cases.generation

Um caso de gabarito de agente gerador guarda, além do snapshot da issue, as páginas do
Confluence em texto e as opções do pedido (`GenerationCase`). Os casos que já existem ficam
com a coluna vazia.

Revision ID: 0008g3
Revises: 0007g1
Create Date: 2026-11-27 23:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008g3"
down_revision: str | None = "0007g1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("cases") as batch:
        batch.add_column(sa.Column("generation", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("cases") as batch:
        batch.drop_column("generation")
