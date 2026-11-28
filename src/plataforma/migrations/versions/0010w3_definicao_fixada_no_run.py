"""definição fixada no run: runs.definition

O run de agente, de geração e de workflow grava, na primeira execução, a definição que roda
(o TOML do agente, ou o do workflow e os dos agentes dos passos, já validados). A retomada só
roda com a mesma definição. Os runs que já existem ficam com a coluna vazia e gravam a
definição na próxima execução.

Revision ID: 0010w3
Revises: 0009w2
Create Date: 2026-11-28 02:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010w3"
down_revision: str | None = "0009w2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("definition", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_column("definition")
