"""Os artefatos no navegador: o agente entrega o ADR e o diagrama na conversa, o arquiteto vê o
documento formatado e o diagrama desenhado pelo Mermaid de verdade, troca as abas e baixa os
quatro arquivos. O PNG nasce no navegador e sobe ao servidor.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina. O gateway é o
falso, no formato OpenAI, que chama as ferramentas de entrega. Com U4_CAPTURAS no ambiente, os
testes gravam as telas nessa pasta."""

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from apoio_conversa import MANDATE, agente, chamadas, roteirizar, texto
from casos_de_diagrama import CASOS
from casos_de_documento import ADR
from playwright.sync_api import Page, expect
from test_diagramas import INJECAO, _com_texto
from test_telas_conversa import criar, preparar

CAPTURAS = os.environ.get("U4_CAPTURAS")
FERRAMENTAS = {
    "fluxo": "entregar_diagrama_fluxo",
    "c4": "entregar_diagrama_c4",
    "sequencia": "entregar_diagrama_sequencia",
}
ASSINATURA_DO_PNG = b"\x89PNG\r\n\x1a\n"


def capturar(tela: Page, nome: str, alvo=None):
    if CAPTURAS:
        Path(CAPTURAS).mkdir(parents=True, exist_ok=True)
        caminho = str(Path(CAPTURAS) / nome)
        (alvo or tela).screenshot(path=caminho, **({} if alvo else {"full_page": True}))


def vigiar(tela: Page) -> list[str]:
    """Os erros da página: exceção solta e erro no console."""
    erros: list[str] = []
    tela.on("pageerror", lambda e: erros.append(str(e)))
    tela.on("console", lambda m: erros.append(m.text) if m.type == "error" else None)
    return erros


def desenhado(desenho) -> str:
    """O texto do SVG sem espaços: o Mermaid quebra o rótulo longo em linhas."""
    return re.sub(r"\s+", "", desenho.evaluate("s => s.textContent"))


def entrega(conteudo, substitui=None):
    return {**conteudo, "substitui": substitui}


def conversar(tela: Page, endereco: str, mensagem: str):
    tela.goto(f"{endereco}/#conversa")
    tela.get_by_label("Mensagem para Curador de cards").fill(mensagem)
    tela.get_by_role("button", name="Enviar").click()
    expect(tela.locator(".msg[data-estado=resposta]")).to_have_count(1)


def baixar(tela: Page, link) -> tuple[str, bytes]:
    with tela.expect_download() as baixado:
        link.click()
    return baixado.value.suggested_filename, Path(baixado.value.path()).read_bytes()


