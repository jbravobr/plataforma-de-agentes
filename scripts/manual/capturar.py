"""Captura as imagens do manual do usuário (docs/manual/imagens) na plataforma real.

Parte de uma cópia do banco que o vídeo gravou (data/video/dados), com Jira e Confluence
simulados. Não chama o modelo. Três estados não saem do banco do vídeo, e o roteiro os prepara na
cópia: uma execução rodando, uma interrompida por reinício e o último confronto sem nada novo, que
abre a entrega.

Uso, com o web/dist construído:
    uv run --with pyyaml --with playwright python scripts/manual/capturar.py
"""

from __future__ import annotations

import json
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright

RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "data" / "manual-dados"
IMAGENS = RAIZ / "docs" / "manual" / "imagens"
BASE = "http://127.0.0.1:8000"
RODANDO, FASE_RODANDO = 3, 1


def subir() -> subprocess.Popen:
    servidor = RAIZ / "scripts" / "video" / "servidor.py"
    p = subprocess.Popen([sys.executable, "-X", "utf8", str(servidor), "--dados", str(DADOS)])
    for _ in range(120):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", 8000)) == 0:
                return p
        time.sleep(0.5)
    raise RuntimeError("a plataforma não subiu")


def parar(p: subprocess.Popen) -> None:
    p.terminate()
    p.wait(timeout=30)


def ler(id_: int) -> dict:
    with closing(sqlite3.connect(DADOS / "plataforma.sqlite")) as c:
        return json.loads(c.execute("select dados from execucoes where id=?", (id_,)).fetchone()[0])


def gravar(d: dict) -> None:
    with closing(sqlite3.connect(DADOS / "plataforma.sqlite", timeout=10)) as c, c:
        c.execute(
            "insert into execucoes (id, criada_em, dados) values (?, ?, ?) "
            "on conflict (id) do update set dados = excluded.dados",
            (d["id"], d["criada_em"].replace("T", " ").rstrip("Z"), json.dumps(d)),
        )


def preparar_rodando() -> None:
    """A execução do card incompleto, como estava no meio da segunda fase."""
    d = ler(1)
    agora = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    d |= {"id": RODANDO, "estado": "em_andamento", "confronto": None, "atualizada_em": agora}
    d["revisao"] = {k: {} for k in d["revisao"]}
    d["registros"] = [r for r in d["registros"] if r["fase"] == 1 and r["tipo"] != "divergencia"]
    d["linha_do_tempo"] = d["linha_do_tempo"][:33]
    d["passos"][FASE_RODANDO] |= {"estado": "rodando", "terminou_em": None, "resumo": ""}
    d["passos"][2] |= {
        "estado": "na_fila",
        "comecou_em": None,
        "terminou_em": None,
        "andamento": [],
        "resumo": "",
        "portao": None,
        "rastro": {k: type(v)() for k, v in d["passos"][2]["rastro"].items()},
    }
    for p in d["passos"][1:]:
        p["uso"] = None
    gravar(d)


def confronto_sem_novidade() -> None:
    sys.path.insert(0, str(RAIZ / "src"))
    from plataforma.artefatos import Artefatos, Origem
    from plataforma.banco import abrir
    from plataforma.execucoes import Execucao
    from plataforma.revisao import retrato

    d = ler(2)
    motor = abrir(DADOS)
    artefatos = Artefatos(motor).da_origem(Origem(tipo="execucao", id=2))
    visto = retrato(Execucao.model_validate(d), artefatos)
    motor.dispose()
    d["confronto"] |= {"passadas": 2, "visto": visto}
    gravar(d)


class Fotos:
    def __init__(self, p: Page):
        self.p = p

    def ir(self, rota: str) -> None:
        self.p.goto("about:blank")
        self.p.goto(f"{BASE}/#{rota}")
        self.p.wait_for_load_state("networkidle")
        self.p.wait_for_timeout(700)

    def _gravar(self, nome: str, **opcoes) -> None:
        self.p.evaluate("document.activeElement?.blur()")
        self.p.mouse.move(1279, 799)
        self.p.wait_for_timeout(300)
        self.p.screenshot(path=IMAGENS / f"{nome}.png", **opcoes)
        print(nome, flush=True)

    def tela(self, nome: str) -> None:
        self.p.evaluate("scrollTo(0, 0)")
        self._gravar(nome)

    def formulario(self, nome: str, maximo: int) -> None:
        """A tela sem o menu. A janela cresce para a barra de botões ficar no fim da página."""
        self.p.set_viewport_size({"width": 1280, "height": 4000})
        self.parte(nome, self.p.locator("main"), maximo=maximo)
        self.p.set_viewport_size({"width": 1280, "height": 800})

    def parte(
        self,
        nome: str,
        de: Locator,
        ate: Locator | None = None,
        maximo: int = 900,
        folga: int = 16,
    ) -> None:
        """Só um trecho da página: do topo de `de` até o fim de `ate`, com uma folga."""
        self.p.evaluate("scrollTo(0, 0)")
        a, b = de.bounding_box(), (ate or de).bounding_box()
        assert a and b, nome
        menu = self.p.locator("#menu").bounding_box()
        esq, topo = max(a["x"] - 20, menu["width"]), max(a["y"] - folga, 0)
        dir_ = max(a["x"] + a["width"], b["x"] + b["width"]) + 20
        altura = min(b["y"] + b["height"] + 16 - topo, maximo)
        clip = {"x": esq, "y": topo, "width": min(dir_, 1280) - esq, "height": altura}
        self._gravar(nome, full_page=True, clip=clip)


