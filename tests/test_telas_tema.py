"""Os dois temas e os atalhos de uso no navegador: a escolha do tema fica guardada, todo texto
tem contraste nos dois, e o arquiteto chega ao que espera por ele sem procurar.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina."""

import pytest
from apoio_conversa import agente
from playwright.sync_api import Page, expect
from test_telas_execucoes import criar, interrompida  # noqa: F401
from test_telas_revisao import ate_a_revisao, falso, no_falso  # noqa: F401

CONTRASTE_MINIMO = 4.5
TELAS = [
    "inicio",
    "conversa",
    "execucoes",
    "execucao/1",
    "revisao/1",
    "agentes",
    "agente/1",
    "skills",
    "workflows",
    "workflow/1",
    "mandates",
    "configuracoes-modelo",
    "configuracoes-atlassian",
    "pacotes",
]

SEM_CONTRASTE = """(minimo) => {
  const tela = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = (cor) => {
    tela.clearRect(0, 0, 1, 1); tela.fillStyle = cor; tela.fillRect(0, 0, 1, 1);
    return [...tela.getImageData(0, 0, 1, 1).data];
  };
  const luz = (c) => {
    const linear = (x) => x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
    const [r, g, b] = c.map((x) => linear(x / 255));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const fundo = (e) => {
    for (; e; e = e.parentElement) {
      const c = rgba(getComputedStyle(e).backgroundColor);
      if (c[3] === 255) return c;
    }
    return [255, 255, 255, 255];
  };
  const ruins = new Set();
  for (const e of document.querySelectorAll('body *')) {
    if (e.closest('svg, :disabled') || !e.checkVisibility()) continue;
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim())) continue;
    const [a, b] = [rgba(getComputedStyle(e).color), fundo(e)].map((c) => luz(c.slice(0, 3)));
    const razao = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const nome = `${e.className || e.tagName}: ${e.textContent.trim().slice(0, 40)}`;
    if (razao < minimo) ruins.add(`${nome} (${razao.toFixed(2)})`);
  }
  return [...ruins];
}"""


def fundo(tela: Page) -> str:
    return tela.evaluate("getComputedStyle(document.body).backgroundColor")


def test_the_theme_follows_the_system_until_the_architect_chooses_one(pagina: Page, endereco):
    pagina.emulate_media(color_scheme="light")
    pagina.goto(f"{endereco}/#inicio")
    tema = pagina.get_by_role("radiogroup", name="Tema")
    expect(tema.get_by_role("radio", name="Sistema")).to_be_checked()
    claro = fundo(pagina)
    pagina.emulate_media(color_scheme="dark")
    escuro = fundo(pagina)
    assert claro != escuro

    tema.get_by_text("Claro").click()
    assert fundo(pagina) == claro
    pagina.reload()
    expect(tema.get_by_role("radio", name="Claro")).to_be_checked()
    assert fundo(pagina) == claro

    pagina.emulate_media(color_scheme="light")
    tema.get_by_text("Escuro").click()
    assert fundo(pagina) == escuro

    tema.get_by_text("Sistema").click()
    pagina.reload()
    assert fundo(pagina) == claro


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_every_text_has_contrast_in_both_themes(pagina: Page, no_falso, fake, tema):  # noqa: F811
    ate_a_revisao(pagina, no_falso, fake)
    pagina.emulate_media(color_scheme=tema, reduced_motion="reduce")
    ruins = {}
    for rota in TELAS:
        pagina.goto(f"{no_falso}/#{rota}")
        expect(pagina.locator("main h1")).to_be_visible()
        expect(pagina.get_by_text("Carregando…")).to_have_count(0)
        if achados := pagina.evaluate(SEM_CONTRASTE, CONTRASTE_MINIMO):
            ruins[rota] = achados
    assert ruins == {}


def test_home_lists_first_what_waits_for_the_architect(pagina: Page, no_falso, fake):  # noqa: F811
    ate_a_revisao(pagina, no_falso, fake)
    pagina.goto(f"{no_falso}/#inicio")
    expect(pagina.locator("main h2").first).to_have_text("Aguardando você 1")
    pagina.locator("main .item").first.click()
    expect(pagina).to_have_url(f"{no_falso}/#revisao/1")


def test_the_whole_row_opens_the_execution_and_the_filters_show_their_counts(
    pagina: Page,
    interrompida,  # noqa: F811
    endereco,
):
    pagina.goto(f"{endereco}/#execucoes")
    expect(pagina.get_by_role("button", name="Todas 1")).to_be_visible()
    expect(pagina.get_by_role("button", name="Aguardando você 0")).to_be_visible()
    pagina.get_by_role("row", name="Rápido").click()
    expect(pagina).to_have_url(f"{endereco}/#execucao/1")


def test_the_review_bar_takes_the_architect_to_each_part(pagina: Page, no_falso, fake):  # noqa: F811
    ate_a_revisao(pagina, no_falso, fake)
    pagina.goto(f"{no_falso}/#revisao/1")
    barra = pagina.get_by_role("navigation", name="Partes da revisão")
    barra.get_by_role("button", name="3 artefatos para decidir").click()
    expect(pagina.get_by_role("heading", name="Artefatos", exact=True)).to_be_focused()
    expect(pagina.get_by_role("heading", name="Artefatos", exact=True)).to_be_in_viewport()
    expect(barra).to_be_in_viewport()
    expect(pagina).to_have_url(f"{no_falso}/#revisao/1")


def test_the_arrow_keys_move_between_the_artifact_tabs(pagina: Page, no_falso, fake):  # noqa: F811
    ate_a_revisao(pagina, no_falso, fake)
    pagina.goto(f"{no_falso}/#revisao/1")
    pagina.get_by_role("tab", name="Relatório de curadoria").click()
    pagina.keyboard.press("ArrowDown")
    adr = pagina.get_by_role("tab", name="ADR")
    expect(adr).to_be_focused()
    expect(adr).to_have_attribute("aria-selected", "true")


def test_a_click_outside_the_dispatch_dialog_keeps_what_was_typed(pagina: Page, endereco):
    criar(pagina, endereco, "agentes", agente("Curador"))
    fase = {"nome": "Só", "agente": 1, "instrucao": "Cure.", "artefatos": [], "portao": None}
    criar(pagina, endereco, "workflows", {"nome": "Rápido", "descricao": "Uma.", "fases": [fase]})
    pagina.goto(f"{endereco}/#inicio")
    pagina.get_by_role("button", name="Disparar workflow").click()
    campo = pagina.get_by_role("dialog").get_by_label("Direcionamento")
    campo.fill("Priorize o RabbitMQ.")
    pagina.mouse.click(5, 5)
    expect(campo).to_have_value("Priorize o RabbitMQ.")
