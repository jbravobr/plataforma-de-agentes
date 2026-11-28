"""comentário do link na proposta de página: proposals.comment_nonce e proposals.comment_id

A publicação grava o id do comentário que criou ou editou, e a próxima publicação do mesmo
artefato edita só esse id. O nonce entra na marca do comentário e só existe no banco até o
POST: a retomada depois de worker morto acha pela marca completa o comentário que já criou, e
quem comenta na issue não forja essa marca. Proposta antiga fica com NULL nas duas.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-28 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("proposals") as batch:
        batch.add_column(sa.Column("comment_nonce", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("comment_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("proposals") as batch:
        batch.drop_column("comment_id")
        batch.drop_column("comment_nonce")
