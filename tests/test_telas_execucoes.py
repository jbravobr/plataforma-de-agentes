"""Workflows e execuções no navegador: o arquiteto monta o workflow a partir do modelo pronto,
dispara sobre um card, acompanha as fases rodando e vê o fim, com o portão que marcou, os
registros e os artefatos.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina. O gateway é o
falso, no formato OpenAI, que chama as ferramentas; a Atlassian é a falsa. Com U5_CAPTURAS no
ambiente, os testes gravam as telas nessa pasta."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from apoio_conversa import (
    EMAIL,
    MANDATE,
    MAPA,
    SEM_ACHADOS,
    SITE,
    agente,
    card,
    chamadas,
    roteirizar,
    texto,
)
from casos_de_diagrama import FLUXO
from casos_de_documento import CURADORIA
from playwright.sync_api import Page, expect
from sqlalchemy import insert

from plataforma import execucoes
from plataforma.artefatos import Autor
from plataforma.banco import abrir
from plataforma.cadastros import AGENTES, WORKFLOWS, Agente, Cadastros, Workflow
from plataforma.conversas import Uso

CAPTURAS = os.environ.get("U5_CAPTURAS")


def capturar(tela: Page, nome: str):
    if CAPTURAS:
        Path(CAPTURAS).mkdir(parents=True, exist_ok=True)
        tela.screenshot(path=str(Path(CAPTURAS) / nome), full_page=True)


def criar(tela: Page, endereco: str, rota: str, conteudo: dict) -> int:
    resposta = tela.request.post(f"{endereco}/api/{rota}", data={"conteudo": conteudo})
    assert resposta.ok, resposta.text()
    return resposta.json()["numero"]


def tres_agentes(tela: Page, endereco: str):
    criar(tela, endereco, "agentes", agente("Curador", artefatos=["curadoria"]))
    criar(tela, endereco, "agentes", agente("Redator", artefatos=["adr", "fluxo"]))
    criar(tela, endereco, "agentes", agente("Revisor", mandates=True))


def entrega(conteudo):
    return {**conteudo, "substitui": None}


def test_the_architect_builds_a_workflow_from_the_template_and_saves_it(pagina: Page, endereco):
    tres_agentes(pagina, endereco)
    pagina.goto(f"{endereco}/#workflows")

    pagina.get_by_role("link", name="Novo a partir do modelo").click()
    previa = pagina.get_by_label("Prévia do workflow")
    expect(previa).to_contain_text("1Curadoria")
    expect(previa.locator("> div")).to_have_count(3)
    expect(
        pagina.get_by_role("group", name="Fase 1", exact=True).get_by_label("Agente")
    ).to_have_value("1")
    expect(
        pagina.get_by_role("group", name="Fase 3", exact=True).get_by_label("Agente")
    ).to_have_value("3")
    pagina.get_by_role("button", name="Descer a fase 1").click()
    expect(previa.locator("> div").first).to_contain_text("Artefatos")
    pagina.get_by_role("button", name="Subir a fase 2").click()
    pagina.get_by_role("button", name="Adicionar fase").click()
    pagina.get_by_role("button", name="Criar workflow").click()

    quarta = pagina.get_by_role("group", name="Fase 4", exact=True)
    expect(quarta).to_contain_text("Escolha o agente desta fase.")
    expect(quarta).to_contain_text("Dê um nome à fase.")
    expect(quarta.get_by_label("Agente")).to_have_attribute("aria-invalid", "true")
    pagina.get_by_role("button", name="Remover a fase 4").click()
    pagina.get_by_role("button", name="Criar workflow").click()

    expect(pagina.get_by_text("Workflow Curadoria → Artefatos → Revisão salvo.")).to_be_visible()
    expect(pagina).to_have_url(f"{endereco}/#workflows")
    expect(pagina.locator(".lista")).to_contain_text(
        "1 Curadoria (portão) → 2 Artefatos → 3 Revisão (portão)"
    )
    salvo = pagina.request.get(f"{endereco}/api/workflows/1").json()["conteudo"]
    assert [f["agente"] for f in salvo["fases"]] == [1, 2, 3]
    assert [f["artefatos"] for f in salvo["fases"]] == [["curadoria"], ["adr", "fluxo"], []]


def test_the_architect_dispatches_follows_the_run_and_sees_what_the_agents_left(
    pagina: Page, endereco, fake, atlassian
):
    api = pagina.request
    modelo = {"modo": "gateway", "url": fake.url, "chave": "k", "formato": "openai"}
    assert api.put(f"{endereco}/api/configuracoes/modelo", data={**modelo, "modelos": MAPA}).ok
    atlassian.conta()
    conta = {"site": SITE, "email": EMAIL, "token": "token-atlassian"}
    assert api.put(f"{endereco}/api/configuracoes/atlassian", data=conta).ok
    atlassian.respostas["/rest/api/3/issue/PSR-482"] = (200, card())
    tres_agentes(pagina, endereco)
    fases = [
        {
            "nome": "Curadoria",
            "agente": 1,
            "instrucao": "Cure o card.",
            "artefatos": ["curadoria"],
            "portao": {"criterio": "O card tem critérios de aceite."},
        },
        {
            "nome": "Fluxo",
            "agente": 2,
            "instrucao": "Desenhe o fluxo.",
            "artefatos": ["fluxo"],
            "portao": None,
        },
    ]
    criar(pagina, endereco, "workflows", {"nome": "Rápido", "descricao": "Dois.", "fases": fases})
    for n in range(1, 13):
        criar(pagina, endereco, "mandates", {**MANDATE, "titulo": f"Regra {n}"})
    fake.atraso = 0.5
    roteirizar(
        fake,
        chamadas(
            ("entregar_curadoria", entrega(CURADORIA)),
            ("registrar", {"tipo": "suposicao", "texto": "Supus o pico de 1,2 milhão."}),
            ("registrar", {"tipo": "pergunta", "texto": "Quem opera a fila?"}),
            ("marcar_portao", {"veredito": "nao_atende", "motivo": "Faltam critérios."}),
        ),
        texto("Curadoria feita: faltam critérios."),
        chamadas(("entregar_diagrama_fluxo", entrega(FLUXO))),
        texto("Fluxo entregue."),
        SEM_ACHADOS,
    )
    pagina.goto(f"{endereco}/#workflows")

    pagina.get_by_role("button", name="Disparar Rápido").click()
    dialogo = pagina.get_by_role("dialog", name="Disparar workflow")
    expect(dialogo.get_by_label("Texto do card")).to_have_count(0)
    dialogo.get_by_label("Card do Jira").fill("psr-482")
    dialogo.get_by_label("Direcionamento").fill("Priorize o RabbitMQ que já temos.")
    dialogo.get_by_role("button", name="Disparar").click()

    expect(pagina).to_have_url(f"{endereco}/#execucao/1")
    expect(pagina.get_by_text("Execução #1 disparada sobre PSR-482.")).to_be_visible()
    curadoria = pagina.get_by_role("group", name="Fase 1: Curadoria")
    expect(curadoria).to_contain_text("Rodando agora")
    expect(pagina.get_by_text("Priorize o RabbitMQ que já temos.")).to_be_visible()
    capturar(pagina, "execucao-em-andamento.png")

    expect(pagina.locator(".cab")).to_contain_text("Aguardando você", timeout=30_000)
    expect(pagina.locator(".cab h1")).to_have_text("Conciliação fora da janela noturna")
    expect(pagina.locator(".cab")).to_contain_text("Marcada por um portão")
    expect(curadoria).to_contain_text("Não atende")
    expect(curadoria).to_contain_text("Faltam critérios.")
    expect(pagina.get_by_role("group", name="Fase 2: Fluxo")).to_contain_text("Concluída")
    expect(pagina.get_by_label("Suposições", exact=True)).to_contain_text(
        "Supus o pico de 1,2 milhão."
    )
    perguntas = pagina.get_by_label("Perguntas ao arquiteto")
    expect(perguntas).to_contain_text("P1")
    expect(perguntas).to_contain_text("Esperando você")
    expect(pagina.get_by_label("Diário da atividade")).to_contain_text(
        "Portão da fase Curadoria: Não atende. Faltam critérios. A execução fica marcada e segue."
    )
    expect(pagina.locator(".art")).to_have_count(2)
    expect(pagina.locator(".diag svg")).to_be_visible()
    expect(pagina.get_by_role("link", name=re.compile(r"-fluxo-v1\.png$"))).to_be_visible()
    expect(pagina.locator("#menu").get_by_label("1 aguardando você")).to_be_visible()
    capturar(pagina, "execucao-no-fim.png")
    arquivos = api.get(f"{endereco}/api/artefatos/2").json()["versoes"][0]["arquivos"]
    assert [a["pronto"] for a in arquivos if a["formato"] == "png"] == [True]

    pagina.get_by_role("link", name="Revisar agora (1 pergunta)").click()
    expect(pagina).to_have_url(f"{endereco}/#revisao/1")
    expect(pagina.get_by_role("heading", name="Fase 1 · Curadoria")).to_be_visible()
    pagina.set_viewport_size({"width": 390, "height": 844})
    veredito = pagina.locator("section", has=pagina.locator("#criticas")).get_by_text("Não atende")
    expect(veredito).to_be_visible()
    assert veredito.evaluate("el => el.scrollWidth <= el.clientWidth"), "o motivo cobre o veredito"
    expect(pagina.locator(".q").first).to_contain_text("Quem opera a fila?")


def test_without_atlassian_the_card_is_pasted_and_a_stop_shows_its_reason(pagina: Page, endereco):
    tres_agentes(pagina, endereco)
    fase = {"nome": "Curadoria", "agente": 1, "instrucao": "Cure.", "artefatos": [], "portao": None}
    criar(pagina, endereco, "workflows", {"nome": "Só cura", "descricao": "Um.", "fases": [fase]})
    pagina.goto(f"{endereco}/#execucoes")
    expect(pagina.get_by_text("Nenhuma execução ainda.")).to_be_visible()

    pagina.get_by_role("button", name="Disparar workflow").click()
    dialogo = pagina.get_by_role("dialog", name="Disparar workflow")
    dialogo.get_by_label("Card do Jira").fill("PSR 482")
    dialogo.get_by_label("Texto do card").fill("Conciliação fora da janela\nO lote atrasa.")
    dialogo.get_by_role("button", name="Disparar").click()
    expect(dialogo).to_contain_text("Use a chave do card, como PSR-482.")
    dialogo.get_by_label("Card do Jira").fill("PSR-482")
    dialogo.get_by_role("button", name="Disparar").click()

    alerta = pagina.get_by_role("alert")
    expect(alerta).to_contain_text("A execução parou")
    expect(alerta).to_contain_text("O modelo não está configurado.")
    expect(pagina.locator(".cab h1")).to_have_text("Conciliação fora da janela")
    expect(pagina.locator(".cab")).to_contain_text("card colado no disparo")
    expect(pagina.get_by_role("button", name="Disparar de novo")).to_be_visible()
    pagina.goto(f"{endereco}/#execucoes")
    pagina.get_by_role("button", name="Em andamento").click()
    expect(pagina.get_by_text("Nenhuma execução neste filtro.")).to_be_visible()
    pagina.get_by_role("button", name="Paradas").click()
    linha = pagina.locator("tbody tr")
    expect(linha).to_have_count(1)
    expect(linha).to_contain_text("Falhou")
    expect(linha).to_contain_text("Fase 1 de 1: Curadoria")


AGORA = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
COLADO = "Conciliação fora da janela noturna\nO lote passa da janela no fim do mês."


@pytest.fixture
def interrompida(tmp_path):
    """Antes de a plataforma subir: o banco com a execução 1 rodando a fase 2, como se a
    plataforma tivesse caído no meio dela. Ao subir, ela vira interrompida."""
    banco = abrir(tmp_path / "dados")
    cadastros = Cadastros(banco)
    fases = [
        {"nome": "Curadoria", "agente": 1, "instrucao": "Cure.", "artefatos": [], "portao": None},
        {"nome": "Fluxo", "agente": 2, "instrucao": "Desenhe.", "artefatos": [], "portao": None},
    ]
    with cadastros.sessao() as sessao:
        curador = sessao.criar(AGENTES, Agente.model_validate(agente("Curador")))
        redator = sessao.criar(AGENTES, Agente.model_validate(agente("Redator")))
        workflow = sessao.criar(WORKFLOWS, Workflow(nome="Rápido", descricao="Dois.", fases=fases))
    autores = [Autor(numero=a.numero, versao=1, nome=a.conteudo.nome) for a in (curador, redator)]
    ex = execucoes.nova(1, workflow, "PSR-482", "", "colado", AGORA)
    ex = execucoes.comecar(ex, AGORA)
    ex = execucoes.card_lido(ex, AGORA, "Conciliação fora da janela noturna", COLADO)
    ex = execucoes.comecar_fase(ex, AGORA, 0, autores[0])
    uso = Uso(tokens_entrada=10, tokens_saida=2, custo_usd=0.001)
    ex = execucoes.terminar_fase(ex, AGORA, 0, "Curadoria feita antes da queda.", uso)
    ex = execucoes.comecar_fase(ex, AGORA, 1, autores[1])
    with banco.begin() as c:
        c.execute(
            insert(execucoes.EXECUCOES).values(
                id=1, criada_em=AGORA, dados=ex.model_dump(mode="json", exclude={"marcada"})
            )
        )
    banco.dispose()


def test_the_architect_resumes_an_interrupted_execution_from_the_phase_that_stopped(
    interrompida, pagina: Page, endereco, fake
):
    api = pagina.request
    modelo = {"modo": "gateway", "url": fake.url, "chave": "k", "formato": "openai"}
    assert api.put(f"{endereco}/api/configuracoes/modelo", data={**modelo, "modelos": MAPA}).ok
    roteirizar(fake, texto("Fluxo desenhado depois da retomada."), SEM_ACHADOS)
    pagina.goto(f"{endereco}/#execucao/1")

    alerta = pagina.get_by_role("alert")
    expect(alerta).to_contain_text("A execução foi interrompida")
    expect(alerta).to_contain_text(execucoes.REINICIOU)
    expect(pagina.get_by_role("group", name="Fase 2: Fluxo")).to_contain_text("Interrompida")
    capturar(pagina, "execucao-interrompida.png")
    pagina.get_by_role("button", name="Retomar").click()

    expect(pagina.get_by_text("Execução #1 retomada.")).to_be_visible()
    expect(pagina.locator(".cab")).to_contain_text("Aguardando você", timeout=30_000)
    expect(pagina.get_by_role("group", name="Fase 1: Curadoria")).to_contain_text("Concluída")
    expect(pagina.get_by_role("group", name="Fase 2: Fluxo")).to_contain_text("Concluída")
    expect(pagina.get_by_label("Diário da atividade")).to_contain_text(
        "Retomou a execução na fase 2 de 2, Fluxo. As fases feitas ficam como estão."
    )
    capturar(pagina, "execucao-retomada.png")
    pedido, _confronto = fake.requests
    assert '"numero": 2' in pedido["body"]["messages"][-1]["content"]
    fim = api.get(f"{endereco}/api/execucoes/1").json()
    assert fim["passos"][0]["resumo"] == "Curadoria feita antes da queda."


def test_a_resume_that_is_impossible_shows_why_and_the_execution_stays_interrupted(
    interrompida, pagina: Page, endereco
):
    api = pagina.request
    assert api.delete(f"{endereco}/api/workflows/1").ok
    assert api.delete(f"{endereco}/api/agentes/2").ok
    pagina.goto(f"{endereco}/#execucao/1")

    pagina.get_by_role("button", name="Retomar").click()

    expect(pagina.get_by_role("alert")).to_contain_text(
        "Não dá para retomar: o agente 2 da fase 2, Fluxo, foi excluído. Dispare o workflow de "
        "novo com outro agente nessa fase."
    )
    expect(pagina.locator(".cab")).to_contain_text("Interrompida")
    assert api.get(f"{endereco}/api/execucoes/1").json()["estado"] == "interrompida"
