"""Núcleo da gravação: o screencast, o ator com cursor visível e o ritmo da narração.

Veio do tour do Estúdio de Requisitos (pm-interview, scripts/video/gravar.py). Aqui não há nada da plataforma: as
cenas ficam no gravar.py.
"""

from __future__ import annotations

import ast
import base64
import inspect
import math
import re
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from playwright.sync_api import Locator, Page

sys.path.insert(0, str(Path(__file__).parent))
from linha import ATRASO_FALA, MINIMO_S, Acelerado, Linha, Nota, Quadro, Relogio, inicio_natural

LARGURA, ALTURA = 1440, 810  # a janela; com 2 pixels por ponto, o quadro sai nítido em 1920x1080
QUADRO = (1920, 1080)
FOLGA_FIM = 0.5  # depois do fim da narração, antes da próxima cena


class Gravador:
    def __init__(self, saida: Path):
        self.saida = saida
        self.quadros_dir = saida / "quadros"
        self.quadros_dir.mkdir(parents=True, exist_ok=True)
        self.linha = Linha()
        self.pausado = False
        self.acelerando = False
        self._ultimo = 0.0
        self._cdp = None
        self._fonte = ""
        self.no_ritmo = True  # False: ensaio rápido, sem esperar a narração

    # --- screencast ---

    def ligar(self, pagina: Page, fonte: str) -> None:
        """Passa a gravar `pagina`. Só uma página grava de cada vez."""
        self.desligar()
        cdp = pagina.context.new_cdp_session(pagina)
        cdp.on("Page.screencastFrame", lambda p: self._quadro(cdp, p))
        largura, altura = QUADRO if fonte == "tela" else (QUADRO[0], 1000)
        cdp.send(
            "Page.startScreencast",
            {
                "format": "jpeg",
                "quality": 92,
                "maxWidth": largura,
                "maxHeight": altura,
                "everyNthFrame": 1,
            },
        )
        self._cdp, self._fonte = cdp, fonte

    def desligar(self) -> None:
        if self._cdp is not None:
            with suppress(Exception):  # a página pode já ter fechado
                self._cdp.send("Page.stopScreencast")
                self._cdp.detach()
            self._cdp = None

    def _quadro(self, cdp, p: dict) -> None:
        try:
            cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]})
        except Exception:  # noqa: BLE001 - sessão encerrada entre o quadro e o ack
            return
        t = float(p["metadata"]["timestamp"])
        if self.pausado or (self.acelerando and t - self._ultimo < 0.25):
            return
        self._ultimo = t
        nome = f"{round(t * 1000)}.jpg"
        (self.quadros_dir / nome).write_bytes(base64.b64decode(p["data"]))
        self.linha.quadros.append(Quadro(t, nome, self._fonte))

    # --- linha do tempo ---

    def relogio(self) -> Relogio:
        return Relogio(0.0, self.linha.acelerados)

    @contextmanager
    def acelerar(self) -> Iterator[None]:
        if self.acelerando:
            yield
            return
        inicio = time.time()
        self.acelerando = True
        try:
            yield
        finally:
            self.acelerando = False
            fim = time.time()
            if fim - inicio >= MINIMO_S:
                self.linha.acelerados.append(Acelerado(inicio, fim))
                print(f"    acelerado: {fim - inicio:.0f} s reais")

    def nota(self, texto: str, duracao: float = 4.5) -> None:
        self.linha.notas.append(Nota(time.time(), texto, duracao))

    def salvar(self) -> None:
        self.linha.salvar(self.saida / "linha.json")


# ---------------------------------------------------------------------------------------------------------------
# Ator: mouse e teclado em velocidade humana, com o cursor visível.
# ---------------------------------------------------------------------------------------------------------------


