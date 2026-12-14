"""A conversa no navegador: o arquiteto escolhe o agente, envia com Ctrl+Enter, vê o agente
pensar e chamar as ferramentas, e a resposta chega com o rastro de skills e fontes. Em Agentes,
Conversar abre uma conversa nova e Testar faz a pergunta fixa.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina. O gateway é o
falso, no formato OpenAI, que chama ferramentas; a Atlassian é a falsa. Com U3_CAPTURAS no
ambiente, os testes gravam as telas nessa pasta."""

import os
from pathlib import Path

from apoio import porta_fechada
from apoio_conversa import (
    EMAIL,
    MANDATE,
    MAPA,
    SITE,
    SKILL_DE_VOLUME,
    SKILL_FIXA,
    agente,
    card,
    chamadas,
    pagina_confluence,
    roteirizar,
    texto,
)
from playwright.sync_api import Page, expect

from plataforma.agente import PERGUNTA_DE_TESTE

CAPTURAS = os.environ.get("U3_CAPTURAS")


def capturar(tela: Page, nome: str):
    if CAPTURAS:
        Path(CAPTURAS).mkdir(parents=True, exist_ok=True)
        tela.screenshot(path=str(Path(CAPTURAS) / nome), full_page=True)


def preparar(tela: Page, endereco: str, fake, atlassian):
    api = tela.request
    modelo = {"modo": "gateway", "url": fake.url, "chave": "k", "formato": "openai"}
    assert api.put(f"{endereco}/api/configuracoes/modelo", data={**modelo, "modelos": MAPA}).ok
    atlassian.conta()
    conta = {"site": SITE, "email": EMAIL, "token": "token-atlassian"}
    assert api.put(f"{endereco}/api/configuracoes/atlassian", data=conta).ok


def criar(tela: Page, endereco: str, rota: str, conteudo: dict) -> int:
    resposta = tela.request.post(f"{endereco}/api/{rota}", data={"conteudo": conteudo})
    assert resposta.ok, resposta.text()
    return resposta.json()["numero"]


