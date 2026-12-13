"""Reproduz os tres fins anormais do claude falso nos dois transportes, nos dois modos."""

import io
import os
import sys
import tempfile
import time
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace

TESTS = Path(sys.argv[1])
sys.path.insert(0, str(TESTS))

from roteiro_claude import CLAUDE, MODELOS, Roteiro  # noqa: E402
from test_executar_agente import CONECTADO, ENTREGAR, FIM, LER, ferramentas, porta_livre  # noqa: E402
from test_headless import INIT, result  # noqa: E402
from test_ponte import Subida  # noqa: E402

from plataforma.modelo.headless import Headless  # noqa: E402
from plataforma.modelo.medidor import cobrar  # noqa: E402
from plataforma.modelo.ponte_claude import Ponte  # noqa: E402
from plataforma.modelo.provedor import TEXTO  # noqa: E402
from plataforma.modelo.servidor_mcp import Escuta  # noqa: E402
from plataforma.modelo.transporte_local import TransporteLocal  # noqa: E402
from plataforma.runs.worker import Worker  # noqa: E402

ALIAS = "avaliacao-padrao"


class Fila:
    def __init__(self):
        run = SimpleNamespace(
            id="run-1", thread_id="t-1", job=SimpleNamespace(kind="agent"), usage=None
        )
        self._claim = SimpleNamespace(run=run, attempt=1)

    def reap_expired(self):
        return []

    def claim(self):
        return self._claim

    def finish(self, claim, outcome):
        self.outcome = outcome
        return True


def rodar(transporte_nome, modo, passo):
    pasta = Path(tempfile.mkdtemp())
    os.environ["CLAUDE_FALSO"] = str(pasta)
    roteiro = Roteiro(pasta)
    roteiro.passos(passo)
    erro_ponte = io.StringIO()
    subida = None
    if transporte_nome == "local":
        headless = Headless(
            TransporteLocal(CLAUDE, roteiro.raiz, 2.0), MODELOS, {}, espera_do_result=1.0
        )
    else:
        porta = porta_livre()
        subida = Subida(
            Ponte(CLAUDE, roteiro.raiz, "segredo", limite=2, prazo=2.0, portas_mcp={porta})
        )
        headless = Headless(
            subida.transporte(), MODELOS, {}, Escuta("127.0.0.1", porta), espera_do_result=1.0
        )
    saida = {}

    def handler(claim):
        cobrar(ALIAS)
        if modo == "json":
            saida["retorno"] = headless.responder_json("s", "m", TEXTO, ALIAS, None)
        else:
            saida["retorno"] = headless.executar_agente("s", "m", ferramentas(), ALIAS, None, None)
        from plataforma.runs.types import Succeeded

        return Succeeded()

    fila = Fila()
    inicio = time.monotonic()
    with redirect_stderr(erro_ponte):
        Worker(fila, {"agent": handler}, heartbeat_every=60).run_once()
        if subida:
            subida.parar()
    duracao = time.monotonic() - inicio
    return fila.outcome, saida.get("retorno"), duracao, erro_ponte.getvalue()


CASOS = {
    "json": {
        "a) result e trava": {"linhas": [result(texto="ok")], "dorme": 30},
        "b) trava sem result": {"linhas": [INIT], "dorme": 30},
        "c) sai 1 sem result": {"linhas": [INIT], "stderr": "caiu", "codigo": 1},
    },
    "agente-depois-da-entrega": {
        "a) result e trava": {"linhas": [CONECTADO, ENTREGAR, FIM], "dorme": 30},
        "b) trava sem result": {"linhas": [CONECTADO, ENTREGAR], "dorme": 30},
        "c) sai 1 sem result": {"linhas": [CONECTADO, ENTREGAR], "stderr": "caiu", "codigo": 1},
    },
    "agente-sem-entrega": {
        "a) result e trava": {"linhas": [CONECTADO, LER, FIM], "dorme": 30},
        "b) trava sem result": {"linhas": [CONECTADO, LER], "dorme": 30},
        "c) sai 1 sem result": {"linhas": [CONECTADO, LER], "stderr": "caiu", "codigo": 1},
    },
}

import logging  # noqa: E402

registros = []


class Coletor(logging.Handler):
    def emit(self, record):
        registros.append(record)


logging.getLogger("plataforma").addHandler(Coletor())
logging.getLogger("plataforma").setLevel(logging.INFO)

for modo, casos in CASOS.items():
    for nome, passo in casos.items():
        for transporte in ("local", "ponte"):
            registros.clear()
            outcome, retorno, duracao, stderr = rodar(transporte, modo, passo)
            causa = [
                f"{r.getMessage()}: {getattr(r, 'cause', None)}"
                for r in registros
                if r.levelno >= logging.WARNING
            ]
            print(f"[{modo}] {nome} via {transporte} ({duracao:.1f} s)")
            print(f"    outcome gravado: {outcome!r}")
            print(f"    retorno do provedor: {retorno!r}")
            print(f"    avisos no log do worker: {causa}")
            print(f"    stderr da ponte: {stderr!r}")