class Ator:
    def __init__(self, pagina: Page):
        self.p = pagina
        self.x, self.y = LARGURA * 0.62, ALTURA * 0.45

    def esperar(self, segundos: float) -> None:
        self.p.wait_for_timeout(int(segundos * 1000))

    def mover_para(self, x: float, y: float, duracao: float | None = None) -> None:
        distancia = math.hypot(x - self.x, y - self.y)
        if duracao is None:
            duracao = min(0.9, max(0.3, 0.25 + distancia / 1800))
        passos = max(2, int(duracao / 0.018))
        x0, y0 = self.x, self.y
        for k in range(1, passos + 1):
            f = k / passos
            f = f * f * (3 - 2 * f)  # suaviza a partida e a chegada
            self.p.mouse.move(x0 + (x - x0) * f, y0 + (y - y0) * f)
            self.p.wait_for_timeout(14)
        self.x, self.y = x, y

    def reposicionar(self) -> None:
        """Depois de uma navegação, o cursor reaparece onde estava."""
        self.p.mouse.move(self.x, self.y)

    def rolar_ate(self, alvo: Locator, bloco: str = "center") -> None:
        self.sem_foco()
        alvo.first.evaluate("(el, b) => el.scrollIntoView({behavior: 'smooth', block: b})", bloco)
        self.assentar()

    def rolar(self, pixels: int) -> None:
        self.sem_foco()
        self.p.evaluate("(y) => window.scrollBy({top: y, behavior: 'smooth'})", pixels)
        self.assentar()

    def topo(self) -> None:
        self.sem_foco()
        self.p.evaluate("() => window.scrollTo({top: 0, behavior: 'smooth'})")
        self.assentar()

    def focar(self, *alvos: Locator) -> None:
        """Escurece a tela em volta dos alvos. O recorte desliza do alvo anterior até o novo."""
        pecas = [a.first.element_handle(timeout=5000) for a in alvos]
        self.p.evaluate("(els) => window.__demo && window.__demo.foco(els)", pecas)

    def sem_foco(self) -> None:
        self.p.evaluate("() => window.__demo && window.__demo.semFoco()")

    def assentar(self) -> None:
        anterior = None
        for _ in range(30):
            self.p.wait_for_timeout(110)
            atual = self.p.evaluate("() => window.scrollY")
            if atual == anterior:
                break
            anterior = atual
        self.esperar(0.15)

    def centro(self, alvo: Locator) -> tuple[float, float]:
        """O meio da primeira linha do elemento: um link que quebra em duas linhas não cobre o meio da caixa."""
        caixa = alvo.first.evaluate(
            """el => { const r = el.getClientRects()[0] || el.getBoundingClientRect();
                       return {x: r.left, y: r.top, width: r.width, height: r.height}; }"""
        )
        if not caixa["width"] and not caixa["height"]:
            raise RuntimeError(f"elemento sem caixa visível: {alvo}")
        return caixa["x"] + caixa["width"] / 2, caixa["y"] + min(caixa["height"] / 2, 40)

    def visivel(self, alvo: Locator) -> None:
        caixa = alvo.first.bounding_box()
        altura = self.p.viewport_size["height"] if self.p.viewport_size else ALTURA
        if (
            caixa is None
            or caixa["y"] < 70
            or caixa["y"] + min(caixa["height"], 120) > altura - 110
        ):
            self.rolar_ate(alvo)

    def apontar(self, alvo: Locator, pausa: float = 0.9) -> None:
        """Realça o alvo e põe o cursor no canto dele, para não cobrir o texto."""
        self.visivel(alvo)
        self.focar(alvo)
        c = alvo.first.bounding_box()
        if c is None:
            raise RuntimeError(f"elemento sem caixa visível: {alvo}")
        x = min(LARGURA - 30, c["x"] + c["width"] - 4)
        self.mover_para(x, min(ALTURA - 40, max(20, c["y"] + c["height"] - 4)))
        self.esperar(max(0.8, pausa))

    def clicar(self, alvo: Locator, pausa: float = 0.25) -> None:
        self.visivel(alvo)
        self.focar(alvo)
        self.mover_para(*self.centro(alvo))
        self.esperar(0.35)
        self.p.mouse.down()
        self.p.wait_for_timeout(70)
        self.p.mouse.up()
        self.esperar(pausa)

    def digitar(
        self, alvo: Locator, texto: str, intervalo_ms: int = 45, limpar: bool = False
    ) -> None:
        self.clicar(alvo, 0.15)
        if limpar:
            self.p.keyboard.press("Control+A")
            self.p.keyboard.press("Delete")
        self.p.keyboard.type(texto, delay=intervalo_ms)
        self.esperar(0.2)

    def selecionar(self, alvo: Locator, valor: str) -> None:
        """Lista nativa: o headless não desenha o menu aberto, então o cursor aponta e a opção troca."""
        self.apontar(alvo, 0.2)
        self.p.evaluate("([x, y]) => window.__demo && window.__demo.onda(x, y)", [self.x, self.y])
        alvo.first.select_option(valor)
        self.esperar(0.5)

    def tocar(self, alvo: Locator, pausa: float = 0.5) -> None:
        """Toque na tela do celular; o cursor.js desenha a onda no ponto tocado."""
        self.visivel(alvo)
        x, y = self.centro(alvo)
        self.p.touchscreen.tap(x, y)
        self.esperar(pausa)


