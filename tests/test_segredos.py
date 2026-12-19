"""Os segredos das configurações no banco: o token da ponte, a chave do gateway e o API token da
Atlassian ficam cifrados com a chave da pasta de dados (ou a de PLATAFORMA_CHAVE), os bancos
antigos migram sozinhos e um pacote exportado nunca leva segredo.

O modelo de ameaça: a cifra protege o arquivo do banco que sai do volume sem a chave; quem lê o
volume inteiro lê a chave também."""

import base64
import json
import logging
import os
import shutil
import sqlite3
import traceback

import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from plataforma import banco
from plataforma.__main__ import main
from plataforma.app import criar_app
from plataforma.banco import ARQUIVO, ARQUIVO_DA_CHAVE, VARIAVEL_DA_CHAVE, ChaveInvalida

LOCAL = "http://127.0.0.1"
SITE = "https://acme.atlassian.net"
MAPA = {"rapido": "claude-haiku", "padrao": "claude-sonnet", "forte": "claude-opus"}
TOKEN_DA_PONTE = "token-da-ponte-que-nao-pode-vazar"
CHAVE_DO_GATEWAY = "sk-chave-do-gateway-que-nao-pode-vazar"
TOKEN_ATLASSIAN = "token-atlassian-que-nao-pode-vazar"
SEGREDOS = (TOKEN_DA_PONTE, CHAVE_DO_GATEWAY, TOKEN_ATLASSIAN)
HEADLESS = {"modo": "headless", "url_da_ponte": "http://192.168.80.1:8765", "token": TOKEN_DA_PONTE}
GATEWAY = {
    "modo": "gateway",
    "url": "https://litellm.acme.com",
    "chave": CHAVE_DO_GATEWAY,
    "formato": "anthropic",
    "modelos": MAPA,
}
CONTA = {"site": SITE, "email": "ana@acme.com", "token": TOKEN_ATLASSIAN}


@pytest.fixture(autouse=True)
def sem_chave_no_ambiente(monkeypatch):
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)


def decifrar(chave, cifrado):
    """O segredo aberto com o AES-256-GCM da biblioteca, sem o código da plataforma: o nonce de
    12 bytes vem antes do texto cifrado."""
    bruta = base64.urlsafe_b64decode(chave)
    bruto = base64.urlsafe_b64decode(cifrado)
    assert len(bruta) == 32
    return AESGCM(bruta).decrypt(bruto[:12], bruto[12:], None).decode()


def cliente(dados, atlassian=None):
    endereco = (lambda site: atlassian.url) if atlassian else (lambda site: site)
    return TestClient(criar_app(dados, None, endereco), base_url=LOCAL)


def configurar(api, modelo=HEADLESS):
    assert api.put("/api/configuracoes/modelo", json=modelo).status_code == 200
    assert api.put("/api/configuracoes/atlassian", json=CONTA).status_code == 200


def guardadas(dados):
    with sqlite3.connect(dados / ARQUIVO) as conexao:
        linhas = conexao.execute("select nome, dados from configuracoes").fetchall()
    return {nome: json.loads(texto) for nome, texto in linhas}


def em_claro(dados, textos=SEGREDOS):
    """Os textos que aparecem em algum arquivo da pasta de dados, fora a chave: o banco e, quando
    existem, o diário, o -wal e o -shm. Sem VACUUM antes, que esconderia o que sobrou nas
    páginas livres."""
    arquivos = [a for a in dados.iterdir() if a.name != ARQUIVO_DA_CHAVE]
    return {s for s in textos for a in arquivos if s.encode() in a.read_bytes()}


# O arquivo do banco não mostra o segredo


@pytest.mark.parametrize(("modelo", "campo"), [(HEADLESS, "token"), (GATEWAY, "chave")])
def test_the_database_file_has_no_secret_in_clear(tmp_path, modelo, campo):
    dados = tmp_path / "dados"
    with cliente(dados) as api:
        configurar(api, modelo)
        visto = api.get("/api/configuracoes/modelo").json()

    linhas = guardadas(dados)
    assert set(linhas["modelo"][campo]) == {"cifrado"}
    assert set(linhas["atlassian"]["token"]) == {"cifrado"}
    assert em_claro(dados) == set()
    assert visto.get("token_guardado", visto.get("chave_guardada")) is True


