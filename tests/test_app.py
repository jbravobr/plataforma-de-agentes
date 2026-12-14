import os
import sqlite3

import pytest
from apoio import LOCAL
from fastapi.testclient import TestClient

from plataforma import __main__ as principal
from plataforma.app import criar_app
from plataforma.banco import ARQUIVO


@pytest.fixture
def web(tmp_path):
    pasta = tmp_path / "web"
    pasta.mkdir()
    (pasta / "index.html").write_text("<title>Plataforma de agentes</title>", encoding="utf-8")
    return pasta


def test_the_platform_serves_the_web_at_the_root_and_the_api_under_api(tmp_path, web):
    with TestClient(criar_app(tmp_path / "dados", web), base_url=LOCAL) as cliente:
        pagina = cliente.get("/")
        saude = cliente.get("/api/saude")

    assert pagina.status_code == 200 and "Plataforma de agentes" in pagina.text
    assert saude.json() == {"ok": True}


def test_the_database_is_created_in_the_data_folder_with_the_tables(tmp_path):
    dados = tmp_path / "dados"

    criar_app(dados, None)
    criar_app(dados, None)

    with sqlite3.connect(dados / ARQUIVO) as banco:
        tabelas = {linha[0] for linha in banco.execute("select name from sqlite_master")}
        (versao,) = banco.execute("select version_num from alembic_version").fetchone()
    assert {"configuracoes", "cadastros", "versoes", "sequencias", "alembic_version"} <= tabelas
    assert versao == "0002"


@pytest.mark.skipif(os.name != "posix", reason="a permissão de arquivo só vale no POSIX")
def test_only_the_owner_reads_the_database_file(tmp_path):
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / ARQUIVO).touch(mode=0o644)

    criar_app(dados, None)

    assert (dados / ARQUIVO).stat().st_mode & 0o777 == 0o600


def test_the_server_refuses_to_start_without_the_built_web(tmp_path, capsys):
    with pytest.raises(SystemExit):
        principal.main(["--dados", str(tmp_path / "dados"), "--web", str(tmp_path / "nada")])

    assert "rode npm --prefix web run build" in capsys.readouterr().err
