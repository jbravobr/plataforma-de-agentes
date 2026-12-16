"""Os três achados da revisão de segurança da U1, cada um com o teste que o prova fechado.

1. O segredo guardado só vai para o destino em que foi guardado.
2. A API só atende o próprio host e recusa escrita vinda de outra origem (DNS rebinding).
3. O segredo não aparece em mensagem de erro nem em log."""

import re
import sqlite3
from pathlib import Path

import pytest
from apoio import LOCAL
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from plataforma import __main__ as principal
from plataforma.app import criar_app
from plataforma.banco import ARQUIVO, Configuracoes, abrir, cofre, gravar

SITE = "https://acme.atlassian.net"
MAPA = {"rapido": "claude-haiku", "padrao": "claude-sonnet", "forte": "claude-opus"}
SEGREDO = "segredo-que-nao-pode-vazar"


def headless(url, token=SEGREDO):
    return {"modo": "headless", "url_da_ponte": url, "token": token}


def gateway(url, formato="anthropic", chave=SEGREDO):
    return {"modo": "gateway", "url": url, "chave": chave, "formato": formato, "modelos": MAPA}


def conta(site=SITE, token=SEGREDO):
    return {"site": site, "email": "ana@acme.com", "token": token}


# 1. O segredo guardado não vai para outro destino


@pytest.mark.parametrize("rota", ["put", "teste"])
def test_a_new_bridge_url_asks_for_the_token_again_and_sends_nothing(plataforma, escuta, rota):
    plataforma.put("/api/configuracoes/modelo", json=headless("http://192.168.80.1:8765"))

    resposta = (
        plataforma.put("/api/configuracoes/modelo", json=headless(escuta.url, None))
        if rota == "put"
        else plataforma.post("/api/configuracoes/modelo/teste", json=headless(escuta.url, None))
    )

    assert resposta.status_code == 422
    assert "A URL da ponte mudou" in resposta.json()["campos"]["token"]
    assert escuta.pedidos == []
    guardado = plataforma.get("/api/configuracoes/modelo").json()
    assert guardado["url_da_ponte"] == "http://192.168.80.1:8765"


@pytest.mark.parametrize("formato", ["anthropic", "openai"])
@pytest.mark.parametrize("rota", ["put", "teste"])
def test_a_new_gateway_url_asks_for_the_key_again_and_sends_nothing(
    plataforma, escuta, formato, rota
):
    plataforma.put("/api/configuracoes/modelo", json=gateway("https://llm.acme.com", formato))
    corpo = gateway(escuta.url, formato, chave=None)

    resposta = (
        plataforma.put("/api/configuracoes/modelo", json=corpo)
        if rota == "put"
        else plataforma.post("/api/configuracoes/modelo/teste", json=corpo)
    )

    assert resposta.status_code == 422
    assert "A URL do gateway mudou" in resposta.json()["campos"]["chave"]
    assert escuta.pedidos == []


@pytest.mark.parametrize("rota", ["put", "teste"])
def test_a_new_atlassian_site_asks_for_the_token_again_and_sends_nothing(
    plataforma, atlassian, rota
):
    atlassian.conta()
    plataforma.put("/api/configuracoes/atlassian", json=conta())
    corpo = conta("https://outra.atlassian.net", None)

    resposta = (
        plataforma.put("/api/configuracoes/atlassian", json=corpo)
        if rota == "put"
        else plataforma.post("/api/configuracoes/atlassian/teste", json=corpo)
    )

    assert resposta.status_code == 422
    assert "O site mudou" in resposta.json()["campos"]["token"]
    assert atlassian.pedidos == []
    assert plataforma.get("/api/configuracoes/atlassian").json()["site"] == SITE


def test_the_same_url_with_a_trailing_slash_keeps_the_saved_key(plataforma, fake):
    fake.reply(body={"choices": [], "usage": {}})
    plataforma.put("/api/configuracoes/modelo", json=gateway(fake.url, "openai"))

    plataforma.post("/api/configuracoes/modelo/teste", json=gateway(f"{fake.url}/", "openai", None))

    assert fake.requests[0]["authorization"] == f"Bearer {SEGREDO}"


