"""Grava o vídeo da plataforma de agentes: a aplicação real, dirigida no Edge, no ritmo da narração.

Antes, suba a ponte do Claude Code (com a saída em data/video/ponte.log) e o servidor.py. Este script percorre a
interface como uma pessoa, uma cena por id do roteiro.yaml. O modelo responde durante a gravação.

A gravação sai em blocos. `--ate` para depois de uma cena, e `--desde` continua a mesma gravação a partir de outra: o
servidor guarda o estado, e o intervalo entre os blocos some do vídeo. Assim a narração dos resultados é escrita
depois de ler o que o modelo fez, e uma cena que falhou é gravada de novo sem repetir as chamadas anteriores.

Uso: uv run --with pyyaml python scripts/video/gravar.py [--desde CENA] [--ate CENA] [--sem-ritmo]

Saída em data/video/gravacao/: quadros/, linha.json, custo.json, navegador.json (o tema escolhido) e baixados/.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from contextlib import suppress
from pathlib import Path

import yaml
from playwright.sync_api import Locator, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from linha import Acelerado, Linha, Marca
from nucleo import (
    ALTURA,
    CENAS,
    LARGURA,
    Ator,
    Gravador,
    Ritmo,
    ancoras_sem_frase,
    cena,
)

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
DATA = RAIZ / "data" / "video"
BASE = "http://127.0.0.1:8000"
VISTA = "http://127.0.0.1:8012"
PONTE = "http://127.0.0.1:8765"
SITE = "https://horizonte-seguros.atlassian.net"
PRAZO_S = 40 * 60

MANDATES = [
    (
        "Integração entre domínios por eventos",
        "Integração",
        "Domínios diferentes trocam fatos por eventos no RabbitMQ corporativo. Chamada síncrona entre domínios só "
        "para consulta, com tempo limite e um caminho alternativo.",
    ),
    (
        "Dado pessoal com prazo e finalidade",
        "Dados",
        "Todo dado pessoal, inclusive imagem, tem finalidade declarada, acesso registrado e data de exclusão. "
        "Nenhum evento leva documento, rosto ou placa: leva só a referência.",
    ),
    (
        "Consumidor idempotente e fila de erros",
        "Resiliência",
        "Todo consumidor trata a mesma mensagem duas vezes sem repetir o efeito. Toda fila tem fila de erros, alerta "
        "e um jeito documentado de reprocessar.",
    ),
    (
        "Decisão automática explicável",
        "Observabilidade",
        "Toda decisão automática sobre o cliente guarda a regra, os dados de entrada, a versão e o resultado, e pode "
        "ser revista por uma pessoa.",
    ),
]
SKILL = (
    "Pedidos de seguro auto",
    "Use quando o card tratar de apólice, endosso ou sinistro de automóvel.",
    "Confira sempre:\n"
    "- quem é afetado: segurado, corretor, terceiro, analista;\n"
    "- a vigência da apólice na data do evento;\n"
    "- se a mudança altera o prêmio ou a cobertura e quem aceita o risco;\n"
    "- os limites de valor que separam o automático do analista;\n"
    "- os prazos da Susep e a guarda de dados pessoais.\n"
    "O que faltar no card vira pergunta, e não suposição, quando muda a regra de negócio.",
)
ESTILO = (
    " Escreva em português do Brasil, com frases curtas e termos do negócio. Não invente número: se o card ou as "
    "fontes não trazem, pergunte."
)
AGENTES = [
    {
        "nome": "Curador de cards",
        "descricao": "Diz se um card está pronto para virar solução e o que falta nele.",
        "instrucoes": "Você avalia se um card está pronto para virar solução. Leia o card inteiro e os comentários. "
        "Verifique o objetivo, os critérios de aceite, o volume e as regras de negócio. Registre no máximo quatro "
        "perguntas, as que mais mudam a solução." + ESTILO,
        "artefatos": ["Relatório de curadoria"],
    },
    {
        "nome": "Arquiteto de soluções",
        "descricao": "Propõe a solução e entrega o ADR e o diagrama de fluxo.",
        "instrucoes": "Você propõe a solução mais simples que atende o card. Leia os mandates e o catálogo de sistemas "
        "no Confluence. Explique cada decisão e o que foi descartado. No diagrama, mostre o caminho principal e o "
        "caminho de falha. Registre no máximo duas perguntas e três suposições." + ESTILO,
        "artefatos": ["ADR", "Diagrama de fluxo"],
    },
    {
        "nome": "Revisor de mandates",
        "descricao": "Confere os artefatos contra os mandates e dá o veredito.",
        "instrucoes": "Você confere o ADR e o diagrama contra cada mandate que se aplica. Registre como crítica só o "
        "que não atende, com o código do mandate e a correção esperada." + ESTILO,
        "artefatos": [],
    },
]
PERGUNTA = "O SEG-1042 está pronto para entrar na próxima sprint? Responda em poucas linhas."

DIRECIONAMENTO = "Use o RabbitMQ que já temos e, se der, um serviço só. O pacote de Sinistros não muda: só recebe aberturas pela fila. Siga as alçadas da regulação, que estão no Confluence."


class Tour:
    def __init__(self, ctx, ctx_cel, g: Gravador, narracao: dict, saida: Path):
        self.g = g
        self.p = ctx.new_page()
        self.a = Ator(self.p)
        self.cel = ctx_cel.new_page()
        self.narracao = {c["id"]: c for c in narracao["cenas"]}
        self.baixados = saida / "baixados"
        self.baixados.mkdir(parents=True, exist_ok=True)

    # --- navegação ---

    def ir(self, rota: str) -> None:
        self.p.goto(f"{BASE}/#{rota}")
        self.p.wait_for_load_state("networkidle")
        self.a.reposicionar()
        self.a.esperar(0.5)

    def abrir(self, url: str) -> None:
        self.p.goto(url)
        self.p.wait_for_load_state("networkidle")
        self.a.reposicionar()
        self.a.esperar(0.5)

    def menu(self, rota: str) -> None:
        self.a.clicar(self.p.locator(f"a[href='#{rota}']:visible").last, 0.2)
        self.a.sem_foco()
        self.p.wait_for_load_state("networkidle")
        self.a.esperar(0.5)

    def botao(self, nome: str, dentro: Locator | None = None, exato: bool = True) -> Locator:
        return (dentro or self.p).get_by_role("button", name=nome, exact=exato)

    def escrever(self, id_: str, texto: str, rapido: bool = False) -> None:
        self.a.digitar(self.p.locator(f"[id='{id_}']"), texto, 4 if rapido else 18)

    def trecho(self, texto: str) -> Locator:
        """O menor parágrafo, item ou título da tela com este texto."""
        return self.p.locator("main").locator("p, li, h3").filter(has_text=texto).last

    def ver(self, alvo: Locator, pausa: float = 1.5) -> None:
        """Realça o alvo inteiro, com o topo dele à vista."""
        self.a.sem_foco()
        alvo.first.evaluate(
            """el => { const r = el.getBoundingClientRect();
                       const y = r.height > innerHeight - 260 ? r.top - 130 : r.top - (innerHeight - r.height) / 2;
                       window.scrollBy({top: y, behavior: 'smooth'}); }"""
        )
        self.a.assentar()
        self.a.focar(alvo)
        self.a.esperar(pausa)

    # --- o que o modelo faz ---

    def execucao(self, id_: int) -> dict:
        return self.p.request.get(f"{BASE}/api/execucoes/{id_}").json()

    def esperar_execucao(self, id_: int) -> None:
        """Acompanha a execução até o fim, com a espera acelerada; a tela desce até o diário e volta."""
        fim = time.time() + PRAZO_S
        fase = -1
        with self.g.acelerar():
            while (x := self.execucao(id_))["estado"] in ("na_fila", "em_andamento"):
                if time.time() > fim:
                    raise RuntimeError(f"a execução {id_} não terminou no prazo")
                rodando = next(
                    (i for i, f in enumerate(x["passos"]) if f["estado"] == "rodando"), fase
                )
                if rodando != fase:
                    fase = rodando
                    print(f"    fase {fase + 1}")
                self.p.wait_for_timeout(1000)
                diario = self.p.locator(".diario li").last
                if diario.count():
                    diario.evaluate(
                        "el => el.scrollIntoView({block: 'center', behavior: 'smooth'})"
                    )
        print(f"    execução {id_}: {x['estado']} {x.get('motivo') or ''}")
        self.a.topo()

    def rodar(self, ids: list[str], anterior: float | None, inicio: str) -> None:
        self.p.goto(inicio)
        self.p.wait_for_load_state("networkidle")
        self.g.ligar(self.p, "tela")
        self.a.reposicionar()
        self.a.esperar(1.0)
        if anterior is not None:
            self.g.linha.acelerados.append(Acelerado(anterior, time.time(), corte=True))
        for id_ in ids:
            narr = self.narracao[id_]
            print(f"[{time.strftime('%H:%M:%S')}] cena {id_} ({narr['duracao']:.1f} s de fala)")
            marca = Marca(id_, time.time())
            self.g.linha.cenas.append(marca)
            ritmo = Ritmo(self.g, lambda: self.cel if self.g._fonte == "celular" else self.p, narr)
            CENAS[id_](self, ritmo)
            ritmo.fim()
            marca.fim = time.time()
            marca.inicio_das_frases = [round(t, 3) for t in ritmo.inicio_das_frases]
            (self.g.saida / "url.txt").write_text(self.p.url, encoding="utf-8")
            self.g.salvar()
        self.g.desligar()
        self.g.salvar()


# --- bloco 1: montar a plataforma ---------------------------------------------------------------


@cena("abertura")
def _abertura(t: Tour, r: Ritmo) -> None:
    t.a.apontar(t.p.locator("a.marca:visible"), 1.5)
    r.sincronizar("Nesta sessão")
    t.a.focar(t.p.locator("main"))
    r.sincronizar("O modelo de linguagem")
    t.a.apontar(t.p.locator("a[href='#configuracoes-modelo']:visible"), 1.2)
    r.sincronizar("O Jira")
    t.a.apontar(t.p.locator("a[href='#configuracoes-atlassian']:visible"), 1.2)


@cena("temas")
def _temas(t: Tour, r: Ritmo) -> None:
    grupo = t.p.get_by_role("radiogroup", name="Tema")
    r.sincronizar("No pé do menu")
    t.a.apontar(grupo, 0.5)
    r.sincronizar("Este é o escuro")
    t.a.clicar(grupo.get_by_text("Escuro"), 0.3)
    t.a.sem_foco()
    r.sincronizar("Este é o claro")
    t.a.clicar(grupo.get_by_text("Claro"), 0.3)
    t.a.sem_foco()


@cena("modelo")
def _modelo(t: Tour, r: Ritmo) -> None:
    t.menu("configuracoes-modelo")
    opcoes = t.p.get_by_role("radiogroup", name="Acesso ao modelo")
    r.sincronizar("Há duas opções")
    t.ver(opcoes, 1.0)
    r.sincronizar("Rafael escolhe")
    t.a.clicar(opcoes.get_by_text("Claude Code (headless)"), 0.4)
    r.sincronizar("Ele informa")
    t.escrever("url_da_ponte", PONTE)
    token = re.search(r"Token: (\S+)", (DATA / "ponte.log").read_text(encoding="utf-8"))[1]
    t.escrever("token", token, rapido=True)
    r.sincronizar("Agora ele salva")
    t.a.clicar(t.botao("Salvar"), 1.0)
    t.a.clicar(t.botao("Testar conexão"), 0.2)
    with t.g.acelerar():
        t.p.locator("[data-estado]").wait_for(timeout=120_000)
    r.sincronizar("O teste faz")
    t.ver(t.p.locator("[data-estado]"), 2.0)
    assert t.p.locator("[data-estado=ok]").count(), t.p.locator("[data-estado]").inner_text()


@cena("atlassian")
def _atlassian(t: Tour, r: Ritmo) -> None:
    t.menu("configuracoes-atlassian")
    t.escrever("site", SITE)
    t.escrever("email", "rafael.nunes@horizonte.example")
    t.escrever("token", "token-simulado", rapido=True)
    t.a.clicar(t.botao("Salvar"), 1.0)
    r.sincronizar("Nesta gravação")
    t.a.clicar(t.botao("Testar conexão"), 0.2)
    t.p.locator("[data-estado]").wait_for(timeout=60_000)
    t.ver(t.p.locator("[data-estado]"), 1.5)
    assert t.p.locator("[data-estado=ok]").count(), t.p.locator("[data-estado]").inner_text()


def criar_mandate(t: Tour, mandate: tuple[str, str, str], rapido: bool) -> None:
    titulo, categoria, texto = mandate
    t.escrever("titulo", titulo, rapido)
    t.a.selecionar(t.p.locator("#categoria"), categoria)
    t.escrever("texto", texto, rapido)
    t.a.clicar(t.p.locator("form button[type=submit]"), 0.1)
    t.a.sem_foco()
    t.a.esperar(0.7)
    t.p.locator(".lista, main").get_by_text(titulo).first.wait_for()


@cena("mandates")
def _mandates(t: Tour, r: Ritmo) -> None:
    t.menu("mandates")
    t.a.clicar(t.botao("Criar o primeiro mandate"), 0.4)
    r.sincronizar("O primeiro diz")
    criar_mandate(t, MANDATES[0], rapido=False)
    r.sincronizar("Rafael cadastra")
    with t.g.acelerar():
        for mandate in MANDATES[1:]:
            t.a.clicar(t.botao("Novo mandate"), 0.3)
            criar_mandate(t, mandate, rapido=True)
    r.sincronizar("Os agentes vão ler")
    t.a.topo()
    t.a.esperar(1.0)


@cena("skill")
def _skill(t: Tour, r: Ritmo) -> None:
    t.menu("skills")
    t.a.clicar(t.botao("Nova skill"), 0.5)
    nome, descricao, instrucoes = SKILL
    t.escrever("nome", nome)
    t.escrever("descricao", descricao)
    r.sincronizar("Esta reúne")
    t.escrever("instrucoes", instrucoes, rapido=True)
    t.a.focar(t.p.locator("[id='instrucoes']"))
    r.sincronizar("O agente lê")
    t.a.clicar(t.p.locator("dialog button[type=submit], .dlg button[type=submit]"), 0.8)
    t.a.sem_foco()
    t.a.esperar(1.0)


def criar_agente(t: Tour, agente: dict, rapido: bool) -> None:
    t.a.clicar(t.p.get_by_role("link", name="Novo agente"), 0.4)
    t.p.locator("#nome").wait_for()
    t.escrever("nome", agente["nome"], rapido)
    t.escrever("descricao", agente["descricao"], rapido)
    t.escrever("instrucoes", agente["instrucoes"], rapido=True)
    t.a.clicar(t.p.get_by_role("switch", name="Confluence"), 0.5)
    espacos = t.p.get_by_role("group", name="Espaços do Confluence")
    t.a.clicar(espacos.get_by_role("checkbox").first, 0.3)
    for artefato in agente["artefatos"]:
        grupo = t.p.get_by_role("group", name="Artefatos")
        t.a.clicar(grupo.get_by_role("checkbox", name=artefato, exact=True), 0.3)
    t.a.clicar(t.p.get_by_role("radiogroup", name="Nível do modelo").get_by_text("Forte"), 0.5)
    t.a.clicar(t.botao("Criar agente"), 0.1)
    t.a.sem_foco()
    t.a.esperar(0.7)
    t.p.get_by_role("heading", name=agente["nome"]).wait_for()


@cena("agentes")
def _agentes(t: Tour, r: Ritmo) -> None:
    t.menu("agentes")
    r.sincronizar("O primeiro é")
    criar_agente(t, AGENTES[0], rapido=False)
    r.sincronizar("Depois vêm")
    with t.g.acelerar():
        for agente in AGENTES[1:]:
            criar_agente(t, agente, rapido=True)
    t.ver(t.p.locator(".lista"), 2.0)


@cena("workflow")
def _workflow(t: Tour, r: Ritmo) -> None:
    t.menu("workflows")
    t.a.clicar(t.p.get_by_role("link", name="Usar este modelo"), 0.5)
    trilho = t.p.get_by_role("group", name="Prévia do workflow")
    r.sincronizar("São três fases")
    t.ver(trilho, 1.5)
    r.sincronizar("A plataforma já sugere")
    for n in (1, 2, 3):
        t.a.apontar(t.p.get_by_role("group", name=f"Fase {n}", exact=True).locator("select"), 0.8)
    r.sincronizar("A primeira e a última")
    t.a.topo()
    t.a.apontar(trilho.locator(".losango").first, 1.0)
    r.sincronizar("O portão dá")
    t.a.focar(trilho)
    t.a.esperar(2.0)
    t.a.clicar(t.botao("Criar workflow"), 0.1)
    t.a.sem_foco()
    t.a.esperar(1.0)


# --- bloco 1: o card incompleto -------------------------------------------------------------------


@cena("card-incompleto")
def _card_incompleto(t: Tour, r: Ritmo) -> None:
    t.abrir(f"{VISTA}/browse/SEG-1042")
    r.sincronizar("A área quer")
    t.a.apontar(t.p.locator("h1"), 1.0)
    r.sincronizar("Mas o card não diz")
    t.ver(t.p.locator("#descricao"), 1.0)
    r.sincronizar("Um colega")
    t.ver(t.p.locator("#comentarios"), 1.0)


@cena("conversa")
def _conversa(t: Tour, r: Ritmo) -> None:
    t.ir("agentes")
    t.a.clicar(t.p.get_by_role("link", name="Conversar com Curador de cards"), 0.5)
    r.sincronizar("Rafael pergunta")
    t.escrever("mensagem", PERGUNTA)
    t.a.clicar(t.botao("Enviar"), 0.5)
    t.a.sem_foco()
    with t.g.acelerar():
        t.p.wait_for_url(re.compile(r"#conversa/\d+"), timeout=60_000)
        id_ = t.p.url.rsplit("/", 1)[1]
        fim = time.time() + 600
        while True:
            c = t.p.request.get(f"{BASE}/api/conversas/{id_}").json()
            if c["mensagens"][-1]["tipo"] != "pensando":
                break
            if time.time() > fim:
                raise RuntimeError("a conversa não terminou")
            t.p.wait_for_timeout(700)
        t.p.wait_for_timeout(1500)
    r.sincronizar("O Curador lê")
    t.ver(t.p.locator(".quem", has_text="Curador de cards").last.locator("xpath=.."), 6.0)


def disparar(t: Tour, card: str, direcionamento: str) -> None:
    t.menu("inicio")
    t.a.clicar(t.botao("Disparar workflow"), 0.6)
    if t.p.locator("#workflow").count():
        t.a.apontar(t.p.locator("#workflow"), 0.4)
    t.escrever("card", card)
    if direcionamento:
        t.escrever("direcionamento", direcionamento)
    t.a.clicar(t.botao("Disparar", t.p.locator(".dlg")), 0.8)
    t.a.sem_foco()


def abrir_execucao(t: Tour, id_: int) -> None:
    if not t.p.url.endswith(f"#execucao/{id_}"):
        t.ir(f"execucao/{id_}")


@cena("disparo-incompleto")
def _disparo_incompleto(t: Tour, r: Ritmo) -> None:
    t.ir("inicio")
    disparar(t, "SEG-1042", "")
    abrir_execucao(t, 1)
    r.sincronizar("As três fases")
    t.a.focar(t.p.locator(".trilho"))
    t.a.esperar(2.5)
    r.sincronizar("O diário mostra")
    t.a.sem_foco()
    t.esperar_execucao(1)


# --- bloco 2: o resultado do card incompleto e o disparo do completo -----------------------------


@cena("resultado-incompleto")
def _resultado_incompleto(t: Tour, r: Ritmo) -> None:
    abrir_execucao(t, 1)
    trilho = t.p.locator(".trilho")
    t.a.focar(trilho)
    r.sincronizar("O portão da curadoria")
    t.ver(t.p.get_by_role("group", name="Fase 1: Curadoria"), 2.0)
    r.sincronizar("O losango vermelho")
    t.a.apontar(trilho.locator(".losango").first, 1.0)
    r.sincronizar("As outras fases")
    t.ver(trilho, 1.0)
    r.sincronizar("O Curador quer saber")
    t.ver(t.trecho("Quais tipos de endosso entram nesta entrega"), 2.5)
    t.ver(t.trecho("O que o corretor pode concluir"), 1.5)
    r.sincronizar("O Arquiteto também")
    t.ver(t.trecho("pode não reduzir a demora"), 2.0)


@cena("relatorio-incompleto")
def _relatorio_incompleto(t: Tour, r: Ritmo) -> None:
    t.ir("revisao/1")
    t.a.clicar(t.p.get_by_role("tab", name="Relatório de curadoria"), 0.8)
    painel = t.p.get_by_role("tabpanel", name="Relatório de curadoria")
    t.ver(painel.locator("ul").first, 3.0)
    r.sincronizar("O Arquiteto até")
    t.a.clicar(t.p.get_by_role("tab", name="ADR"), 0.8)
    t.ver(t.p.get_by_role("tabpanel", name="ADR").locator("h3").first, 2.0)


@cena("revisao-incompleto")
def _revisao_incompleto(t: Tour, r: Ritmo) -> None:
    t.a.topo()
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.apontar(partes.get_by_role("button").first, 1.0)
    r.sincronizar("Na primeira")
    pergunta = t.p.locator(".q", has=t.p.locator("[id='resposta-P1']"))
    t.ver(pergunta, 1.0)
    t.a.clicar(t.botao("Não sei", pergunta), 0.1)
    t.a.sem_foco()
    pergunta.get_by_text("Você não sabe").wait_for()
    t.ver(pergunta, 1.5)
    r.sincronizar("A entrega só")
    t.a.clicar(partes.get_by_role("button", name="Entrega"), 0.6)
    t.ver(t.p.locator("#entrega ~ .vazio").first, 2.0)
    r.sincronizar("Ele para aqui")
    t.a.topo()


@cena("card-completo")
def _card_completo(t: Tour, r: Ritmo) -> None:
    t.abrir(f"{VISTA}/browse/SEG-1057")
    t.a.apontar(t.p.locator("h1"), 1.0)
    r.sincronizar("Hoje o aviso")
    t.ver(t.p.locator("#descricao p").first, 1.0)
    listas = t.p.locator("#descricao ul")
    r.sincronizar("Ele traz")
    t.ver(listas.nth(1), 1.5)
    r.sincronizar("Traz critérios")
    t.ver(listas.nth(2), 1.5)
    t.ver(listas.nth(3), 1.5)
    t.ver(listas.nth(4), 1.0)
    t.ver(listas.nth(5), 1.0)


@cena("disparo-completo")
def _disparo_completo(t: Tour, r: Ritmo) -> None:
    t.ir("inicio")
    disparar(t, "SEG-1057", DIRECIONAMENTO)
    abrir_execucao(t, 2)
    r.sincronizar("Os mesmos três")
    t.a.focar(t.p.locator(".trilho"))
    t.a.esperar(2.0)
    r.sincronizar("O Arquiteto consulta")
    t.a.sem_foco()
    t.esperar_execucao(2)


# --- bloco 3: a revisão do card completo --------------------------------------------------------

RESPOSTAS = {
    "D1": "Vale a página de alçadas: R$ 8.000 exatos vai para o analista. O card será corrigido para “abaixo de R$ 8.000”.",
    "P1": "Vai para o analista, como diz a página de alçadas.",
    "P2": "Sim. Terceiro envolvido ou índice de fraude de 40 ou mais leva ao analista em qualquer valor. A página só trata do valor.",
    "P3": "O segurado escolhe a faixa de dano, com fotos de exemplo. A vistoria confirma o valor depois; a partir de R$ 8.000, o aviso volta para o analista.",
    "P4": "O serviço novo gera o número, de uma faixa que o time Regulação reservou. O andamento vem do evento sinistro.andamento.v1, que Sinistros já publica no RabbitMQ.",
    "P5": "O analista usa a tela do sistema Regulação, que lê a fila analise.pedido.v1. A vistoria é a Vistoria Digital, de outro domínio, pela fila vistoria.pedido.v1. As duas filas já existem.",
    "P6": "Dias úteis, das 8h às 18h. O aviso de sábado às 23h vence na segunda-feira, às 12h. O segurado vê essa data e hora.",
    "P7": "Sim, vai para o analista, como diz o card, em qualquer valor.",
    "P8": "Não nesta entrega. O corretor continua sendo avisado pela central.",
    "C2": "O aviso fica gravado no banco do serviço, e o reprocessamento parte dele, nunca da fila de erros.",
    "C3": "Entram como critérios de aceite: toda decisão automática guarda regra, dados e versão; todo acesso às fotos fica registrado; as fotos são apagadas no prazo. O card será corrigido.",
    "C4": "Aceito a exceção: com Apólices parado, o segurado recebe o protocolo em 10 segundos, e o número depois da conferência.",
    "C5": "Gravar a regra, os dados consultados, a versão e o resultado de toda recusa por vigência. O segurado pede a revisão pela central, e o analista revê.",
    "C6": "O segurado pede a revisão pela central, e o analista decide em até um dia útil. A revisão fica gravada com autor, data e motivo, também nos avisos que foram para a vistoria.",
    "C7": "Avisos e fotos: 5 anos após o encerramento do sinistro. Avisos recusados: 1 ano. Avisos não concluídos: 7 dias. Uma rotina diária apaga.",
    "C8": "Finalidade das fotos: regular o sinistro e evitar fraude. O acesso fica registrado no banco do serviço. Ao Antifraude vão só o número do aviso, o código da apólice, a data, a hora e a faixa de dano.",
    "C9": "A mensagem leva o número do sinistro, o código da apólice, a data e a hora do evento e do aviso, a faixa de dano e a referência das fotos. Regulação confirmou que não exige placa nem documento.",
    "C10": "Regulação confirmou, com teste, que o pacote ignora a abertura repetida com o mesmo número.",
    "C11": "O alerta vai para o plantão do time Sinistros. O líder do time autoriza, o serviço republica a partir do banco, e o time confere em Sinistros que há um só sinistro para o número.",
    "C12": "Limite de 2 segundos para Apólices. Somado aos 3 segundos do Antifraude e a 1 da gravação, cabe nos 10 segundos.",
    "C13": "Desenhar as duas entregas: vistoria.pedido.v1 para a Vistoria Digital e analise.pedido.v1 para o analista, as duas pelo RabbitMQ e com fila de erros.",
    "C14": "Uma rotina, a cada minuto, retoma o aviso gravado sem decisão. Nesse intervalo, o reenvio devolve o protocolo.",
    "C15": "A data e a hora do aviso vão na mensagem de abertura. Regulação confirmou que o prazo de 30 dias conta por elas.",
    "C16": "As faltas estão tratadas nas respostas de C5 a C13. O ADR e o diagrama precisam mostrar cada uma.",
    "P9": "Vale o catálogo: o time Regulação. O plantão dele recebe o alerta, e o líder dele autoriza e confere. Onde escrevi time Sinistros, leia time Regulação.",
    "P10": "As duas respostas voltam por eventos que já existem no RabbitMQ: vistoria.resultado.v1, com o valor confirmado, e analise.resultado.v1, com a decisão do analista. O serviço lê os dois e, a partir de R$ 8.000, envia o aviso para analise.pedido.v1.",
    "C17": "Nesse caso, as 4 horas úteis contam de quando o valor confirmado chega ao serviço.",
    "C18": "O prazo é o mesmo da triagem: um dia útil. Se a recusa for desfeita, o serviço retoma o aviso, com a data e a hora originais.",
    "C19": "O serviço tem fila própria, ligada ao evento, com fila de erros. Regulação confirmou.",
    "C20": "Depois desta versão do ADR, peço o ajuste do diagrama com todos esses pontos.",
    "P11": "A central registra o pedido no Aviso de Sinistro, pelo protocolo. O serviço envia o pedido para analise.pedido.v1, também quando é uma recusa, e a decisão volta por analise.resultado.v1.",
    "P12": "O time Canais Digitais, dono do aplicativo. O plantão dele recebe os alertas das filas que o serviço lê. Os detalhes que restarem ficam como pendência no ADR, para o refinamento com os times, sem nova pergunta.",
    "C21": "Cada pedido leva um identificador próprio. Regulação confirmou que separa por ele a repetição do pedido novo.",
    "C22": "Um dia útil são 10 horas úteis, das 8h às 18h, a partir do registro do pedido. O de sexta-feira às 17h vence na segunda-feira às 17h.",
    "C23": "[Não muda nada] O ADR já traz este ponto como pendência, para o refinamento com Regulação e Vistoria Digital.",
    "D2": "Valem o ADR e o diagrama: falta a faixa, o aplicativo pede que o segurado complete o aviso. A S7 só vale para o aviso novo.",
    "D3": "O líder do time Regulação autoriza e confere, como diz a P9.",
    "D4": "[Não há choque] A curadoria fica como registro do que se supunha. Vale a correção da S4: 5 anos a partir do encerramento.",
    "D5": "O ajuste do diagrama está concluído. Tire essa pendência do ADR. Os detalhes que restarem ficam como pendência, sem nova pergunta.",
}
CORRECAO = "Os 5 anos contam a partir do encerramento do sinistro, e não da data do aviso."
CRITICA_CENTRAL = "C5"
SUPOSICAO_CORRIGIDA = "S4"
AJUSTE_FLUXO = (
    "Siga a versão atual do ADR: mostre o registro da recusa por vigência, a revisão pelo analista e as filas de "
    "análise, vistoria, resultado e andamento. Mantenha o diagrama legível."
)


@cena("resultado-completo")
def _resultado_completo(t: Tour, r: Ritmo) -> None:
    abrir_execucao(t, 2)
    trilho = t.p.locator(".trilho")
    r.sincronizar("O portão da curadoria")
    t.ver(t.p.get_by_role("group", name="Fase 1: Curadoria"), 2.5)
    r.sincronizar("Mas o último")
    t.ver(t.p.get_by_role("group", name="Fase 3: Revisão"), 1.0)
    t.a.apontar(trilho.locator(".losango").last, 1.5)
    r.sincronizar("Uma delas")
    t.ver(t.trecho("a recusa por falta de vigência também é decisão automática"), 3.0)
    r.sincronizar("O sistema de apólices")
    t.ver(t.trecho("Apólices para aos domingos, das 2h às 4h"), 3.0)


def vista(t: Tour, id_: int = 2) -> dict:
    return t.p.request.get(f"{BASE}/api/execucoes/{id_}/revisao").json()


def abertas(v: dict, tipo: str) -> list[str]:
    """Os itens que ainda esperam o arquiteto: sem resposta ou com "não sei"."""
    return [
        x["codigo"]
        for x in v[tipo]
        if (x["resposta"] or {"tipo": "nao_sei"})["tipo"] == "nao_sei" and x.get("aberta", True)
    ]


def item(t: Tour, codigo: str) -> Locator:
    return t.p.locator(".q").filter(has=t.p.get_by_text(codigo, exact=True)).first


def decidir(t: Tour, codigo: str, rapido: bool) -> None:
    """Responde o item. Com o botão no começo, "[Não muda nada] motivo", usa o botão."""
    texto, botao = RESPOSTAS[codigo], "Registrar resposta"
    if m := re.match(r"\[(.+?)\] (.+)", texto):
        botao, texto = m[1], m[2]
    t.escrever(f"resposta-{codigo}", texto, rapido)
    t.a.clicar(t.botao(botao, item(t, codigo)), 0.1)
    t.a.sem_foco()
    item(t, codigo).locator(".resp").wait_for()
    t.a.esperar(0.4)


@cena("choque")
def _choque(t: Tour, r: Ritmo) -> None:
    t.ir("revisao/2")
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.apontar(partes.get_by_role("button").first, 0.8)
    r.sincronizar("O card diz")
    d1 = item(t, "D1")
    t.ver(d1.locator("figure").nth(0), 1.5)
    r.sincronizar("A página de")
    t.ver(d1.locator("figure").nth(1), 1.5)
    r.sincronizar("Com oito mil")
    t.ver(d1, 2.5)
    r.sincronizar("Rafael decide")
    decidir(t, "D1", rapido=False)
    with t.g.acelerar():
        for codigo in abertas(vista(t), "divergencias"):
            decidir(t, codigo, rapido=True)


@cena("perguntas")
def _perguntas(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="pergunta"), 0.5)
    faltam = abertas(vista(t), "perguntas")
    r.sincronizar("Quem calcula")
    decidir(t, "P3", rapido=False)
    r.sincronizar("Quem gera")
    decidir(t, "P4", rapido=False)
    r.sincronizar("Ele responde")
    with t.g.acelerar():
        for codigo in faltam:
            if codigo not in ("P3", "P4"):
                decidir(t, codigo, rapido=True)
    r.sincronizar("Cada resposta")
    t.ver(t.p.locator("section", has=t.p.locator("#perguntas")).locator(".resp").first, 2.0)


@cena("criticas")
def _criticas(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="crítica"), 0.5)
    t.ver(t.p.locator(".portao-na-revisao").last, 1.5)
    faltam = abertas(vista(t), "criticas")
    r.sincronizar("Rafael diz")
    t.ver(item(t, CRITICA_CENTRAL), 1.5)
    decidir(t, CRITICA_CENTRAL, rapido=False)
    r.sincronizar("As outras")
    with t.g.acelerar():
        for codigo in faltam:
            if codigo != CRITICA_CENTRAL:
                decidir(t, codigo, rapido=True)


@cena("suposicoes")
def _suposicoes(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="suposiç"), 0.5)
    todas = [s["codigo"] for s in vista(t)["suposicoes"]]

    def confirmar(codigo: str) -> None:
        t.a.clicar(t.botao("Confirmar", item(t, codigo)), 0.1)
        t.a.sem_foco()
        item(t, codigo).get_by_text("Confirmada").wait_for()
        t.a.esperar(0.4)

    r.sincronizar("Rafael corrige")
    corrigida = item(t, SUPOSICAO_CORRIGIDA)
    t.ver(corrigida, 1.0)
    t.a.clicar(t.botao("Corrigir", corrigida), 0.4)
    t.a.digitar(corrigida.locator("textarea"), CORRECAO, 18, limpar=True)
    t.a.clicar(corrigida.locator("form button").first, 0.1)
    t.a.sem_foco()
    corrigida.get_by_text("Corrigida").wait_for()
    r.sincronizar("Depois confirma")
    with t.g.acelerar():
        for codigo in todas:
            if codigo != SUPOSICAO_CORRIGIDA:
                confirmar(codigo)


def percorrer_diagrama(t: Tour, diagrama: Locator) -> None:
    """O diagrama abre no tamanho natural, maior que a tela: centraliza algumas caixas, uma de cada vez."""
    caixas = diagrama.locator("svg g.node")
    t.a.sem_foco()
    for k in (0, caixas.count() // 3, caixas.count() * 2 // 3):
        caixas.nth(k).evaluate(
            "el => el.scrollIntoView({block: 'center', inline: 'center', behavior: 'smooth'})"
        )
        t.a.assentar()
        t.a.esperar(1.6)


def aba(t: Tour, nome: str) -> Locator:
    t.a.clicar(t.p.get_by_role("tab", name=nome).first, 0.6)
    painel = t.p.get_by_role("tabpanel", name=nome)
    painel.wait_for()
    t.a.esperar(0.6)
    return painel


@cena("artefatos")
def _artefatos(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.5)
    painel = aba(t, "ADR")
    r.sincronizar("Cada uma diz")
    t.ver(painel.locator("ol > li").first, 2.0)
    r.sincronizar("Esta é a central")
    t.ver(painel.locator("ol > li").filter(has_text="Gravar a decisão e a abertura").first, 2.0)
    r.sincronizar("O diagrama mostra")
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
    painel = aba(t, "Diagrama de fluxo")
    painel.locator(".diag svg").wait_for(timeout=60_000)
    percorrer_diagrama(t, painel.locator(".diag"))
    r.sincronizar("Ele também sai")
    t.ver(painel.locator(".arquivos").first, 1.5)


def esperar_versao(t: Tour, nome: str, versao: int) -> None:
    tab = t.p.get_by_role("tab", name=nome).first
    with t.g.acelerar():
        tab.get_by_text(f"v{versao} ").wait_for(timeout=15 * 60_000)
        t.a.esperar(1.0)


def atualizar_adr(t: Tour) -> None:
    """O agente refaz o ADR com o que o arquiteto decidiu."""
    painel = aba(t, "ADR")
    versao = next(a["versao"] for a in vista(t)["artefatos"] if a["tipo"] == "adr")
    t.a.clicar(t.botao("Atualizar com as respostas", painel), 0.1)
    t.a.sem_foco()
    esperar_versao(t, "ADR", versao + 1)


@cena("atualizar-adr")
def _atualizar_adr(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
    painel = aba(t, "ADR")
    t.ver(painel.locator(".alerta"), 2.0)
    r.sincronizar("Em um clique")
    atualizar_adr(t)
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
    t.a.apontar(t.p.get_by_role("tab", name="ADR").first, 1.5)


def decidir_o_resto(t: Tour) -> None:
    """Decide tudo o que ainda está aberto e confirma as suposições novas."""
    v = vista(t)
    for tipo in ("divergencias", "perguntas", "criticas"):
        for codigo in abertas(v, tipo):
            decidir(t, codigo, rapido=True)
    for s in v["suposicoes"]:
        if s["conferencia"] is None:
            t.a.clicar(t.botao("Confirmar", item(t, s["codigo"])), 0.1)
            t.a.sem_foco()
            item(t, s["codigo"]).get_by_text("Confirmada").wait_for()


@cena("perguntas-novas")
def _perguntas_novas(t: Tour, r: Ritmo) -> None:
    """O agente contesta uma resposta; o que o arquiteto decide pede outra versão."""
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="pergunta"), 0.5)
    t.ver(item(t, "P9"), 2.5)
    r.sincronizar("Rafael responde")
    decidir(t, "P9", rapido=False)
    r.sincronizar("Depois decide")
    with t.g.acelerar():
        decidir_o_resto(t)
        t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
        atualizar_adr(t)


@cena("fechar-adr")
def _fechar_adr(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="pergunta"), 0.5)
    r.sincronizar("Um deles")
    t.ver(item(t, "P12"), 2.5)
    r.sincronizar("Rafael decide")
    decidir(t, "P12", rapido=False)
    with t.g.acelerar():
        decidir_o_resto(t)
        t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
        atualizar_adr(t)


@cena("ajuste-diagrama")
def _ajuste_diagrama(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
    painel = aba(t, "Diagrama de fluxo")
    r.sincronizar("Rafael pede")
    t.a.clicar(t.botao("Pedir ajuste", painel), 0.5)
    t.a.digitar(painel.get_by_label("O que ajustar"), AJUSTE_FLUXO, 9)
    t.a.clicar(t.botao("Enviar o ajuste", painel), 0.1)
    t.a.sem_foco()
    esperar_versao(t, "Diagrama de fluxo", 2)
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
    diagrama = t.p.get_by_role("tabpanel", name="Diagrama de fluxo").locator(".diag")
    diagrama.locator("svg").wait_for(timeout=60_000)
    percorrer_diagrama(t, diagrama)


# --- bloco 4: aceitar e entregar ------------------------------------------------------------------


@cena("nova-versao")
def _nova_versao(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
    painel = aba(t, "ADR")
    itens = painel.locator("ol > li")
    t.ver(painel.locator("h3").first, 1.0)
    r.sincronizar("A recusa por falta")
    t.ver(itens.filter(has_text="Gravar toda recusa por vigência").first, 2.0)
    r.sincronizar("E o limite")
    t.ver(itens.filter(has_text="Triar assim").first, 2.0)


def aceitar(t: Tour) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    for a in vista(t)["artefatos"]:
        if a["situacao"] == "aceito":
            continue
        nome = {"curadoria": "Relatório de curadoria", "adr": "ADR", "fluxo": "Diagrama de fluxo"}
        t.a.clicar(partes.get_by_role("button", name=re.compile("artefato")), 0.2)
        painel = aba(t, nome[a["tipo"]])
        t.a.clicar(t.botao("Aceitar", painel), 0.1)
        t.a.sem_foco()
        painel.get_by_text("Aceito", exact=True).wait_for()


@cena("aceitar")
def _aceitar(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="crítica"), 0.5)
    r.sincronizar("Rafael registra")
    for codigo in abertas(vista(t), "criticas"):
        decidir(t, codigo, rapido=False)
    r.sincronizar("Depois aceita")
    aceitar(t)
    r.sincronizar("Mas a entrega")
    t.ver(t.p.locator("#entrega ~ .vazio").first, 2.0)


@cena("confronto")
def _confronto(t: Tour, r: Ritmo) -> None:
    secao = t.p.locator("section", has=t.p.locator("#confronto"))
    t.ver(secao, 1.0)
    t.a.clicar(t.botao("Confrontar as regras", secao), 0.5)
    t.a.sem_foco()
    with t.g.acelerar():
        while vista(t)["estado"] == "em_confronto":
            t.p.wait_for_timeout(1000)
        t.p.wait_for_timeout(2500)


@cena("segundo-resultado")
def _segundo_resultado(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.topo()
    t.a.apontar(partes.get_by_role("button").first, 0.8)
    r.sincronizar("Este, por exemplo")
    d3 = item(t, "D3")
    t.ver(d3.locator(".perg"), 1.5)
    r.sincronizar("A resposta do Rafael")
    t.ver(d3.locator("figure").nth(0), 1.5)
    r.sincronizar("O ADR diz")
    t.ver(d3.locator("figure").nth(1), 1.5)
    r.sincronizar("Sem esta segunda")
    t.ver(d3, 2.5)
    r.sincronizar("Rafael decide")
    decidir(t, "D3", rapido=False)
    r.sincronizar("Depois resolve")
    with t.g.acelerar():
        decidir_o_resto(t)
        t.a.clicar(partes.get_by_role("button", name="artefato"), 0.4)
        atualizar_adr(t)


@cena("ultimo-aceite")
def _ultimo_aceite(t: Tour, r: Ritmo) -> None:
    aceitar(t)
    r.sincronizar("A barra do topo")
    t.a.topo()
    t.a.focar(t.p.get_by_role("navigation", name="Partes da revisão"))
    t.a.esperar(1.5)
    assert not vista(t)["pendencias"], vista(t)["pendencias"]


@cena("entregar")
def _entregar(t: Tour, r: Ritmo) -> None:
    partes = t.p.get_by_role("navigation", name="Partes da revisão")
    t.a.clicar(partes.get_by_role("button", name="Entrega"), 0.5)

    def destino(titulo: str) -> Locator:
        return t.p.locator(".tres > section", has=t.p.get_by_role("heading", name=titulo))

    confluence = destino("Publicar no Confluence")
    r.sincronizar("Primeiro, a página")
    publicar = t.botao("Publicar", confluence)
    t.ver(confluence, 1.0)
    t.a.clicar(publicar, 0.1)
    confluence.locator(".ok").wait_for(timeout=60_000)
    t.ver(confluence, 1.0)
    r.sincronizar("Depois, um comentário")
    jira = destino("Comentar no card do Jira")
    t.ver(jira, 0.8)
    t.a.clicar(t.botao("Comentar em SEG-1057", jira), 0.1)
    jira.locator(".ok").wait_for(timeout=60_000)
    r.sincronizar("Por fim, os arquivos")
    arquivos = destino("Baixar os arquivos")
    t.ver(arquivos, 0.8)
    with t.p.expect_download() as baixado:
        t.a.clicar(t.botao("Baixar seg-1057", arquivos, exato=False), 0.3)
    nome = baixado.value.suggested_filename
    baixado.value.save_as(t.baixados / nome)
    t.g.nota(f"Arquivo baixado: {nome}")
    t.a.sem_foco()
    t.a.esperar(1.0)


@cena("publicado")
def _publicado(t: Tour, r: Ritmo) -> None:
    t.abrir(f"{VISTA}/pagina")
    t.a.apontar(t.p.locator("h1"), 1.5)
    r.sincronizar("O texto é")
    with suppress(Exception):
        t.ver(t.p.locator("ol > li").nth(1), 1.5)
    t.ver(t.p.get_by_text("Resposta do arquiteto").first, 1.5)
    r.sincronizar("E este é o comentário")
    t.abrir(f"{VISTA}/browse/SEG-1057")
    t.ver(t.p.locator("#publicado"), 2.0)


@cena("celular")
def _celular(t: Tour, r: Ritmo) -> None:
    cel = t.cel
    a = Ator(cel)
    cel.goto(f"{BASE}/#inicio")
    cel.wait_for_load_state("networkidle")
    t.g.ligar(cel, "celular")
    a.esperar(2.5)
    r.sincronizar("A lista mostra")
    cel.evaluate("() => window.scrollBy({top: 260, behavior: 'smooth'})")
    a.esperar(1.5)
    cel.goto(f"{BASE}/#execucao/2")
    cel.wait_for_load_state("networkidle")
    cel.locator(".trilho").scroll_into_view_if_needed()
    for _ in range(2):
        cel.evaluate("() => window.scrollBy({top: 380, behavior: 'smooth'})")
        a.esperar(1.3)
    t.ir("inicio")
    t.g.ligar(t.p, "tela")


@cena("encerramento")
def _encerramento(t: Tour, r: Ritmo) -> None:
    t.ir("inicio")
    t.a.clicar(t.p.get_by_role("radiogroup", name="Tema").get_by_text("Escuro"), 0.2)
    t.a.sem_foco()
    r.sincronizar("O card incompleto")
    t.ver(
        t.p.locator("main")
        .get_by_text("Agilizar o endosso")
        .first.locator("xpath=ancestor::*[self::a or self::div][1]"),
        2.0,
    )
    r.sincronizar("O card completo")
    t.ir("execucao/2")
    t.a.apontar(t.p.locator("h1"), 1.0)
    r.sincronizar("As chamadas")
    t.ver(t.p.locator(".trilho"), 1.0)
    r.sincronizar("Esta foi")
    t.a.sem_foco()
    t.a.topo()


# ---------------------------------------------------------------------------------------------------------------


def custo() -> float:
    """Soma o custo que a plataforma registrou em cada conversa e em cada execução."""

    def somar(no) -> float:
        if isinstance(no, dict):
            return sum((v or 0) if k == "custo_usd" else somar(v) for k, v in no.items())
        return sum(map(somar, no)) if isinstance(no, list) else 0

    import httpx

    total = 0.0
    with httpx.Client(base_url=BASE, timeout=30) as http:
        for rota in ("conversas", "execucoes"):
            for item in http.get(f"/api/{rota}").json():
                total += somar(http.get(f"/api/{rota}/{item['id']}").json())
    return round(total, 2)


def retomar(g: Gravador, ids: list[str], desde: str) -> float:
    """Descarta o que já foi gravado a partir de `desde` e devolve onde a gravação anterior acaba."""
    linha = Linha.ler(g.saida / "linha.json")
    depois = set(ids[ids.index(desde) :])
    mantidas = [c for c in linha.cenas if c.id not in depois]
    corte = mantidas[-1].fim
    linha.cenas = mantidas
    linha.quadros = [q for q in linha.quadros if q.t <= corte]
    linha.acelerados = [a for a in linha.acelerados if a.fim <= corte]
    linha.notas = [n for n in linha.notas if n.inicio <= corte]
    g.linha = linha
    return corte


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--saida", type=Path, default=DATA / "gravacao")
    args.add_argument("--desde", help="continua a gravação a partir desta cena")
    args.add_argument("--ate", help="para depois desta cena")
    args.add_argument("--sem-ritmo", action="store_true", help="não espera a narração (ensaio)")
    o = args.parse_args()
    roteiro = yaml.safe_load((AQUI / "roteiro.yaml").read_text(encoding="utf-8"))
    arquivo = DATA / "narracao" / roteiro["voz"] / "narracao.json"
    narracao = json.loads(arquivo.read_text(encoding="utf-8"))
    todas = [c["id"] for c in roteiro["cenas"]]
    if [c["id"] for c in narracao["cenas"]] != todas:
        raise SystemExit("a narração não corresponde ao roteiro.yaml: rode o narrar.py")
    ids = todas[todas.index(o.desde) if o.desde else 0 : todas.index(o.ate) + 1 if o.ate else None]
    if faltam := [i for i in ids if i not in CENAS]:
        raise SystemExit(f"cenas sem função no gravar.py: {faltam}")
    if erros := ancoras_sem_frase(narracao, ids):
        raise SystemExit("Âncoras sem frase na narração:\n  " + "\n  ".join(erros))
    if not o.desde and o.saida.exists():
        shutil.rmtree(o.saida)
    o.saida.mkdir(parents=True, exist_ok=True)

    g = Gravador(o.saida)
    g.no_ritmo = not o.sem_ritmo
    anterior = retomar(g, todas, o.desde) if o.desde else None
    navegador = o.saida / "navegador.json"
    comum = {
        "bypass_csp": True,
        "locale": "pt-BR",
        "timezone_id": "America/Sao_Paulo",
        "color_scheme": "light",
        "storage_state": str(navegador) if navegador.exists() else None,
    }
    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel="msedge", headless=True, args=["--lang=pt-BR"])
        ctx = nav.new_context(
            viewport={"width": LARGURA, "height": ALTURA},
            device_scale_factor=2,
            accept_downloads=True,
            **comum,
        )
        celular = {"width": 390, "height": 844}
        ctx_cel = nav.new_context(
            viewport=celular, device_scale_factor=3, is_mobile=True, has_touch=True, **comum
        )
        for c in (ctx, ctx_cel):
            c.add_init_script(path=str(AQUI / "cursor.js"))
            c.set_default_timeout(20_000)
        t = Tour(ctx, ctx_cel, g, narracao, o.saida)
        url = o.saida / "url.txt"
        inicio = time.time()
        try:
            t.rodar(ids, anterior, url.read_text(encoding="utf-8") if o.desde else BASE)
        except Exception:
            t.p.screenshot(path=str(o.saida / "falha.png"))
            raise
        finally:
            g.salvar()
            ctx.storage_state(path=str(navegador))
            with suppress(Exception):
                (o.saida / "custo.json").write_text(
                    json.dumps({"custo_usd": custo()}), encoding="utf-8"
                )
            print(
                f"Bloco: {(time.time() - inicio) / 60:.1f} min reais, {len(g.linha.quadros)} quadros"
            )
            nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