def test_the_platform_still_uses_the_secret_in_clear(tmp_path, atlassian):
    atlassian.conta()
    dados = tmp_path / "dados"
    with cliente(dados, atlassian) as api:
        configurar(api)
        sem_token = {"site": SITE, "email": "ana@acme.com", "token": None}
        resultado = api.post("/api/configuracoes/atlassian/teste", json=sem_token).json()

    assert resultado["ok"] is True
    assert {p["usuario"] for p in atlassian.pedidos} == {f"ana@acme.com:{TOKEN_ATLASSIAN}"}


def test_a_database_copied_without_the_key_does_not_open_the_secrets(tmp_path, caplog):
    origem, copia, com_a_chave = (tmp_path / n for n in ("origem", "copia", "com-a-chave"))
    with cliente(origem) as api:
        configurar(api)
    for destino in (copia, com_a_chave):
        destino.mkdir()
        shutil.copy(origem / ARQUIVO, destino / ARQUIVO)
    shutil.copy(origem / ARQUIVO_DA_CHAVE, com_a_chave / ARQUIVO_DA_CHAVE)

    with caplog.at_level(logging.DEBUG), cliente(copia) as api:
        sem_a_chave = (
            api.get("/api/configuracoes/modelo"),
            api.get("/api/configuracoes/atlassian"),
        )
    with cliente(com_a_chave) as api:
        lido = api.get("/api/configuracoes/atlassian").json()

    assert [r.status_code for r in sem_a_chave] == [200, 200]
    assert [r.json() for r in sem_a_chave] == [None, None]
    assert "não abre com a chave desta instalação" in caplog.text
    assert not any(s in caplog.text for s in SEGREDOS)
    assert lido == {"site": SITE, "email": "ana@acme.com", "token_guardado": True}


def test_a_secret_in_clear_in_a_migrated_database_counts_as_not_configured(tmp_path, caplog):
    dados = tmp_path / "dados"
    banco.gravar(banco.abrir(dados), "atlassian", CONTA)

    with caplog.at_level(logging.DEBUG), cliente(dados) as api:
        lido = api.get("/api/configuracoes/atlassian")

    assert lido.status_code == 200 and lido.json() is None
    assert "A configuração atlassian guarda um segredo que não abre" in caplog.text
    assert TOKEN_ATLASSIAN not in caplog.text


def test_changing_a_secret_through_the_platform_leaves_nothing_of_the_old_one(tmp_path):
    """O cifrado antigo que sobra numa página livre abriria com a chave, se ela vazar depois."""
    dados = tmp_path / "dados"
    novo = {**HEADLESS, "token": "outro-token-da-ponte-bem-mais-comprido-que-o-primeiro"}

    with cliente(dados) as api:
        configurar(api)
        antigo = guardadas(dados)["modelo"]["token"]["cifrado"]
        assert api.put("/api/configuracoes/modelo", json=novo).status_code == 200

    assert em_claro(dados, (TOKEN_DA_PONTE, antigo, novo["token"])) == set()


# Onde a chave fica


def test_the_key_file_is_created_once_in_the_data_folder(tmp_path):
    dados = tmp_path / "dados"

    with cliente(dados) as api:
        configurar(api)
    primeira = (dados / ARQUIVO_DA_CHAVE).read_bytes()
    with cliente(dados) as api:
        lido = api.get("/api/configuracoes/modelo").json()

    cifrado = guardadas(dados)["modelo"]["token"]["cifrado"]
    assert decifrar(primeira, cifrado) == TOKEN_DA_PONTE
    assert (dados / ARQUIVO_DA_CHAVE).read_bytes() == primeira
    assert sorted(a.name for a in dados.iterdir()) == [ARQUIVO_DA_CHAVE, ARQUIVO]
    assert lido["token_guardado"] is True