# 2. DNS rebinding: só o próprio host, e escrita só da própria origem


def test_a_request_for_another_host_is_refused(plataforma):
    resposta = plataforma.get("/api/configuracoes/modelo", headers={"Host": "rebind.example"})

    assert resposta.status_code == 400


@pytest.mark.parametrize("origem", ["http://rebind.example", "null", "http://127.0.0.1:9999"])
def test_a_write_from_another_origin_is_refused_and_saves_nothing(plataforma, origem):
    resposta = plataforma.put(
        "/api/configuracoes/modelo",
        json=headless("http://192.168.80.1:8765"),
        headers={"Origin": origem},
    )
    teste = plataforma.post(
        "/api/configuracoes/modelo/teste",
        json=headless("http://192.168.80.1:8765"),
        headers={"Origin": origem},
    )

    assert resposta.status_code == 403 and teste.status_code == 403
    assert plataforma.get("/api/configuracoes/modelo").json() is None


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_a_write_from_the_platform_page_is_accepted(plataforma, host):
    resposta = plataforma.put(
        "/api/configuracoes/modelo",
        json=headless("http://192.168.80.1:8765"),
        headers={"Host": f"{host}:8000", "Origin": f"http://{host}:8000"},
    )

    assert resposta.status_code == 200


def test_the_operator_adds_hosts_through_the_environment(tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<title>Plataforma</title>", encoding="utf-8")
    subida = {}
    monkeypatch.setattr(principal.uvicorn, "run", lambda app, **opcoes: subida.update(app=app))
    monkeypatch.setenv("PLATAFORMA_HOSTS", "plataforma.lan, outra.lan")

    principal.main(["--dados", str(tmp_path / "dados"), "--web", str(web)])

    with TestClient(subida["app"], base_url="http://plataforma.lan") as cliente:
        assert cliente.get("/api/saude").status_code == 200
        assert cliente.get("/api/saude", headers={"Host": "outra.lan"}).status_code == 200
        assert cliente.get("/api/saude", headers={"Host": "rebind.example"}).status_code == 400


def test_the_compose_publishes_the_port_only_on_the_loopback():
    compose = (Path(__file__).parents[1] / "compose.yaml").read_text(encoding="utf-8")
    portas = re.findall(r"^\s*-\s*\"?([0-9.:]+)\"?\s*$", compose, re.MULTILINE)

    assert portas and all(porta.startswith("127.0.0.1:") for porta in portas)


# 3. O segredo não aparece em erro nem em log


@pytest.mark.parametrize(
    "guardado",
    [
        {"modo": "headless", "url_da_ponte": "http://192.168.80.1:8765", "token": f"{SEGREDO}\x00"},
        {"modo": "outro", "url_da_ponte": "http://192.168.80.1:8765", "token": SEGREDO},
        {"modo": "gateway", "url": "ftp://x", "chave": SEGREDO, "formato": "anthropic"},
    ],
)
def test_a_saved_model_that_no_longer_validates_does_not_show_the_secret(tmp_path, guardado):
    dados = tmp_path / "dados"
    app = criar_app(dados, None)
    Configuracoes(abrir(dados), cofre(dados)).gravar("modelo", guardado)

    with TestClient(app, base_url=LOCAL) as cliente, pytest.raises(ValidationError) as erro:
        cliente.get("/api/configuracoes/modelo")

    assert SEGREDO not in str(erro.value)


def test_a_database_error_does_not_show_the_saved_secret(tmp_path):
    banco = abrir(tmp_path / "dados")
    with sqlite3.connect(tmp_path / "dados" / ARQUIVO) as conexao:
        conexao.execute("drop table configuracoes")

    with pytest.raises(OperationalError) as erro:
        gravar(banco, "modelo", headless("http://192.168.80.1:8765"))

    assert "no such table" in str(erro.value)
    assert SEGREDO not in str(erro.value)
