"""A revisão e a entrega no navegador: o arquiteto responde às perguntas, que aparecem por fase
com as pendentes primeiro, confirma uma suposição, pede ajuste no diagrama, vê a versão nova,
aceita tudo e entrega no Confluence, no Jira e no zip. A tela gera o PNG do diagrama antes de a
entrega abrir. O Atlassian é o falso local, que guarda a página e o comentário.

Usa a web compilada e o Chrome da máquina. Com U6_CAPTURAS no ambiente, grava as telas e o zip
nessa pasta."""

import io
import os
import re
import threading
import time
import zipfile
from pathlib import Path

import pytest
import uvicorn
from apoio_conversa import EMAIL, MAPA, SITE, agente, card, chamadas, roteirizar, texto
from atlassian_falso import AtlassianFalso
from casos_de_diagrama import FLUXO
from casos_de_documento import ADR, CURADORIA
from conftest import WEB
from playwright.sync_api import Page, expect

from plataforma.app import criar_app

CAPTURAS = os.environ.get("U6_CAPTURAS")


def capturar(tela: Page, nome: str):
    if CAPTURAS:
        Path(CAPTURAS).mkdir(parents=True, exist_ok=True)
        tela.screenshot(path=str(Path(CAPTURAS) / nome), full_page=True)


@pytest.fixture
def falso():
    servidor = AtlassianFalso()
    servidor.conta()
    servidor.respostas["/rest/api/3/issue/PSR-482"] = (200, card())
    threading.Thread(target=servidor.servidor.serve_forever, daemon=True).start()
    yield servidor
    servidor.servidor.shutdown()
    servidor.servidor.server_close()


@pytest.fixture
def no_falso(tmp_path, falso):
    """A plataforma no ar, com a web, apontada para o Atlassian falso."""
    if not (WEB / "index.html").exists():
        pytest.fail("a web não está compilada: rode npm --prefix web run build")
    app = criar_app(tmp_path / "dados", WEB, lambda site: falso.url)
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=servidor.run, daemon=True)
    thread.start()
    fim = time.monotonic() + 10
    while not servidor.started and time.monotonic() < fim:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{servidor.servers[0].sockets[0].getsockname()[1]}"
    servidor.should_exit = True
    thread.join(10)


def entrega(conteudo, substitui=None):
    return {**conteudo, "substitui": substitui}


def ate_a_revisao(tela: Page, endereco: str, fake):
    api = tela.request
    modelo = {"modo": "gateway", "url": fake.url, "chave": "k", "formato": "openai"}
    assert api.put(f"{endereco}/api/configuracoes/modelo", data={**modelo, "modelos": MAPA}).ok
    conta = {"site": SITE, "email": EMAIL, "token": "token-atlassian"}
    assert api.put(f"{endereco}/api/configuracoes/atlassian", data=conta).ok
    for nome, tipos in (("Curador", ["curadoria"]), ("Redator", ["adr", "fluxo"])):
        corpo = {"conteudo": agente(nome, artefatos=tipos)}
        assert api.post(f"{endereco}/api/agentes", data=corpo).ok
    fases = [
        {"nome": "Curadoria", "agente": 1, "instrucao": "Cure.", "artefatos": ["curadoria"]},
        {"nome": "Artefatos", "agente": 2, "instrucao": "Escreva.", "artefatos": ["adr", "fluxo"]},
    ]
    fases = [{**f, "portao": None} for f in fases]
    workflow = {"conteudo": {"nome": "Dois passos", "descricao": "Dois.", "fases": fases}}
    assert api.post(f"{endereco}/api/workflows", data=workflow).ok
    ajustado = {**FLUXO, "titulo": "Conciliação por filas com DLQ"}
    roteirizar(
        fake,
        chamadas(
            ("entregar_curadoria", entrega(CURADORIA)),
            ("registrar", {"tipo": "pergunta", "texto": "Quem opera a fila?"}),
            ("registrar", {"tipo": "suposicao", "texto": "Supus o pico de 1,2 milhão."}),
        ),
        texto("Curadoria feita."),
        chamadas(
            ("entregar_adr", entrega(ADR)),
            ("entregar_diagrama_fluxo", entrega(FLUXO)),
            ("registrar", {"tipo": "pergunta", "texto": "Qual a retenção da DLQ?"}),
        ),
        texto("ADR e fluxo entregues."),
        chamadas(("entregar_diagrama_fluxo", entrega(ajustado, substitui=3))),
        texto("Mostrei a DLQ."),
    )
    disparo = {"workflow": 1, "card": "PSR-482", "direcionamento": "", "texto_do_card": None}
    assert api.post(f"{endereco}/api/execucoes", data=disparo).ok
    fim = time.monotonic() + 30
    while api.get(f"{endereco}/api/execucoes/1").json()["estado"] != "esperando_revisao":
        assert time.monotonic() < fim, "a execução não chegou à revisão"
        time.sleep(0.1)