def test_two_first_starts_with_the_same_pid_read_the_same_key(tmp_path, monkeypatch):
    """Dois contêineres no mesmo volume podem subir com o mesmo PID. A segunda subida roda
    inteira enquanto a primeira está prestes a dar o nome final à chave."""
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)
    dados = tmp_path / "dados"
    dados.mkdir()
    link = os.link
    segunda = []

    def a_outra_sobe_antes(origem, destino):
        monkeypatch.setattr(os, "link", link)
        segunda.append(banco.cofre(dados))
        link(origem, destino)

    monkeypatch.setattr(os, "link", a_outra_sobe_antes)
    primeira = banco.cofre(dados)

    assert primeira.decifrar(segunda[0].cifrar("x")) == "x"
    assert sorted(a.name for a in dados.iterdir()) == [ARQUIVO_DA_CHAVE]


def test_the_key_reaches_the_disk_before_it_gets_its_name(tmp_path, monkeypatch):
    """Sem o fsync antes do link, uma queda pode deixar a chave com o nome final e vazia."""
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)
    dados = tmp_path / "dados"
    dados.mkdir()
    fsync, link = os.fsync, os.link
    ordem = []

    def gravar(descritor):
        ordem.append(("fsync", os.fstat(descritor).st_size))
        fsync(descritor)

    def nomear(origem, destino):
        ordem.append(("link", None))
        link(origem, destino)

    monkeypatch.setattr(os, "fsync", gravar)
    monkeypatch.setattr(os, "link", nomear)
    banco.cofre(dados)

    assert ordem[:2] == [("fsync", len(banco.nova_chave())), ("link", None)]


def test_a_failed_key_write_leaves_no_temporary(tmp_path, monkeypatch):
    """Um disco que falha na gravação da chave não deixa um temporário novo a cada subida."""
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)
    dados = tmp_path / "dados"
    dados.mkdir()

    def disco_falha(descritor):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fsync", disco_falha)
    with pytest.raises(OSError):
        banco.cofre(dados)

    assert list(dados.iterdir()) == []


def test_a_failed_fdopen_closes_the_descriptor_and_leaves_no_temporary(tmp_path, monkeypatch):
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)
    dados = tmp_path / "dados"
    dados.mkdir()
    abertos = []

    def sem_memoria(descritor, *_, **__):
        abertos.append(descritor)
        raise OSError(12, "Cannot allocate memory")

    monkeypatch.setattr(os, "fdopen", sem_memoria)
    with pytest.raises(OSError) as erro:
        banco.cofre(dados)

    assert erro.value.errno == 12
    assert list(dados.iterdir()) == []
    with pytest.raises(OSError):
        os.fstat(abertos[0])


def test_a_failed_fdopen_that_owns_the_descriptor_keeps_the_original_error(tmp_path, monkeypatch):
    monkeypatch.delenv(VARIAVEL_DA_CHAVE, raising=False)
    dados = tmp_path / "dados"
    dados.mkdir()

    def sem_memoria(descritor, *_, closefd=True):
        if closefd:
            os.close(descritor)
        raise MemoryError

    monkeypatch.setattr(os, "fdopen", sem_memoria)
    with pytest.raises(MemoryError):
        banco.cofre(dados)

    assert list(dados.iterdir()) == []


def test_each_secret_gets_its_own_nonce(tmp_path):
    dados = tmp_path / "dados"

    with cliente(dados) as api:
        configurar(api)
        primeiro = guardadas(dados)["modelo"]["token"]["cifrado"]
        configurar(api)
    segundo = guardadas(dados)["modelo"]["token"]["cifrado"]

    assert primeiro != segundo
    chave = (dados / ARQUIVO_DA_CHAVE).read_bytes()
    assert decifrar(chave, primeiro) == decifrar(chave, segundo) == TOKEN_DA_PONTE


@pytest.mark.skipif(os.name != "posix", reason="a permissão de arquivo só vale no POSIX")
def test_only_the_owner_reads_the_key_file(tmp_path):
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / ARQUIVO_DA_CHAVE).write_bytes(banco.nova_chave())
    (dados / ARQUIVO_DA_CHAVE).chmod(0o644)

    nova = tmp_path / "nova"
    nova.mkdir()

    banco.cofre(dados)
    banco.cofre(nova)

    assert (dados / ARQUIVO_DA_CHAVE).stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "nova" / ARQUIVO_DA_CHAVE).stat().st_mode & 0o777 == 0o600


