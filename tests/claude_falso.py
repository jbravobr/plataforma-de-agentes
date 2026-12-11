import json
import os
import sys
import time
from pathlib import Path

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
    sys.stdout.write((linha if isinstance(linha, str) else json.dumps(linha)) + "\n")
sys.stdout.flush()
time.sleep(passo.get("dorme", 0))
sys.stderr.write(passo.get("stderr", ""))
sys.exit(passo.get("codigo", 0))
