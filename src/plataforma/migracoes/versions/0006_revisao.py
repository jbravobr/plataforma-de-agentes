"""Revisão e entrega (U6): toda execução gravada ganha a revisão e a entrega vazias.

A volta para a 0005 tira as duas, leva os estados da U6 para esperando_revisao e os eventos da
revisão para eventos da plataforma, para a U5 ler cada execução de novo.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

EXECUCOES = sa.table("execucoes", sa.column("id", sa.Integer), sa.column("dados", sa.JSON))
PENDENTE = {"estado": "pendente"}
VAZIAS = {
    "revisao": {"respostas": {}, "suposicoes": {}, "decisoes": {}},
    "entrega": {
        "confluence": PENDENTE,
        "jira": PENDENTE,
        "download": PENDENTE,
        "pagina": None,
        "comentario": None,
    },
}
DA_U6 = {"em_ajuste", "pronta_para_entrega", "entregando", "entregue"}


def _reescrever(mudar) -> None:
    conexao = op.get_bind()
    for id_, dados in conexao.execute(sa.select(EXECUCOES.c.id, EXECUCOES.c.dados)).all():
        novos = mudar(dict(dados))
        if novos != dados:
            conexao.execute(sa.update(EXECUCOES).where(EXECUCOES.c.id == id_).values(dados=novos))


def upgrade() -> None:
    _reescrever(lambda dados: {**VAZIAS, **dados})


def _para_a_u5(dados: dict) -> dict:
    dados.pop("revisao", None)
    dados.pop("entrega", None)
    if dados.get("estado") in DA_U6:
        dados["estado"] = "esperando_revisao"
    dados["linha_do_tempo"] = [
        {**e, "tipo": "plataforma"} if e.get("tipo") == "revisao" else e
        for e in dados.get("linha_do_tempo", [])
    ]
    return dados


def downgrade() -> None:
    _reescrever(_para_a_u5)