def test_the_key_in_the_environment_wins_and_no_key_file_is_written(tmp_path, monkeypatch):
    chave = banco.nova_chave()
    monkeypatch.setenv(VARIAVEL_DA_CHAVE, chave.decode())
    dados = tmp_path / "dados"

    with cliente(dados) as api:
        configurar(api)

    assert not (dados / ARQUIVO_DA_CHAVE).exists()
    cifrado = guardadas(dados)["modelo"]["token"]["cifrado"]
    assert decifrar(chave, cifrado) == TOKEN_DA_PONTE


def test_an_empty_key_variable_counts_as_absent(tmp_path, monkeypatch):
    """O compose repassa PLATAFORMA_CHAVE vazia quando o host não a define."""
    monkeypatch.setenv(VARIAVEL_DA_CHAVE, "")
    dados = tmp_path / "dados"

    with cliente(dados) as api:
        configurar(api)

    cifrado = guardadas(dados)["modelo"]["token"]["cifrado"]
    assert decifrar((dados / ARQUIVO_DA_CHAVE).read_bytes(), cifrado) == TOKEN_DA_PONTE


INVALIDAS = ["chave-ruim", "x" * 44, base64.urlsafe_b64encode(b"k" * 16).decode(), ""]


@pytest.mark.parametrize("valor", INVALIDAS[:3])
def test_an_invalid_key_in_the_environment_stops_the_start_without_showing_it(
    tmp_path, monkeypatch, capsys, valor
):
    monkeypatch.setenv(VARIAVEL_DA_CHAVE, valor)
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>")

    with pytest.raises(SystemExit) as saida:
        main(["--dados", str(tmp_path / "dados"), "--web", str(web)])

    erro = capsys.readouterr().err
    assert saida.value.code == 2
    assert erro.startswith(f"plataforma: A variável {VARIAVEL_DA_CHAVE} não tem uma chave válida")
    assert valor not in erro


@pytest.mark.parametrize("valor", INVALIDAS[1:])
def test_an_invalid_key_file_stops_the_start_without_showing_it(tmp_path, valor):
    """Uma chave nova no lugar da estragada deixaria os segredos para sempre ilegíveis sem que
    ninguém soubesse por quê: a subida para e diz qual arquivo conferir."""
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / ARQUIVO_DA_CHAVE).write_text(valor)

    with pytest.raises(ChaveInvalida) as erro:
        criar_app(dados, None)

    assert str(erro.value).startswith(f"O arquivo {ARQUIVO_DA_CHAVE} da pasta de dados não tem")
    assert not valor or valor not in str(erro.value)
    assert (dados / ARQUIVO_DA_CHAVE).read_text() == valor


# A migração dos bancos que já existem


def banco_da_u6(dados, linhas, diario="delete"):
    """Um banco na versão 0006, de antes da cifra, com os segredos em claro. `diario` é o
    journal_mode, que fica gravado no arquivo."""
    dados.mkdir(parents=True)
    url = f"sqlite:///{(dados / ARQUIVO).as_posix()}"
    config = Config()
    config.set_main_option("script_location", "plataforma:migracoes")
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "0006")
    with sqlite3.connect(dados / ARQUIVO) as conexao:
        conexao.execute(f"pragma journal_mode={diario}")
        for nome, conteudo in linhas.items():
            conexao.execute(
                "insert into configuracoes (nome, dados, atualizado_em) values (?, ?, ?)",
                (nome, json.dumps(conteudo), "2026-12-16 10:00:00"),
            )
    return config


