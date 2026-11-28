"""workflows de agentes: run pai e runs filhos por passo

Um run de workflow (kind `workflow`) guarda o id do workflow em `workflow_id`, as opções por
passo em `options` e, em `steps`, como cada passo terminou. Cada passo vira um run filho com
`parent_run_id` e `step_id`, um por passo. `agent_id` fica opcional: o run pai não tem agente.

Revision ID: 0009w2
Revises: 0008g3
Create Date: 2026-11-28 00:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009w2"
down_revision: str | None = "0008g3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.alter_column("agent_id", existing_type=sa.String(100), nullable=True)
        batch.add_column(sa.Column("workflow_id", sa.String(100), nullable=True))
        batch.add_column(sa.Column("steps", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("parent_run_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("step_id", sa.String(50), nullable=True))
        batch.create_foreign_key("fk_runs_parent_run_id", "runs", ["parent_run_id"], ["id"])
        batch.create_unique_constraint(
            "uq_runs_parent_run_id_step_id", ["parent_run_id", "step_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_constraint("uq_runs_parent_run_id_step_id", type_="unique")
        batch.drop_constraint("fk_runs_parent_run_id", type_="foreignkey")
        batch.drop_column("step_id")
        batch.drop_column("parent_run_id")
        batch.drop_column("steps")
        batch.drop_column("workflow_id")
        batch.alter_column("agent_id", existing_type=sa.String(100), nullable=False)
