"""O banco SQLite da instalação, na pasta de dados (o volume /dados no contêiner)."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine

ARQUIVO = "plataforma.sqlite"


def abrir(dados: Path) -> Engine:
    """Cria a pasta e o arquivo do banco, só com leitura do dono, e migra até a última versão.

    Os segredos das configurações ficam neste arquivo sem cifra: a permissão é a proteção."""
    dados.mkdir(parents=True, exist_ok=True, mode=0o700)
    caminho = dados / ARQUIVO
    caminho.touch(mode=0o600, exist_ok=True)
    os.chmod(caminho, 0o600)
    url = f"sqlite:///{caminho.as_posix()}"
    migrar(url)
    return create_engine(url)


def migrar(url: str) -> None:
    config = Config()
    config.set_main_option("script_location", "plataforma:migracoes")
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