@pytest.mark.parametrize("diario", ["delete", "wal"])
@pytest.mark.parametrize(("modelo", "campo"), [(HEADLESS, "token"), (GATEWAY, "chave")])
def test_an_old_database_migrates_its_secrets_on_its_own(tmp_path, caplog, modelo, campo, diario):
    """O texto claro não sobra em nenhum arquivo do banco: nem no .sqlite, nem no -wal e no
    -shm, quando o banco usa WAL."""
    dados = tmp_path / "dados"
    banco_da_u6(dados, {"modelo": modelo, "atlassian": CONTA}, diario)
    assert em_claro(dados) == {modelo[campo], TOKEN_ATLASSIAN}
    with sqlite3.connect(dados / ARQUIVO) as conexao:
        (versao,) = conexao.execute("select version_num from alembic_version").fetchone()
    assert versao == "0006"

    with caplog.at_level(logging.DEBUG), cliente(dados) as api:
        visto = api.get("/api/configuracoes/modelo").json()
        conta = api.get("/api/configuracoes/atlassian").json()

    linhas = guardadas(dados)
    assert set(linhas["modelo"][campo]) == {"cifrado"}
    assert set(linhas["atlassian"]["token"]) == {"cifrado"}
    assert em_claro(dados) == set()
    assert visto.get("token_guardado", visto.get("chave_guardada")) is True
    assert conta["token_guardado"] is True
    assert not any(s in caplog.text for s in SEGREDOS)


def test_a_crash_before_the_vacuum_still_leaves_no_secret_in_clear(tmp_path, monkeypatch):
    dados = tmp_path / "dados"
    banco_da_u6(dados, {"modelo": HEADLESS, "atlassian": CONTA})
    executar = Connection.exec_driver_sql

    def cair_no_vacuum(self, sql, *args, **kwargs):
        if sql == "VACUUM":
            raise RuntimeError("a plataforma caiu antes do VACUUM")
        return executar(self, sql, *args, **kwargs)

    monkeypatch.setattr(Connection, "exec_driver_sql", cair_no_vacuum)
    with pytest.raises(RuntimeError):
        banco.abrir(dados)

    assert set(guardadas(dados)["atlassian"]["token"]) == {"cifrado"}
    assert em_claro(dados) == set()


def test_a_failed_migration_back_does_not_show_the_secret(tmp_path):
    dados = tmp_path / "dados"
    config = banco_da_u6(dados, {"modelo": HEADLESS, "atlassian": CONTA})
    banco.abrir(dados)
    config.attributes["cofre"] = lambda: banco.cofre(dados)
    with sqlite3.connect(dados / ARQUIVO) as conexao:
        conexao.execute(
            "create trigger trava before update on configuracoes "
            "begin select raise(abort, 'atualização travada'); end"
        )

    with pytest.raises(DBAPIError) as erro:
        command.downgrade(config, "0006")

    textos = (str(erro.value), repr(erro.value), "".join(traceback.format_exception(erro.value)))
    assert "atualização travada" in textos[0]
    assert not any(s in texto for s in SEGREDOS for texto in textos)


def test_the_migration_back_to_the_u6_opens_the_secrets_again(tmp_path):
    dados = tmp_path / "dados"
    config = banco_da_u6(dados, {"modelo": HEADLESS, "atlassian": CONTA})
    banco.abrir(dados)
    config.attributes["cofre"] = lambda: banco.cofre(dados)

    command.downgrade(config, "0006")

    assert guardadas(dados) == {"modelo": HEADLESS, "atlassian": CONTA}


# O pacote exportado


def test_an_exported_package_never_carries_a_secret(tmp_path):
    from apoio_conversa import agente, criar

    dados = tmp_path / "dados"
    with cliente(dados) as api:
        configurar(api)
        numero = criar(api, "agentes", agente(jira=True))
        skill = criar(
            api,
            "skills",
            {"nome": "ADR", "descricao": "Escreve ADR.", "instrucoes": "Use o modelo."},
        )
        fase = {
            "nome": "C",
            "agente": numero,
            "instrucao": "Cure.",
            "artefatos": [],
            "portao": None,
        }
        workflow = criar(api, "workflows", {"nome": "W", "descricao": "D", "fases": [fase]})
        busca = {"agentes": [numero], "skills": [skill], "workflows": [workflow]}
        pacote = api.get("/api/pacotes/exportacao", params=busca)

    cifrados = [
        v["cifrado"]
        for linha in guardadas(dados).values()
        for v in linha.values()
        if isinstance(v, dict) and "cifrado" in v
    ]
    assert pacote.status_code == 200
    assert len(cifrados) == 2
    assert not any(s in pacote.text for s in (*SEGREDOS, *cifrados, "cifrado"))
