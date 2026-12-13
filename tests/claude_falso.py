import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PULSO = """
import os, sys, time
open(sys.argv[1] + ".pid", "w").write(str(os.getpid()))
for n in range(400):
    open(sys.argv[1], "w").write(str(n))
    time.sleep(0.05)
"""


def chamar_ferramenta(nome, argumentos):
    """Um tools/call no servidor do --mcp-config, com a resposta guardada no roteiro."""
    config = json.loads(Path(sys.argv[sys.argv.index("--mcp-config") + 1]).read_text())
    servidor = config["mcpServers"]["passo"]
    corpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
    corpo["params"] = {"name": nome, "arguments": argumentos}
    pedido = urllib.request.Request(
        servidor["url"], json.dumps(corpo).encode(), servidor["headers"], method="POST"
    )
    with urllib.request.urlopen(pedido) as resposta:
        resultado = json.loads(resposta.read())["result"]
    n = len(list(roteiro.glob("retorno-*.json")))
    (roteiro / f"retorno-{n}.json").write_text(json.dumps(resultado), encoding="utf-8")


if sys.argv[1:] == ["--version"]:
    print("9.9.9 (Claude Falso)")
    sys.exit()
roteiro = Path(os.environ["CLAUDE_FALSO"])
passos = json.loads((roteiro / "roteiro.json").read_text(encoding="utf-8"))
n = len(list(roteiro.glob("chamada-*.json")))
passo = passos[n]
if passo.get("nao_le_stdin"):
    sys.stderr.write(passo["stderr"])
    sys.exit(1)
pasta = Path.cwd()
(roteiro / f"chamada-{n}.json").write_text(
    json.dumps(
        {
            "argv": sys.argv[1:],
            "cwd": str(pasta),
            "chave": os.environ.get("ANTHROPIC_API_KEY"),
            "sem_anexos": os.environ.get("CLAUDE_CODE_DISABLE_ATTACHMENTS"),
            "stdin": sys.stdin.buffer.read().decode("utf-8"),
            "arquivos": {p.name: p.read_bytes().decode("utf-8") for p in pasta.iterdir()},
        },
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
if passo.get("bytes_invalidos"):
    sys.stdout.buffer.write(b'{"type": "assistant", "texto": "\xff\xfe"}\n')
for linha in passo.get("linhas", []):
    if isinstance(linha, dict) and "chama" in linha:
        chamar_ferramenta(linha["chama"], linha["argumentos"])
        continue
    sys.stdout.write((linha if isinstance(linha, str) else json.dumps(linha)) + "\n")
    sys.stdout.flush()
    time.sleep(passo.get("intervalo", 0))
if passo.get("filho"):
    subprocess.Popen(
        [sys.executable, "-c", PULSO, str(roteiro / "pulso")],
        cwd=roteiro,
        start_new_session=passo.get("solto", False),
    )
time.sleep(passo.get("dorme", 0))
sys.stderr.write(passo.get("stderr", ""))
sys.exit(passo.get("codigo", 0))
