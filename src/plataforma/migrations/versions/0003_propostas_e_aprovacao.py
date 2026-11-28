"""propostas: proposals, proposal_events, runs de proposta e escopos da conexão Jira

O status `waiting` do run não muda o schema: `runs.status` é texto livre e a máquina de
estados vive no código. `runs.proposal_id` fica sem chave estrangeira, porque
`proposals.run_id` já aponta para o run e as duas chaves formariam um ciclo.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-27 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("source_run_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("mandate_id", sa.String(length=50), nullable=True))
        batch.add_column(sa.Column("proposal_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_runs_source_run_id", "runs", ["source_run_id"], ["id"])
    with op.batch_alter_table("jira_connections") as batch:
        batch.add_column(
            sa.Column("scopes", sa.JSON(), server_default=sa.text("'[]'"), nullable=False)
        )
    op.create_table(
        "proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("source_run_id", sa.Uuid(), nullable=False),
        sa.Column("mandate_id", sa.String(length=50), nullable=False),
        sa.Column("mandate_version", sa.Integer(), nullable=False),
        sa.Column("issue_key", sa.String(length=50), nullable=False),
        sa.Column("field_id", sa.String(length=100), nullable=False),
        sa.Column("logical_field", sa.String(length=100), nullable=False),
        sa.Column("field_name", sa.String(length=200), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("base_text", sa.Text(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("approved_payload_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.ForeignKeyConstraint(["source_run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
    )
    op.create_index("ix_proposals_decided_by_created_at", "proposals", ["decided_by", "created_at"])
    op.create_index(
        "ix_proposals_requested_by_created_at", "proposals", ["requested_by", "created_at"]
    )
    op.create_index("ix_proposals_status_expires_at", "proposals", ["status", "expires_at"])
    op.create_table(
        "proposal_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("actor", sa.Uuid(), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["actor"], ["users.id"]),
        sa.ForeignKeyConstraint(["proposal_id"], ["proposals.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_proposal_events_proposal_id"), "proposal_events", ["proposal_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_proposal_events_proposal_id"), table_name="proposal_events")
    op.drop_table("proposal_events")
    op.drop_index("ix_proposals_status_expires_at", table_name="proposals")
    op.drop_index("ix_proposals_requested_by_created_at", table_name="proposals")
    op.drop_index("ix_proposals_decided_by_created_at", table_name="proposals")
    op.drop_table("proposals")
    with op.batch_alter_table("jira_connections") as batch:
        batch.drop_column("scopes")
    with op.batch_alter_table("runs") as batch:
        batch.drop_constraint("fk_runs_source_run_id", type_="foreignkey")
        batch.drop_column("proposal_id")
        batch.drop_column("mandate_id")
        batch.drop_column("source_run_id")