def cadastros(f: Fotos) -> None:
    p = f.p
    f.ir("configuracoes-modelo")
    f.tela("modelo-claude")
    p.get_by_text("Gateway corporativo (LiteLLM)").click()
    f.formulario("modelo-gateway", 900)
    f.ir("configuracoes-atlassian")
    p.get_by_role("button", name="Testar conexão").click()
    p.wait_for_timeout(1500)
    f.tela("atlassian")
    f.ir("mandates")
    f.tela("mandates")
    p.get_by_role("button", name="Novo mandate").click()
    f.tela("mandate-novo")
    f.ir("mandates")
    p.get_by_text("Dado pessoal com prazo e finalidade").first.click()
    texto = p.get_by_label("Texto", exact=True)
    texto.fill(texto.input_value().rstrip() + " O acesso ao dado fica registrado.")
    p.get_by_label("O que mudou").fill("Pede o registro de acesso ao dado pessoal.")
    p.get_by_role("button", name="Salvar nova versão").click()
    p.wait_for_timeout(1000)
    historico = p.get_by_role("heading", name="Histórico de versões")
    f.parte("mandate-historico", historico, p.locator("main"), maximo=520)
    f.ir("skills")
    f.tela("skills")
    p.get_by_role("button", name="Nova skill").click()
    f.tela("skill-nova")
    f.ir("agentes")
    f.tela("agentes")
    f.ir("agente/2")
    f.formulario("agente", 1900)
    f.ir("workflows")
    f.tela("workflows")
    f.ir("workflow/1")
    f.formulario("workflow", 1250)
    f.ir("conversa")
    f.tela("conversa-nova")
    f.ir("conversa/1")
    f.parte("conversa", p.locator("main"), maximo=1250)


def pacotes(f: Fotos) -> None:
    p = f.p
    f.ir("pacotes")
    for c in p.get_by_role("checkbox").all():
        c.check()
    with p.expect_download() as baixado:
        p.get_by_role("button", name="Exportar pacote").click()
    pacote = DADOS / baixado.value.suggested_filename
    baixado.value.save_as(pacote)
    f.tela("pacotes-exportar")
    p.locator("input[type=file]").set_input_files(pacote)
    p.wait_for_timeout(1000)
    f.parte(
        "pacotes-importar", p.get_by_role("heading", name="Importar"), p.locator("main"), maximo=900
    )


def secao(p: Page, id_: str) -> Locator:
    return p.locator(f"section[aria-labelledby={id_}]")


def item(p: Page, codigo: str) -> Locator:
    return p.locator(".q").filter(has=p.get_by_text(codigo, exact=True)).first


def revisao(f: Fotos) -> None:
    p = f.p
    f.ir("execucoes")
    f.ir("revisao/1")
    f.tela("revisao-topo")
    f.parte("revisao-choque", secao(p, "divergencias"))
    f.parte(
        "revisao-perguntas", p.locator("#perguntas"), secao(p, "perguntas").locator(".q").nth(1)
    )
    f.parte("revisao-nao-sei", item(p, "P1"), folga=0)
    f.parte("revisao-criticas", p.locator("#criticas"), item(p, "C1"))
    suposicoes = secao(p, "suposicoes")
    suposicoes.get_by_role("button", name="Corrigir").first.click()
    f.parte("revisao-suposicoes", suposicoes, maximo=760)
    artefatos = secao(p, "artefatos")
    artefatos.get_by_role("tab", name="Relatório de curadoria").click()
    p.wait_for_timeout(600)
    f.parte("revisao-artefatos", artefatos, maximo=1000)
    p.get_by_role("button", name="Pedir ajuste").first.click()
    p.wait_for_timeout(300)
    ajuste = p.get_by_label("O que ajustar")
    ajuste.fill("Separe o que falta por quem responde: produto ou sinistros.")
    f.parte(
        "revisao-pedir-ajuste",
        p.get_by_text("O que ajustar", exact=True),
        p.get_by_role("button", name="Enviar o ajuste"),
    )
    f.parte("entrega-fechada", secao(p, "entrega"))

    f.ir("revisao/2")
    artefatos = secao(p, "artefatos")
    artefatos.get_by_role("tab", name="Diagrama de fluxo").click()
    no = artefatos.locator("svg g.node").first
    no.wait_for(timeout=30_000)
    no.evaluate("e => e.scrollIntoView({block: 'start', inline: 'center'})")
    p.wait_for_timeout(800)
    f.parte("revisao-diagrama", artefatos.get_by_role("tab", name="Desenho"), artefatos, folga=8)
    f.parte("revisao-confronto", secao(p, "confronto"), secao(p, "entrega"))


