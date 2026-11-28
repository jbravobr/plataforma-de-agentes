"""site do Jira na proposta de campo: proposals.cloud_id

A proposta guarda no payload aprovado o site do Jira de quem pediu, e quem está conectado a
outro site não a vê nem a decide. A de página guarda o site dentro de `page`; a de campo, que
tem o payload em colunas, ganha esta. Proposta antiga fica com NULL e o hash dela não muda.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-28 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("proposals") as batch:
        batch.add_column(sa.Column("cloud_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("proposals") as batch:
        batch.drop_column("cloud_id")