def test_the_architect_talks_to_an_agent_and_sees_the_chosen_skill_and_the_sources(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    atlassian.respostas["/rest/api/3/issue/PSR-482"] = (200, card())
    fixa = criar(pagina, endereco, "skills", SKILL_FIXA)
    criar(pagina, endereco, "skills", SKILL_DE_VOLUME)
    criar(pagina, endereco, "mandates", MANDATE)
    criar(pagina, endereco, "agentes", agente("Leitor de specs"))
    criar(
        pagina,
        endereco,
        "agentes",
        agente(mandates=True, jira=True, escolher=True, skills=[fixa]),
    )
    motivo = "O arquiteto perguntou do pico de fim de mês."
    fake.atraso = 0.6
    roteirizar(
        fake,
        chamadas(("carregar_skill", {"nome": "Estimativa de volume", "motivo": motivo})),
        chamadas(("ler_card_jira", {"chave": "PSR-482"}), ("ler_mandates", {})),
        texto(
            "Quase pronto. O MAN-01 pede o Kafka para o evento entre domínios.\n"
            "Falta dizer o pico de fim de mês: o card cita a média."
        ),
    )

    pagina.goto(f"{endereco}/#conversa")
    expect(pagina.get_by_role("heading", name="Conversa", exact=True)).to_be_visible()
    pagina.get_by_label("Agente").select_option(label="Curador de cards")
    expect(pagina.get_by_text("Nível rápido · 1 skill fixa e escolhe sozinho")).to_be_visible()
    caixa = pagina.get_by_label("Mensagem para Curador de cards")
    caixa.fill("O PSR-482 aguenta o pico de fim de mês?")
    caixa.press("Control+Enter")

    expect(pagina).to_have_url(f"{endereco}/#conversa/1")
    expect(pagina.locator(".msg.eu")).to_contain_text("O PSR-482 aguenta o pico de fim de mês?")
    andamento = pagina.get_by_role("list", name="Andamento")
    expect(andamento).to_contain_text("Lendo o card PSR-482 no Jira")
    expect(pagina.get_by_role("button", name="Enviar")).to_be_disabled()

    resposta = pagina.locator(".msg[data-estado=resposta]")
    expect(resposta).to_contain_text("O MAN-01 pede o Kafka para o evento entre domínios.")
    skills = resposta.get_by_role("group", name="Skills")
    expect(skills).to_contain_text("Critérios INVEST · fixa")
    expect(skills).to_contain_text("Estimativa de volume · escolhida")
    expect(resposta).to_contain_text(f"Escolheu Estimativa de volume: {motivo}")
    fontes = resposta.get_by_role("group", name="Fontes lidas")
    expect(fontes).to_contain_text("Jira · PSR-482 · Conciliação fora da janela noturna")
    expect(fontes).to_contain_text("Mandate · MAN-01 · Eventos entre domínios só no Kafka")
    expect(resposta).to_contain_text("Uso: 300 tokens de entrada e 60 de saída.")
    expect(pagina.get_by_role("button", name="Enviar")).to_be_enabled()
    capturar(pagina, "conversa-com-rastro.png")

    pagina.goto(f"{endereco}/#conversa")
    anteriores = pagina.get_by_label("Conversas anteriores")
    expect(anteriores).to_contain_text("O PSR-482 aguenta o pico de fim de mês?")
    expect(anteriores).to_contain_text("Curador de cards · versão 1 · 2 mensagens")


def test_conversar_in_agents_opens_a_new_conversation_with_that_agent(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    criar(pagina, endereco, "agentes", agente())
    criar(pagina, endereco, "agentes", agente("Desenhista", instrucoes="Você desenha."))

    pagina.goto(f"{endereco}/#agentes")
    pagina.get_by_role("link", name="Conversar com Desenhista").click()

    expect(pagina).to_have_url(f"{endereco}/#conversa/nova/2")
    expect(pagina.get_by_label("Agente")).to_have_value("2")
    expect(pagina.get_by_label("Mensagem para Desenhista")).to_be_focused()


def test_testar_asks_the_fixed_question_and_shows_the_result_and_the_trace(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    criar(pagina, endereco, "mandates", MANDATE)
    criar(pagina, endereco, "agentes", agente(mandates=True))
    roteirizar(fake, chamadas(("ler_mandates", {})), texto("Curo cards. Aplico o MAN-01."))

    pagina.goto(f"{endereco}/#agentes")
    pagina.get_by_role("button", name="Testar Curador de cards").click()

    dialogo = pagina.get_by_role("dialog", name="Testar Curador de cards")
    expect(dialogo).to_contain_text(PERGUNTA_DE_TESTE)
    expect(dialogo).to_contain_text("Curo cards. Aplico o MAN-01.")
    expect(dialogo.get_by_role("group", name="Fontes lidas")).to_contain_text("Mandate · MAN-01")
    capturar(pagina, "testar.png")
    dialogo.get_by_role("link", name="Abrir como conversa").click()
    expect(pagina).to_have_url(f"{endereco}/#conversa/1")


def test_a_missing_card_and_a_page_outside_the_spaces_show_as_not_read(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    atlassian.respostas["/wiki/rest/api/content/900"] = (
        200,
        pagina_confluence("900", "RH", "Salários"),
    )
    criar(pagina, endereco, "agentes", agente(jira=True, confluence=["ARQ"]))
    roteirizar(
        fake,
        chamadas(("ler_card_jira", {"chave": "PSR-999"}), ("ler_pagina_confluence", {"id": "900"})),
        texto("Não li o card nem a página."),
    )

    pagina.goto(f"{endereco}/#conversa")
    pagina.get_by_label("Mensagem para Curador de cards").fill("Leia o PSR-999 e a página 900.")
    pagina.get_by_role("button", name="Enviar").click()

    nao_leu = pagina.get_by_role("group", name="Não leu")
    expect(nao_leu).to_contain_text(
        f"O card PSR-999 não existe no Jira, ou a conta {EMAIL} não tem acesso a ele."
    )
    expect(nao_leu).to_contain_text(
        "A página 900 está no espaço RH, fora dos espaços que este agente pode ler (ARQ)."
    )
    expect(pagina.get_by_role("group", name="Fontes lidas")).to_be_hidden()
    capturar(pagina, "nao-leu.png")


def test_a_bridge_that_is_down_shows_a_clear_message(pagina: Page, endereco):
    url = porta_fechada()
    acesso = {"modo": "headless", "url_da_ponte": url, "token": "t"}
    assert pagina.request.put(f"{endereco}/api/configuracoes/modelo", data=acesso).ok
    criar(pagina, endereco, "agentes", agente())

    pagina.goto(f"{endereco}/#conversa")
    pagina.get_by_label("Mensagem para Curador de cards").fill("Oi.")
    pagina.get_by_role("button", name="Enviar").click()

    alerta = pagina.locator(".msg[data-estado=falha]").get_by_role("alert")
    expect(alerta).to_contain_text("A ponte não respondeu")
    expect(alerta).to_contain_text(f"A ponte não respondeu em {url}: suba a ponte no host")
    expect(alerta).to_contain_text("--porta-mcp 8766")
    expect(pagina.locator(".msg[data-estado=falha]")).not_to_contain_text("Uso:")
    capturar(pagina, "erro-ponte-fora.png")


RESPOSTA_EM_MARKDOWN = """## Parecer

O **MAN-01** vale para o PSR-482.

- fila de trabalho no RabbitMQ
- evento no `pagamentos.eventos`

| Mandate | Situação |
| --- | --- |
| MAN-01 | atende |

```
retry: 3
```

<img src=x onerror="window.__xss = 1">
<script>window.__xss = 2</script>
<a href="javascript:window.__xss = 3">raw</a>

Veja [x](javascript:window.__xss=4) e [y](JAVASCRIPT:alert(1)) e [z](data:text/html,<b>oi</b>).

A página [Padrões de mensageria](https://acme.atlassian.net/wiki/x) explica.

![rastreio](https://rastreio.example.com/pixel.png)
"""


def test_the_answer_shows_formatted_markdown_and_nothing_from_the_text_runs(
    pagina: Page, endereco, fake, atlassian
):
    preparar(pagina, endereco, fake, atlassian)
    criar(pagina, endereco, "agentes", agente())
    roteirizar(fake, texto(RESPOSTA_EM_MARKDOWN))
    alertas: list[str] = []
    pagina.on("dialog", lambda d: (alertas.append(d.message), d.dismiss()))
    de_fora: list[str] = []
    pagina.on("request", lambda r: de_fora.append(r.url) if "example.com" in r.url else None)

    pagina.goto(f"{endereco}/#conversa")
    pagina.get_by_label("Mensagem para Curador de cards").fill("O PSR-482 atende os mandates?")
    pagina.get_by_role("button", name="Enviar").click()

    resposta = pagina.locator(".msg[data-estado=resposta]")
    expect(resposta.locator("strong", has_text="MAN-01")).to_be_visible()
    expect(resposta.get_by_role("heading", name="Parecer")).to_be_visible()
    expect(resposta.locator("li")).to_have_count(2)
    expect(resposta.locator("code", has_text="pagamentos.eventos")).to_be_visible()
    expect(resposta.get_by_role("table")).to_contain_text("MAN-01")
    expect(resposta.locator("pre")).to_contain_text("retry: 3")

    # O HTML do texto aparece como texto, e nenhum esquema perigoso vira link.
    expect(resposta).to_contain_text('<img src=x onerror="window.__xss = 1">')
    expect(resposta).to_contain_text("<script>window.__xss = 2</script>")
    expect(resposta.locator("img")).to_have_count(0)
    expect(resposta.locator("script")).to_have_count(0)
    expect(resposta.locator("a[href^='javascript' i], a[href^='data' i]")).to_have_count(0)
    for rotulo in ("x", "y", "z"):
        expect(resposta.get_by_role("link", name=rotulo, exact=True)).to_have_count(0)
        resposta.get_by_text(rotulo, exact=True).click()
    expect(resposta).to_contain_text("[imagem: rastreio]")

    externo = resposta.get_by_role("link", name="Padrões de mensageria")
    expect(externo).to_have_attribute("href", "https://acme.atlassian.net/wiki/x")
    expect(externo).to_have_attribute("target", "_blank")
    expect(externo).to_have_attribute("rel", "noopener noreferrer")

    assert pagina.evaluate("window.__xss") is None
    assert alertas == []
    assert de_fora == []
    capturar(pagina, "markdown-na-conversa.png")
