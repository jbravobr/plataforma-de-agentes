"""As telas de Configurações no navegador: o arquiteto salva, testa e vê verde e vermelho.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina."""

import threading
import time
from pathlib import Path

import pytest
import uvicorn
from apoio import porta_fechada
from playwright.sync_api import Page, expect, sync_playwright
from test_headless import INIT, result

from plataforma.app import criar_app

WEB = Path(__file__).parents[1] / "web" / "dist"
SITE = "https://acme.atlassian.net"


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


def resultado(pagina: Page, estado: str):
    return pagina.locator(f"[role=status][data-estado={estado}]")


def test_the_architect_saves_the_headless_model_and_sees_green_then_red(
    pagina, endereco, roteiro, subir
):
    roteiro.passos({"linhas": [INIT, result(texto="ok", stop="end_turn")]})
    ponte = subir()
    pagina.goto(f"{endereco}/#configuracoes-modelo")
    expect(pagina.locator(".rodape")).to_contain_text("Modelo não configurado")

    pagina.get_by_role("radio", name="Claude Code (headless)").check()
    pagina.get_by_label("URL da ponte").fill(ponte.servidor.url)
    pagina.get_by_label("Token da ponte").fill(ponte.ponte.token)
    pagina.get_by_role("button", name="Salvar").click()

    expect(pagina.get_by_text("Configuração salva.")).to_be_visible()
    expect(pagina.get_by_text("Guardado", exact=True)).to_be_visible()
    expect(pagina.locator(".rodape")).to_contain_text("Claude Code (headless)")

    pagina.get_by_role("button", name="Testar conexão").click()
    verde = resultado(pagina, "ok")
    expect(verde).to_contain_text("Ponte encontrada e Claude Code respondendo")
    expect(verde).to_contain_text("9.9.9 (Claude Falso)")
    expect(verde).to_contain_text("Nível rápido (haiku)")

    fora = porta_fechada()
    pagina.get_by_label("URL da ponte").fill(fora)
    expect(pagina.get_by_text("Guardado", exact=True)).to_be_hidden()
    expect(pagina.get_by_role("button", name="Manter o guardado")).to_be_hidden()
    expect(pagina.get_by_text("A URL mudou. Cole o token de novo")).to_be_visible()
    pagina.get_by_role("button", name="Testar conexão").click()
    expect(pagina.locator("#token-erro")).to_contain_text("Cole o token que a ponte imprimiu")

    pagina.get_by_label("Token da ponte").fill(ponte.ponte.token)
    pagina.get_by_role("button", name="Testar conexão").click()
    vermelho = resultado(pagina, "falha")
    expect(vermelho).to_contain_text("A ponte não respondeu")
    expect(vermelho).to_contain_text(f"A ponte não respondeu em {fora}: suba a ponte no host")

    pagina.get_by_label("URL da ponte").fill(ponte.servidor.url)
    expect(pagina.get_by_role("button", name="Manter o guardado")).to_be_visible()


def test_the_architect_fixes_the_site_saves_and_tests_atlassian(pagina, endereco, atlassian):
    atlassian.conta()
    pagina.goto(f"{endereco}/#configuracoes-atlassian")

    pagina.get_by_label("Site").fill("https://acme.example.com")
    pagina.get_by_label("E-mail").fill("ana@acme.com")
    pagina.get_by_label("API token").fill("token-atlassian")
    pagina.get_by_role("button", name="Salvar").click()

    expect(pagina.get_by_role("alert")).to_contain_text("Confira os campos marcados.")
    expect(pagina.locator("#site-erro")).to_contain_text("https://<nome>.atlassian.net")

    pagina.get_by_label("Site").fill(SITE)
    pagina.get_by_role("button", name="Salvar").click()
    expect(pagina.get_by_text("Configuração salva.")).to_be_visible()
    expect(pagina.get_by_text("Guardado", exact=True)).to_be_visible()

    pagina.get_by_role("button", name="Testar conexão").click()
    verde = resultado(pagina, "ok")
    expect(verde).to_contain_text(f"Conectado a {SITE}")
    expect(verde).to_contain_text("Jira: conta de Ana Arquiteta (ana@acme.com).")

    pagina.get_by_label("Site").fill("outra")
    expect(pagina.get_by_text("O site mudou. Cole o API token de novo")).to_be_visible()
    pagina.get_by_role("button", name="Testar conexão").click()
    expect(pagina.locator("#token-erro")).to_contain_text("Cole o API token")
    assert len(atlassian.pedidos) == 2

    pagina.get_by_label("Site").fill("acme")
    pagina.get_by_role("button", name="Manter o guardado").click()
    atlassian.respostas["/rest/api/3/myself"] = (401, {"message": "Unauthorized"})
    pagina.get_by_role("button", name="Testar conexão").click()
    expect(resultado(pagina, "falha")).to_contain_text(
        "O Atlassian recusou o e-mail ou o API token"
    )
    assert atlassian.pedidos[0]["usuario"] == "ana@acme.com:token-atlassian"
