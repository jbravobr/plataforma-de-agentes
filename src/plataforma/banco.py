"""O banco SQLite da instalação, na pasta de dados (o volume /dados no contêiner).

Os segredos das configurações ficam cifrados no banco com AES-256-GCM. SegredoCifrado é o
formato deles no banco. Só Configuracoes passa do texto claro para o cifrado e de volta, e o
resto do código vê só o texto claro. A chave vem de PLATAFORMA_CHAVE, quando ela existe, ou do
arquivo chave-dos-segredos da pasta de dados, criado com 0600 na primeira subida. A cifra
protege o arquivo do banco que sai do volume sem a chave; quem lê o volume inteiro lê a chave
também."""

import base64
import binascii
import contextlib
import logging
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    MetaData,
    String,
    Table,
    create_engine,
    event,
    select,
)
from sqlalchemy.dialects.sqlite import insert

log = logging.getLogger(__name__)

ARQUIVO = "plataforma.sqlite"
ARQUIVO_DA_CHAVE = "chave-dos-segredos"
VARIAVEL_DA_CHAVE = "PLATAFORMA_CHAVE"
BYTES_DA_CHAVE = 32
BYTES_DO_NONCE = 12

CONFIGURACOES = Table(
    "configuracoes",
    MetaData(),
    Column("nome", String(40), primary_key=True),
    Column("dados", JSON, nullable=False),
    Column("atualizado_em", DateTime(timezone=True), nullable=False),
)

# Os campos de cada configuração que guardam segredo.
SEGREDOS = {"modelo": frozenset({"token", "chave"}), "atlassian": frozenset({"token"})}


class ChaveInvalida(Exception):
    """A chave dos segredos não tem 32 bytes em base64 urlsafe. A frase nunca repete o valor."""


class SegredoIlegivel(Exception):
    """O segredo guardado não abre com a chave desta instalação."""