# ---------------------------------------------------------------------------------------------------------------
# Ritmo: cada cena acompanha a narração pré-gerada.
# ---------------------------------------------------------------------------------------------------------------


class Ritmo:
    def __init__(self, gravador: Gravador, ator_ou_pagina: Callable[[], Page], cena: dict):
        self.g = gravador
        self.pagina = ator_ou_pagina
        self.cena = cena
        self.inicio = time.time()
        self.ponteiro = 0
        self.natural = inicio_natural(cena["frases"])
        self.inicio_das_frases = list(self.natural)

    def decorrido(self) -> float:
        r = self.g.relogio()
        return r.saida(time.time()) - r.saida(self.inicio)

    def _ate(self, alvo: float) -> None:
        if not self.g.no_ritmo:
            return
        while self.decorrido() < alvo:
            self.pagina().wait_for_timeout(int(min(0.2, alvo - self.decorrido() + 0.01) * 1000))

    def sincronizar(self, trecho: str) -> None:
        k = frase_da_ancora(self.cena, trecho, self.ponteiro)
        self.ponteiro = k
        self._adiar_frases_desde(k)
        self._ate(self.inicio_das_frases[k])

    def _adiar_frases_desde(self, k: int) -> None:
        atraso = self.decorrido() - self.inicio_das_frases[k]
        if atraso > 0:
            self.inicio_das_frases[k:] = [t + atraso for t in self.inicio_das_frases[k:]]

    def espera_da_fala(self) -> float:
        return self.inicio_das_frases[-1] - self.natural[-1]

    def fim(self) -> None:
        self._ate(ATRASO_FALA + self.cena["duracao"] + self.espera_da_fala() + FOLGA_FIM)


# ---------------------------------------------------------------------------------------------------------------
# As cenas e as âncoras da narração.
# ---------------------------------------------------------------------------------------------------------------

CENAS: dict[str, Callable] = {}


def exato(rotulo: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*{re.escape(rotulo)}\s*$")


def cena(id_: str):
    def registrar(f):
        CENAS[id_] = f
        return f

    return registrar


def ancoras(funcao: Callable) -> list[str]:
    trechos: list[str] = []

    def ligados_pelo_for(no: ast.For) -> dict[str, list]:
        try:
            itens = ast.literal_eval(no.iter)
        except ValueError:
            return {}
        if isinstance(no.target, ast.Name):
            return {no.target.id: list(itens)}
        if not isinstance(no.target, ast.Tuple):
            return {}
        return {
            n.id: [item[i] for item in itens]
            for i, n in enumerate(no.target.elts)
            if isinstance(n, ast.Name)
        }

    def visitar(no: ast.AST, ligados: dict[str, list]) -> None:
        if isinstance(no, ast.For):
            ligados = ligados | ligados_pelo_for(no)
        if (
            isinstance(no, ast.Call)
            and isinstance(no.func, ast.Attribute)
            and no.func.attr == "sincronizar"
            and isinstance(no.func.value, ast.Name)
            and no.func.value.id == "r"
        ):
            arg = no.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                trechos.append(arg.value)
            elif isinstance(arg, ast.Name) and arg.id in ligados:
                trechos.extend(ligados[arg.id])
            else:
                raise SystemExit(
                    f"{funcao.__name__}: âncora que a checagem não sabe ler: {ast.unparse(arg)}"
                )
        for filho in ast.iter_child_nodes(no):
            visitar(filho, ligados)

    visitar(ast.parse(inspect.getsource(funcao)), {})
    return trechos


def frase_da_ancora(cena: dict, trecho: str, desde: int) -> int:
    frases = cena["frases"]
    k = next((k for k in range(desde, len(frases)) if trecho in frases[k]["texto"]), None)
    if k is None:
        raise ValueError(
            f"cena {cena['id']}: nenhuma frase com {trecho!r} a partir da frase {desde}"
        )
    return k


def ancoras_sem_frase(narracao: dict, ids: list[str]) -> list[str]:
    cenas = {c["id"]: c for c in narracao["cenas"]}
    erros = []
    for id_ in ids:
        if id_ not in CENAS:
            continue
        k = 0
        for trecho in ancoras(CENAS[id_]):
            try:
                k = frase_da_ancora(cenas[id_], trecho, k)
            except ValueError as erro:
                erros.append(str(erro))
    return erros
