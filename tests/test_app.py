import os
import sqlite3

import pytest
from apoio import LOCAL
from fastapi.testclient import TestClient

from plataforma import __main__ as principal
from plataforma.app import criar_app
from plataforma.banco import ARQUIVO
from plataforma.modelo.servidor_mcp import Escuta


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
    assert {"conversas", "mensagens", "artefatos", "execucoes"} <= tabelas
    assert versao == "0005"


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


def test_the_tools_server_opens_on_the_listening_address_and_the_given_port(
    tmp_path, web, monkeypatch
):
    subidas = []
    monkeypatch.setattr(principal.uvicorn, "run", lambda app, **opcoes: subidas.append(opcoes))
    monkeypatch.setattr(principal, "criar_app", lambda *a, **k: subidas.append(k) or "app")

    principal.main(["--dados", str(tmp_path / "d"), "--web", str(web), "--host", "0.0.0.0"])
    principal.main(["--dados", str(tmp_path / "d"), "--web", str(web), "--porta-mcp", "9100"])

    assert [s["escuta_mcp"] for s in subidas[::2]] == [
        Escuta("0.0.0.0", 8766),
        Escuta("127.0.0.1", 9100),
    ]


def test_the_server_refuses_a_tools_port_out_of_range(tmp_path, web, capsys):
    with pytest.raises(SystemExit):
        principal.main(["--dados", str(tmp_path / "d"), "--web", str(web), "--porta-mcp", "0"])

    assert "a --porta-mcp precisa ser uma porta de 1 a 65535" in capsys.readouterr().err