class SegredoCifrado(BaseModel):
    """Um segredo como ele fica no banco: o nonce e o texto cifrado, em base64 urlsafe."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    cifrado: str


def _base64(texto: bytes | str) -> bytes:
    return base64.b64decode(texto, altchars=b"-_", validate=True)


def nova_chave() -> bytes:
    return base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=8 * BYTES_DA_CHAVE))


class Cofre:
    """Cifra e decifra os segredos com a chave da instalação."""

    def __init__(self, chave: bytes, origem: str):
        try:
            bruta = _base64(chave)
        except binascii.Error:
            bruta = b""
        if len(bruta) != BYTES_DA_CHAVE:
            raise ChaveInvalida(
                f"{origem} não tem uma chave válida dos segredos: são {BYTES_DA_CHAVE} bytes "
                "aleatórios em base64 urlsafe."
            )
        self._aes = AESGCM(bruta)

    def __repr__(self) -> str:
        return "Cofre()"

    def cifrar(self, texto: str) -> SegredoCifrado:
        nonce = os.urandom(BYTES_DO_NONCE)
        cifrado = nonce + self._aes.encrypt(nonce, texto.encode(), None)
        return SegredoCifrado(cifrado=base64.urlsafe_b64encode(cifrado).decode("ascii"))

    def decifrar(self, segredo: SegredoCifrado) -> str:
        try:
            bruto = _base64(segredo.cifrado)
            return self._aes.decrypt(bruto[:BYTES_DO_NONCE], bruto[BYTES_DO_NONCE:], None).decode()
        except (InvalidTag, ValueError):
            raise SegredoIlegivel("o segredo não abre com a chave desta instalação") from None


def cofre(dados: Path) -> Cofre:
    """O cofre com a chave de PLATAFORMA_CHAVE ou, sem ela, com a do arquivo da pasta de dados,
    criado na primeira vez."""
    if valor := os.environ.get(VARIAVEL_DA_CHAVE, "").strip():
        return Cofre(valor.encode(), f"A variável {VARIAVEL_DA_CHAVE}")
    caminho = dados / ARQUIVO_DA_CHAVE
    if not caminho.exists():
        _criar_a_chave(caminho)
    os.chmod(caminho, 0o600)
    return Cofre(caminho.read_bytes().strip(), f"O arquivo {ARQUIVO_DA_CHAVE} da pasta de dados")


def _criar_a_chave(caminho: Path) -> None:
    """Escreve a chave num arquivo ao lado e só então dá a ele o nome final, se ninguém criou
    antes: uma subida que cai no meio não deixa uma chave pela metade, e duas subidas juntas
    ficam com a mesma chave."""
    # O nome do temporário não sai do PID: dois contêineres no mesmo volume podem ter o mesmo.
    descritor, nome = tempfile.mkstemp(prefix=f".{caminho.name}.", dir=caminho.parent)
    temporario = Path(nome)
    try:
        try:
            with os.fdopen(descritor, "wb", closefd=False) as arquivo:
                arquivo.write(nova_chave())
                arquivo.flush()
                # Sem isto, uma queda logo depois do link deixa a chave com o nome final e vazia.
                os.fsync(descritor)
        finally:
            # Aberto, o descritor vaza, e o Windows não apaga o temporário.
            os.close(descritor)
        with contextlib.suppress(FileExistsError):
            os.link(temporario, caminho)
    finally:
        temporario.unlink(missing_ok=True)
    # O nome novo também vai ao disco. O Windows não abre uma pasta para o fsync.
    with contextlib.suppress(OSError):
        pasta = os.open(caminho.parent, os.O_RDONLY)
        try:
            os.fsync(pasta)
        finally:
            os.close(pasta)


def abrir(dados: Path) -> Engine:
    """Cria a pasta e o arquivo do banco, só com leitura do dono, e migra até a última versão. A
    migração cifra os segredos de um banco de antes da cifra."""
    dados.mkdir(parents=True, exist_ok=True, mode=0o700)
    caminho = dados / ARQUIVO
    caminho.touch(mode=0o600, exist_ok=True)
    os.chmod(caminho, 0o600)
    url = f"sqlite:///{caminho.as_posix()}"
    config = Config()
    config.set_main_option("script_location", "plataforma:migracoes")
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["cofre"] = lambda: cofre(dados)
    command.upgrade(config, "head")
    # O erro do banco não repete os parâmetros, que levam os segredos.
    banco = create_engine(url, hide_parameters=True)
    # Trocar um segredo zera o cifrado antigo, em vez de deixá-lo no espaço livre da página, onde
    # ele abriria com a chave se ela vazasse depois. O pragma vai na conexão crua, ao abrir.
    event.listen(banco, "connect", lambda crua, _: crua.execute("PRAGMA secure_delete=ON"))
    return banco


def ler(banco: Engine, nome: str) -> Any | None:
    with banco.connect() as conexao:
        return conexao.scalar(select(CONFIGURACOES.c.dados).where(CONFIGURACOES.c.nome == nome))


def gravar(banco: Engine, nome: str, dados: Any) -> None:
    linha = {"dados": dados, "atualizado_em": datetime.now(UTC)}
    pedido = insert(CONFIGURACOES).values(nome=nome, **linha)
    with banco.begin() as conexao:
        conexao.execute(pedido.on_conflict_do_update(index_elements=["nome"], set_=linha))


class Configuracoes:
    """As configurações no banco, com os campos de SEGREDOS cifrados. Quem chama vê só o texto
    claro."""

    def __init__(self, banco: Engine, o_cofre: Cofre):
        self._banco = banco
        self._cofre = o_cofre

    def ler(self, nome: str) -> dict[str, Any] | None:
        """A configuração com os segredos em claro. Um segredo que não abre com esta chave (o
        banco veio de outra instalação, sem a chave dela) deixa a configuração como não feita."""
        guardado = ler(self._banco, nome)
        if guardado is None:
            return None
        segredos = SEGREDOS.get(nome, frozenset())
        try:
            return {
                campo: self._cofre.decifrar(SegredoCifrado.model_validate(valor))
                if campo in segredos
                else valor
                for campo, valor in guardado.items()
            }
        except (SegredoIlegivel, ValidationError):
            log.warning(
                "A configuração %s guarda um segredo que não abre com a chave desta instalação; "
                "ela fica como não configurada até ser salva de novo.",
                nome,
            )
            return None

    def gravar(self, nome: str, dados: dict[str, Any]) -> None:
        segredos = SEGREDOS.get(nome, frozenset())
        cifrados = {
            campo: self._cofre.cifrar(valor).model_dump() if campo in segredos else valor
            for campo, valor in dados.items()
        }
        gravar(self._banco, nome, cifrados)
