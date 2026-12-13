"""O banco SQLite da instalação, na pasta de dados (o volume /dados no contêiner)."""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)
from sqlalchemy.dialects.sqlite import insert

ARQUIVO = "plataforma.sqlite"

CONFIGURACOES = Table(
    "configuracoes",
    MetaData(),
    Column("nome", String(40), primary_key=True),
    Column("dados", JSON, nullable=False),
    Column("atualizado_em", DateTime(timezone=True), nullable=False),
)


def abrir(dados: Path) -> Engine:
    """Cria a pasta e o arquivo do banco, só com leitura do dono, e migra até a última versão.

    Os segredos das configurações ficam neste arquivo sem cifra: a permissão é a proteção."""
    dados.mkdir(parents=True, exist_ok=True, mode=0o700)
    caminho = dados / ARQUIVO
    caminho.touch(mode=0o600, exist_ok=True)
    os.chmod(caminho, 0o600)
    url = f"sqlite:///{caminho.as_posix()}"
    migrar(url)
    # O erro do banco não repete os parâmetros, que levam os segredos.
    return create_engine(url, hide_parameters=True)


def migrar(url: str) -> None:
    config = Config()
    config.set_main_option("script_location", "plataforma:migracoes")
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")


def ler(banco: Engine, nome: str) -> Any | None:
    with banco.connect() as conexao:
        return conexao.scalar(select(CONFIGURACOES.c.dados).where(CONFIGURACOES.c.nome == nome))


def gravar(banco: Engine, nome: str, dados: Any) -> None:
    linha = {"dados": dados, "atualizado_em": datetime.now(UTC)}
    pedido = insert(CONFIGURACOES).values(nome=nome, **linha)
    with banco.begin() as conexao:
        conexao.execute(pedido.on_conflict_do_update(index_elements=["nome"], set_=linha))