def responder(tela: Page, pergunta: str, resposta: str):
    bloco = tela.locator(".q", has_text=pergunta)
    bloco.get_by_label("Sua resposta").fill(resposta)
    bloco.get_by_role("button", name="Registrar resposta").click()
    expect(bloco.locator(".resp")).to_contain_text(resposta)


def aceitar(tela: Page, aba: str):
    tela.get_by_role("tab", name=aba).click()
    tela.get_by_role("tabpanel").get_by_role("button", name="Aceitar").click()
    expect(tela.get_by_role("tab", name=aba)).to_contain_text("Aceito")


def test_the_architect_reviews_asks_an_adjustment_accepts_and_delivers(
    pagina: Page, no_falso, fake, falso
):
    ate_a_revisao(pagina, no_falso, fake)
    pagina.goto(f"{no_falso}/#revisao/1")

    titulos = pagina.locator("#perguntas ~ div h3")
    expect(titulos).to_have_text(
        [re.compile("^Fase 1 · Curadoria"), re.compile("^Fase 2 · Artefatos")]
    )
    expect(pagina.locator(".nums")).to_contain_text("2 perguntas sem resposta")
    expect(pagina.locator("#entrega ~ .vazio")).to_contain_text("Responder P1 e P2.")
    capturar(pagina, "revisao-aberta.png")

    responder(pagina, "Quem opera a fila?", "O time de plataforma.")
    expect(pagina.locator("#perguntas ~ div h3").last).to_have_text("Respondidas")
    pagina.locator(".q", has_text="Supus o pico").get_by_role("button", name="Confirmar").click()
    expect(pagina.locator(".q", has_text="Supus o pico")).to_contain_text("Confirmada")

    fake.atraso = 0.5
    pagina.get_by_role("tab", name="Diagrama de fluxo").click()
    painel = pagina.get_by_role("tabpanel")
    painel.get_by_role("button", name="Pedir ajuste").click()
    painel.get_by_label("O que ajustar").fill("Mostre a DLQ.")
    painel.get_by_role("button", name="Enviar o ajuste").click()
    expect(painel).to_contain_text("Redator está refazendo")
    capturar(pagina, "revisao-ajuste.png")
    expect(pagina.get_by_role("tab", name="Diagrama de fluxo")).to_contain_text("v2 para decidir")
    expect(painel).to_contain_text("Conciliação por filas com DLQ")
    expect(painel).to_contain_text("ajustado: “Mostre a DLQ.”")

    responder(pagina, "Qual a retenção da DLQ?", "Sete dias.")
    for aba in ("Relatório de curadoria", "ADR", "Diagrama de fluxo"):
        aceitar(pagina, aba)
    pagina.get_by_role("tab", name="ADR").click()
    expect(pagina.get_by_role("tabpanel")).to_contain_text("Resposta do arquiteto: Sete dias.")

    confluence = pagina.locator(
        ".tres > section", has=pagina.get_by_role("heading", name="Publicar no Confluence")
    )
    expect(confluence.get_by_label("Espaço", exact=True)).to_have_value("ARQ")
    publicar = confluence.get_by_role("button", name="Publicar")
    expect(publicar).to_be_enabled(timeout=30_000)
    capturar(pagina, "revisao-pronta.png")
    publicar.click()
    expect(confluence.locator(".ok")).to_contain_text("ARQ › PSR-482 · Conciliação")
    jira = pagina.locator(
        ".tres > section", has=pagina.get_by_role("heading", name="Comentar no card do Jira")
    )
    jira.get_by_role("button", name="Comentar em PSR-482").click()
    expect(jira.locator(".ok")).to_contain_text("Comentário publicado em PSR-482")
    with pagina.expect_download() as baixado:
        pagina.get_by_role("button", name="Baixar psr-482-artefatos.zip").click()
    expect(pagina.locator(".cab")).to_contain_text("Entregue")
    capturar(pagina, "entrega-feita.png")

    zip_ = Path(baixado.value.path()).read_bytes()
    with zipfile.ZipFile(io.BytesIO(zip_)) as pacote:
        assert "psr-482-fluxo.png" in pacote.namelist()
    [pagina_publicada] = falso.paginas.values()
    assert "<strong>Resposta do arquiteto:</strong> Sete dias." in pagina_publicada["corpo"]
    assert sorted(falso.anexos[pagina_publicada["id"]]) == [
        "psr-482-fluxo.drawio",
        "psr-482-fluxo.mmd",
        "psr-482-fluxo.png",
    ]
    assert len(falso.comentarios["PSR-482"]) == 1
    if CAPTURAS:
        (Path(CAPTURAS) / baixado.value.suggested_filename).write_bytes(zip_)