def entrega(f: Fotos) -> None:
    p = f.p
    confronto_sem_novidade()
    f.ir("revisao/2")
    artefatos = secao(p, "artefatos")
    artefatos.get_by_role("tab", name="Relatório de curadoria").click()
    p.get_by_role("button", name="Desfazer o aceite").first.click()
    p.wait_for_timeout(800)
    p.get_by_role("button", name="Aceitar", exact=True).first.click()
    p.wait_for_timeout(3000)
    f.parte("entrega-aberta", secao(p, "entrega"), maximo=1000)
    confluence, jira = secao(p, "confluence"), secao(p, "jira")
    confluence.get_by_role("button", name="Publicar", exact=True).click()
    confluence.locator(".ok").wait_for(timeout=60_000)
    jira.get_by_role("button", name="Comentar em").click()
    jira.locator(".ok").wait_for(timeout=60_000)
    with p.expect_download():
        secao(p, "download").get_by_role("button", name=re.compile("Baixar seg-1057")).click()
    p.wait_for_timeout(1000)
    f.parte("entrega-feita", secao(p, "entrega"), maximo=1000)


def execucoes(f: Fotos) -> None:
    p = f.p
    f.ir("execucoes")
    p.get_by_role("button", name="Disparar workflow").click()
    p.get_by_label("Card do Jira").fill("SEG-1057")
    p.get_by_label("Direcionamento").fill("Use o RabbitMQ que já temos e, se der, um serviço só.")
    f.tela("disparar")
    p.get_by_label("Card do Jira").fill("SEG-9999")
    p.get_by_label("Direcionamento").fill("")
    p.get_by_role("dialog").get_by_role("button", name="Disparar", exact=True).click()
    p.get_by_text("A execução parou").first.wait_for()
    f.tela("execucao-falhou")


def rodando(f: Fotos) -> None:
    p = f.p
    preparar_rodando()
    f.ir(f"execucao/{RODANDO}")
    f.tela("execucao-rodando")
    diario = p.get_by_role("heading", name="Diário da atividade")
    f.parte("execucao-diario", diario, p.locator("main"), maximo=520)


def listas(f: Fotos, celular: Page) -> None:
    p = f.p
    f.ir("inicio")
    f.tela("inicio")
    p.get_by_role("radiogroup", name="Tema").get_by_text("Escuro").click()
    f.tela("inicio-escuro")
    p.get_by_role("radiogroup", name="Tema").get_by_text("Claro").click()
    f.ir("execucoes")
    f.tela("execucoes")
    celular.goto(f"{BASE}/#execucao/2")
    celular.wait_for_load_state("networkidle")
    celular.wait_for_timeout(700)
    celular.screenshot(path=IMAGENS / "celular.png")


def main() -> None:
    shutil.rmtree(DADOS, ignore_errors=True)
    shutil.copytree(RAIZ / "data" / "video" / "dados", DADOS)
    shutil.rmtree(IMAGENS, ignore_errors=True)
    IMAGENS.mkdir(parents=True)
    servidor = subir()
    try:
        with sync_playwright() as pw:
            nav = pw.chromium.launch(channel="msedge", headless=True, args=["--lang=pt-BR"])
            comum = {
                "locale": "pt-BR",
                "timezone_id": "America/Sao_Paulo",
                "color_scheme": "light",
                "reduced_motion": "reduce",
            }
            ctx = nav.new_context(viewport={"width": 1280, "height": 800}, **comum)
            ctx.set_default_timeout(15_000)
            f = Fotos(ctx.new_page())
            f.ir("inicio")
            f.p.get_by_role("radiogroup", name="Tema").get_by_text("Claro").click()
            celular = nav.new_context(
                viewport={"width": 390, "height": 844}, is_mobile=True, **comum
            ).new_page()
            rodando(f)
            execucoes(f)
            listas(f, celular)
            revisao(f)
            entrega(f)
            cadastros(f)
            pacotes(f)
            parar(servidor)
            servidor = subir()
            f.ir(f"execucao/{RODANDO}")
            f.tela("execucao-interrompida")
            nav.close()
    finally:
        parar(servidor)


if __name__ == "__main__":
    main()
