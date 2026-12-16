import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
import uvicorn
from apoio import LOCAL, AtlassianFalsa, Escuta, FakeGateway
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from roteiro_claude import CLAUDE, Roteiro

from plataforma.app import criar_app
from plataforma.modelo.ponte_claude import Ponte, ServidorDaPonte
from plataforma.modelo.transporte_ponte import TransportePonte, ponte_client

WEB = Path(__file__).parents[1] / "web" / "dist"


@pytest.fixture
def roteiro(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_FALSO", str(tmp_path))
    return Roteiro(tmp_path)


class Subida:
    def __init__(self, ponte):
        self.ponte = ponte
        self.servidor = ServidorDaPonte("127.0.0.1", 0, ponte)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def cliente(self, token=None):
        return ponte_client(self.servidor.url, token or self.ponte.token)

    def transporte(self):
        return TransportePonte(self.cliente())

    def parar(self):
        self.ponte.encerrar()
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture
def subir(roteiro):
    subidas = []

    def _subir(**opcoes):
        base = Ponte(CLAUDE, roteiro.raiz, "segredo", limite=2, prazo=30.0)
        subidas.append(Subida(replace(base, **opcoes)))
        return subidas[-1]

    yield _subir
    for subida in subidas:
        subida.parar()


@pytest.fixture
def fake():
    gateway = FakeGateway()
    thread = threading.Thread(target=gateway.server.serve_forever, daemon=True)
    thread.start()
    yield gateway
    gateway.server.shutdown()
    gateway.server.server_close()


@pytest.fixture
def atlassian():
    falsa = AtlassianFalsa()
    threading.Thread(target=falsa.servidor.serve_forever, daemon=True).start()
    yield falsa
    falsa.servidor.shutdown()
    falsa.servidor.server_close()


@pytest.fixture
def escuta():
    servidor = Escuta()
    threading.Thread(target=servidor.servidor.serve_forever, daemon=True).start()
    yield servidor
    servidor.servidor.shutdown()
    servidor.servidor.server_close()


@pytest.fixture
def plataforma(tmp_path, atlassian):
    """A API como o navegador do arquiteto a vê: em 127.0.0.1, com a Atlassian falsa."""
    app = criar_app(tmp_path / "dados", None, lambda site: atlassian.url)
    with TestClient(app, base_url=LOCAL) as cliente:
        yield cliente


@pytest.fixture
def endereco(tmp_path, atlassian):
    if not (WEB / "index.html").exists():
        pytest.fail("a web não está compilada: rode npm --prefix web run build")
    app = criar_app(tmp_path / "dados", WEB, lambda site: atlassian.url)
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=servidor.run, daemon=True)
    thread.start()
    fim = time.monotonic() + 10
    while not servidor.started and time.monotonic() < fim:
        time.sleep(0.02)
    porta = servidor.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{porta}"
    servidor.should_exit = True
    thread.join(10)


@pytest.fixture
def pagina():
    expect.set_options(timeout=15_000)
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch(channel="chrome")
        yield navegador.new_page()
        navegador.close()
