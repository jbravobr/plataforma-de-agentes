"""propostas de página: proposals.kind, payload de publicação e runs.options

Uma proposta passa a ser de um de dois tipos. `field_update` (todas as que já existem) usa
as colunas do campo, que deixam de ser obrigatórias no banco; `page_publish` guarda o payload
da página em `page`, o conteúdo dos anexos, os achados das regras e a URL publicada. Os runs
de geração guardam as opções pedidas em `runs.options`.

Revision ID e nome de arquivo próprios da fase 5.5 (G1): a fase 6, pausada em outra branch,
também tem uma 0007 sobre a 0006; o merge das duas precisa encadear uma depois da outra.

Revision ID: 0007g1
Revises: 0006
Create Date: 2026-11-27 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007g1"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIELD_COLUMNS = {
    "source_run_id": sa.Uuid(),
    "mandate_id": sa.String(length=50),
    "mandate_version": sa.Integer(),
    "field_id": sa.String(length=100),
    "logical_field": sa.String(length=100),
    "field_name": sa.String(length=200),
    "value": sa.Text(),
    "base_hash": sa.String(length=64),
}
PROPOSALS = sa.table("proposals", sa.column("kind", sa.String))


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("options", sa.JSON(), nullable=True))
    with op.batch_alter_table("proposals") as batch:
        batch.add_column(
            sa.Column(
                "kind",
                sa.String(length=20),
                server_default=sa.text("'field_update'"),
                nullable=False,
            )
        )
        batch.add_column(sa.Column("page", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("attachments", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("findings", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("page_url", sa.Text(), nullable=True))
        for name, type_ in FIELD_COLUMNS.items():
            batch.alter_column(name, existing_type=type_, nullable=True)


def downgrade() -> None:
    """Volta só se não houver proposta de página: as colunas do campo voltam a ser
    obrigatórias e uma página não tem como preenchê-las."""
    connection = op.get_bind()
    pages = connection.execute(
        sa.select(sa.func.count()).select_from(PROPOSALS).where(PROPOSALS.c.kind != "field_update")
    ).scalar_one()
    if pages:
        raise RuntimeError(f"{pages} proposta(s) de página impedem o downgrade de 0007g1")
    with op.batch_alter_table("proposals") as batch:
        for name, type_ in FIELD_COLUMNS.items():
            batch.alter_column(name, existing_type=type_, nullable=False)
        batch.drop_column("page_url")
        batch.drop_column("findings")
        batch.drop_column("attachments")
        batch.drop_column("page")
        batch.drop_column("kind")
    with op.batch_alter_table("runs") as batch:
        batch.drop_column("options")
