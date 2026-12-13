import functools
import json
import sys
from pathlib import Path

from plataforma.modelo.headless import Headless
from plataforma.modelo.ponte_claude import executar

FALSO = Path(__file__).with_name("claude_falso.py")
CLAUDE = [sys.executable, str(FALSO)]
MODELOS = {"avaliacao-padrao": "opus"}


class Roteiro:
    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.raiz = pasta / "raiz"

    def passos(self, *passos):
        (self.pasta / "roteiro.json").write_text(json.dumps(list(passos)), encoding="utf-8")

    def chamadas(self):
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(self.pasta.glob("chamada-*.json"))
        ]

    def retornos(self):
        return [
            (r["content"][0]["text"], r["isError"])
            for p in sorted(self.pasta.glob("retorno-*.json"))
            for r in [json.loads(p.read_text(encoding="utf-8"))]
        ]

    def provedor(self, env=None, **opcoes):
        transporte = functools.partial(executar, CLAUDE, self.raiz)
        return Headless(transporte, MODELOS, env or {}, **opcoes)
