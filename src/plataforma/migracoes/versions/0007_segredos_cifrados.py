"""Os segredos das configurações passam a ficar cifrados (U7).

O token da ponte e a chave do gateway (na linha modelo) e o API token da Atlassian (na linha
atlassian) viram {"cifrado": ...}, com o cofre que a plataforma passa à migração. A volta para a
0006 os decifra. Um banco sem segredo guardado migra sem precisar da chave.

O env.py liga o secure_delete antes dos UPDATEs e, quando a ida cifrou algum texto claro, roda
VACUUM e o checkpoint do -wal depois do commit: o texto claro não sobra no arquivo.

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Callable

import sqlalchemy as sa
from alembic import context, op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

CONFIGURACOES = sa.table("configuracoes", sa.column("nome", sa.String), sa.column("dados", sa.JSON))
SEGREDOS = {"modelo": ("token", "chave"), "atlassian": ("token",)}


def _cofre():
    fazer = context.config.attributes.get("cofre")
    if fazer is None:
        raise RuntimeError("a migração dos segredos precisa da chave: suba a plataforma")
    return fazer()


def _reescrever(precisa: Callable[[object], bool], mudar: Callable[[object, object], object]):
    conexao = op.get_bind()
    linhas = conexao.execute(
        sa.select(CONFIGURACOES.c.nome, CONFIGURACOES.c.dados).where(
            CONFIGURACOES.c.nome.in_(SEGREDOS)
        )
    ).all()
    cofre = None
    for nome, dados in linhas:
        if not any(precisa(dados.get(campo)) for campo in SEGREDOS[nome]):
            continue
        cofre = cofre or _cofre()
        context.config.attributes["compactar"] = True
        novos = {
            campo: mudar(cofre, valor) if campo in SEGREDOS[nome] and precisa(valor) else valor
            for campo, valor in dados.items()
        }
        conexao.execute(
            sa.update(CONFIGURACOES).where(CONFIGURACOES.c.nome == nome).values(dados=novos)
        )


def upgrade() -> None:
    _reescrever(lambda v: isinstance(v, str), lambda cofre, v: cofre.cifrar(v).model_dump())


def downgrade() -> None:
    from plataforma.banco import SegredoCifrado

    _reescrever(
        lambda v: isinstance(v, dict),
        lambda cofre, v: cofre.decifrar(SegredoCifrado.model_validate(v)),
    )
