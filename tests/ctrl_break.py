import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from roteiro_claude import CLAUDE

from plataforma.modelo.ponte_claude import Pedido
from plataforma.modelo.transporte_ponte import TransportePonte, ponte_client

SUBIR = """
import sys
from plataforma.modelo import ponte_claude
real = ponte_claude.Ponte
ponte_claude.Ponte = lambda **opcoes: real(**{**opcoes, "claude": sys.argv[2:]})
ponte_claude.main(["--porta", "0", "--claude", sys.executable, "--raiz", sys.argv[1]])
"""

pasta, saida = map(Path, sys.argv[1:])
ponte = subprocess.Popen(
    [sys.executable, "-X", "utf8", "-c", SUBIR, str(pasta / "raiz"), *CLAUDE],
    stdout=subprocess.PIPE,
    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
)
try:
    endereco = ponte.stdout.readline().decode().removeprefix("Endereço: ").strip()
    token = ponte.stdout.readline().decode().removeprefix("Token: ").strip()
    with ponte_client(endereco, token) as cliente:
        eventos = TransportePonte(cliente)(Pedido("s", "m", "opus"))
        next(eventos)
        os.kill(ponte.pid, signal.CTRL_BREAK_EVENT)
        codigo = ponte.wait(15)
        eventos.close()
finally:
    ponte.kill()
    ponte.wait()
    ponte.stdout.close()
pastas = [p.name for p in (pasta / "raiz").iterdir()]
saida.write_text(json.dumps({"codigo": codigo, "pastas": pastas}), encoding="utf-8")
