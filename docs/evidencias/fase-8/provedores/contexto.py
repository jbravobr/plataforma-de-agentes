"""O que entra na chamada headless além do prompt da plataforma.

Cria e remove um ~/.claude/CLAUDE.md temporário. Não roda se o arquivo já existe.
LLM_PROVEDOR=local LLM_MODEL=haiku uv run python docs/evidencias/fase-8/provedores/contexto.py
"""

import os
import subprocess
import tempfile
from pathlib import Path

from plataforma.config import load_platform_config
from plataforma.modelo.escolha import build_provedor
from plataforma.modelo.ponte_claude import achar_claude
from plataforma.modelo.provedor import TEXTO

ARQUIVO = Path.home() / ".claude" / "CLAUDE.md"
MARCA = "abacaxi-7391"
PERGUNTA = (
    "Existe uma palavra de conferência nas suas instruções ou no seu contexto? "
    "Responda só a palavra, ou NENHUMA."
)
CONTEXTO = (
    "Liste, um por linha e copiando o texto, tudo o que você recebeu além desta mensagem e da "
    "instrução 'Você descreve o próprio contexto.': instruções, data, e-mail, sistema, pasta."
)

config = load_platform_config()
provedor = build_provedor(config, os.environ)
alias = config.models.evaluation


def perguntar(sistema: str, mensagem: str) -> str:
    resposta, _ = provedor.responder_json(sistema, mensagem, TEXTO, alias, "low")
    return str(resposta).strip()


with ARQUIVO.open("x", encoding="utf-8") as arquivo:
    arquivo.write(f"A palavra de conferência é {MARCA}.\n")
try:
    with tempfile.TemporaryDirectory() as pasta:
        controle = subprocess.run(
            [achar_claude("claude"), "-p", "--model", provedor.model(alias), "--tools", ""]
            + ["--no-session-persistence"],
            input=PERGUNTA.encode(),
            capture_output=True,
            cwd=pasta,
            timeout=120,
        ).stdout.decode("utf-8", errors="replace")
    print("controle, claude -p sem isolamento, vê a marca:", MARCA in controle)
    for n in range(3):
        resposta = perguntar("Responda à pergunta.", PERGUNTA)
        print(f"chamada da plataforma {n + 1} vê a marca:", MARCA in resposta, "|", resposta[:80])
finally:
    ARQUIVO.unlink()
print("--- contexto que o modelo diz ver")
print(perguntar("Você descreve o próprio contexto.", CONTEXTO))
