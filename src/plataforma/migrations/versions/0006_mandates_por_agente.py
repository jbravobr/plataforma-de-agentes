"""mandates.body.agents: cada regra diz a quais agentes vale

A lista fica no corpo da versão, ao lado dos outros campos que a pessoa edita e aprova. Toda
regra que já existe era do único agente até aqui, o solution_architect.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-27 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIRST_AGENT = "solution_architect"
MANDATES = sa.table(
    "mandates",
    sa.column("id", sa.String),
    sa.column("version", sa.Integer),
    sa.column("body", sa.JSON),
)


def _rewrite(change) -> None:
    connection = op.get_bind()
    rows = connection.execute(sa.select(MANDATES.c.id, MANDATES.c.version, MANDATES.c.body))
    for mandate_id, version, body in rows.all():
        connection.execute(
            MANDATES.update()
            .where(MANDATES.c.id == mandate_id, MANDATES.c.version == version)
            .values(body=change(body))
        )


def upgrade() -> None:
    _rewrite(lambda body: {"agents": [FIRST_AGENT], **body})


def downgrade() -> None:
    _rewrite(lambda body: {key: value for key, value in body.items() if key != "agents"})