def test_the_agent_delivers_an_adr_and_a_flow_and_the_four_files_download(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    for n in range(1, 13):
        criar(pagina, endereco, "mandates", {**MANDATE, "titulo": f"Regra {n}"})
    criar(pagina, endereco, "agentes", agente(artefatos=["adr", "fluxo"]))
    roteirizar(
        fake,
        chamadas(
            ("entregar_adr", entrega(ADR)),
            ("entregar_diagrama_fluxo", entrega(CASOS["fluxo"])),
        ),
        texto("Entreguei o **ADR** e o diagrama de fluxo."),
    )
    erros = vigiar(pagina)

    conversar(pagina, endereco, "Escreva o ADR e o fluxo do PSR-482.")

    adr, fluxo = pagina.locator(".art").all()
    expect(adr).to_contain_text("ADR · Conciliação de pagamentos assíncrona por filas")
    documento = adr.locator(".doc")
    for secao in (
        "Contexto do card",
        "Direcionamentos do arquiteto",
        "Decisões",
        "Suposições do agente",
        "Perguntas e respostas",
        "Pendências",
        "Consequências",
    ):
        expect(documento.get_by_role("heading", name=secao)).to_be_visible()
    expect(
        documento.locator("strong", has_text="Cada linha vira uma mensagem na fila.")
    ).to_be_visible()

    desenho = fluxo.locator(".diag svg")
    expect(desenho).to_be_visible()
    assert "Ingestãodeliquidação" in desenhado(desenho)
    assert "Casoucomatransação?" in desenhado(desenho)
    png = fluxo.get_by_role("link", name="conciliacao-por-filas-fluxo-v1.png")
    expect(png).to_be_visible()
    capturar(pagina, "artefatos-na-conversa.png")

    fluxo.get_by_role("tab", name="Fonte Mermaid").click()
    expect(fluxo.locator("pre.fonte")).to_contain_text("flowchart LR")
    fluxo.get_by_role("tab", name="draw.io").click()
    expect(fluxo.locator("pre.fonte")).to_contain_text("<mxfile")
    capturar(pagina, "aba-drawio.png", fluxo)

    api = pagina.request
    nome, md = baixar(pagina, adr.get_by_role("link", name=re.compile(r"\.md$")))
    assert nome == "conciliacao-de-pagamentos-assincrona-por-filas-adr-v1.md"
    assert (
        md.decode()
        == api.get(f"{endereco}/api/artefatos/1").json()["versoes"][0]["arquivos"][0]["texto"]
    )
    arquivos = {}
    for formato in ("mmd", "drawio", "png"):
        nome, dados = baixar(
            pagina, fluxo.get_by_role("link", name=f"conciliacao-por-filas-fluxo-v1.{formato}")
        )
        arquivos[nome] = dados
    assert sorted(arquivos) == [
        "conciliacao-por-filas-fluxo-v1.drawio",
        "conciliacao-por-filas-fluxo-v1.mmd",
        "conciliacao-por-filas-fluxo-v1.png",
    ]
    assert arquivos["conciliacao-por-filas-fluxo-v1.mmd"].decode().startswith("flowchart LR\n")
    raiz = ET.fromstring(arquivos["conciliacao-por-filas-fluxo-v1.drawio"])
    assert raiz.tag == "mxfile"
    assert arquivos["conciliacao-por-filas-fluxo-v1.png"].startswith(ASSINATURA_DO_PNG)
    assert erros == []


@pytest.mark.parametrize("tipo", list(CASOS))
def test_each_reference_diagram_renders_on_its_page_and_gets_its_png(
    pagina: Page, endereco, fake, atlassian, tipo
):
    preparar(pagina, endereco, fake, atlassian)
    criar(pagina, endereco, "agentes", agente(artefatos=[tipo]))
    roteirizar(fake, chamadas((FERRAMENTAS[tipo], entrega(CASOS[tipo]))), texto("Feito."))
    erros = vigiar(pagina)
    conversar(pagina, endereco, "Desenhe.")

    pagina.get_by_role("link", name="Abrir o artefato").click()
    expect(pagina).to_have_url(f"{endereco}/#artefato/1/1")
    expect(pagina.locator(".cab h1")).to_have_text(CASOS[tipo]["titulo"])
    desenho = pagina.locator(".diag svg")
    expect(desenho).to_be_visible()
    assert "Workerdeconciliação" in desenhado(desenho)
    expect(pagina.get_by_role("link", name=re.compile(rf"-{tipo}-v1\.png$"))).to_be_visible()
    capturar(pagina, f"diagrama-{tipo}.png")

    (arquivo,) = [
        a
        for a in pagina.request.get(f"{endereco}/api/artefatos/1").json()["versoes"][0]["arquivos"]
        if a["formato"] == "png"
    ]
    assert arquivo["pronto"] is True
    assert erros == []


def test_a_second_delivery_shows_version_2_and_the_artifact_page_lists_both(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    for n in range(1, 13):
        criar(pagina, endereco, "mandates", {**MANDATE, "titulo": f"Regra {n}"})
    criar(pagina, endereco, "agentes", agente(artefatos=["adr"]))
    roteirizar(
        fake,
        chamadas(("entregar_adr", entrega(ADR))),
        texto("Entreguei o ADR."),
        chamadas(("entregar_adr", entrega({**ADR, "titulo": "Conciliação no RabbitMQ"}, 1))),
        texto("Ajustei o título."),
    )
    conversar(pagina, endereco, "Escreva o ADR.")
    pagina.get_by_label("Mensagem para Curador de cards").fill("Mude o título.")
    pagina.get_by_role("button", name="Enviar").click()

    expect(pagina.locator(".art")).to_have_count(2)
    expect(pagina.locator(".art").nth(1)).to_contain_text("versão 2, gerada nesta conversa")
    pagina.locator(".art").nth(1).get_by_role("link", name="Abrir o artefato").click()
    expect(pagina.locator(".cab h1")).to_have_text("Conciliação no RabbitMQ")
    expect(pagina.locator(".lead")).to_contain_text("Versão 2 de 2")
    expect(pagina.locator(".lead")).to_contain_text("ajuste: “Mude o título.”")
    pagina.get_by_role("link", name="Versão 1").click()
    expect(pagina.locator(".cab h1")).to_have_text(ADR["titulo"])
    capturar(pagina, "artefato-adr.png")


@pytest.mark.parametrize("tipo", list(CASOS))
def test_a_mermaid_directive_in_a_label_does_not_reach_the_drawing(
    pagina: Page, endereco, fake, atlassian, tipo
):
    preparar(pagina, endereco, fake, atlassian)
    criar(pagina, endereco, "agentes", agente(artefatos=[tipo]))
    caso = _com_texto(CASOS[tipo], INJECAO)
    roteirizar(fake, chamadas((FERRAMENTAS[tipo], entrega(caso))), texto("Feito."))
    erros = vigiar(pagina)
    conversar(pagina, endereco, "Desenhe.")

    desenho = pagina.locator(".diag svg")
    expect(desenho).to_be_visible()
    assert "{init:" in desenhado(desenho)
    estilos = desenho.evaluate("s => [...s.querySelectorAll('style')].map(e => e.textContent)")
    assert not [e for e in estilos if "display:none" in e.replace(" ", "")]
    assert pagina.evaluate("getComputedStyle(document.body).display") != "none"
    assert erros == []
