"""jira: nonces de state de uso único e account_id opcional

O account_id só vem de https://api.atlassian.com/me, que exige o escopo read:me. A
conexão pede só read:jira-work e offline_access, então o campo fica nulo.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-27 07:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jira_oauth_nonces",
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("nonce"),
    )
    with op.batch_alter_table("jira_connections") as batch:
        batch.alter_column("account_id", existing_type=sa.String(length=128), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("jira_connections") as batch:
        batch.alter_column("account_id", existing_type=sa.String(length=128), nullable=False)
    op.drop_table("jira_oauth_nonces")
