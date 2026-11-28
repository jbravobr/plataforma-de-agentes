"""retenção, auditoria e custo: finding_audit, proposal_audit, retention_sweeps, llm_usage e
payload_purged_at

As tabelas de auditoria não têm chave estrangeira: valem por mais tempo que o payload dos
runs e não dependem do que a retenção apaga antes. `retention_sweeps` tem uma linha por dia
(UTC), o que limita a varredura a uma por dia entre todos os workers. `payload_purged_at`, em
`runs` e `proposals`, diz quando a retenção apagou o conteúdo. `llm_usage` guarda os tokens
de cada gasto com o modelo, por chave de orçamento, para o teto diário e o /metrics.

Revision ID: 0012
Revises: 0011w3
Create Date: 2026-11-27 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011w3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURGED = ("runs", "proposals")
"""As tabelas cujo conteúdo a retenção apaga, deixando o registro e a data em que apagou."""


def upgrade() -> None:
    op.create_table(
        "finding_audit",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.String(length=100), nullable=False),
        sa.Column("issue_key", sa.String(length=50), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("mandate_id", sa.String(length=50), nullable=False),
        sa.Column("mandate_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=50), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("model_alias", sa.String(length=100), nullable=False),
        sa.Column("prompt_version", sa.String(length=50), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_finding_audit_run_id"), "finding_audit", ["run_id"])
    op.create_index(op.f("ix_finding_audit_created_at"), "finding_audit", ["created_at"])
    op.create_table(
        "proposal_audit",
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("issue_key", sa.String(length=50), nullable=False),
        sa.Column("field_id", sa.String(length=100), nullable=True),
        sa.Column("artifact_id", sa.String(length=200), nullable=True),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=True),
        sa.Column("base_version", sa.Integer(), nullable=True),
        sa.Column("page_url", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("proposal_id"),
    )
    op.create_index(op.f("ix_proposal_audit_created_at"), "proposal_audit", ["created_at"])
    op.create_table(
        "retention_sweeps",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("ran_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("day"),
    )
    op.create_table(
        "llm_usage",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("budget_key", sa.String(length=100), nullable=False),
        sa.Column("model_alias", sa.String(length=100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("reserved_usd", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("builder_request_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_llm_usage_budget_key_created_at", "llm_usage", ["budget_key", "created_at"]
    )
    for table in PURGED:
        with op.batch_alter_table(table) as batch:
            batch.add_column(
                sa.Column("payload_purged_at", sa.DateTime(timezone=True), nullable=True)
            )


def downgrade() -> None:
    for table in PURGED:
        with op.batch_alter_table(table) as batch:
            batch.drop_column("payload_purged_at")
    op.drop_index("ix_llm_usage_budget_key_created_at", table_name="llm_usage")
    op.drop_table("llm_usage")
    op.drop_table("retention_sweeps")
    op.drop_index(op.f("ix_proposal_audit_created_at"), table_name="proposal_audit")
    op.drop_table("proposal_audit")
    op.drop_index(op.f("ix_finding_audit_created_at"), table_name="finding_audit")
    op.drop_index(op.f("ix_finding_audit_run_id"), table_name="finding_audit")
    op.drop_table("finding_audit")
