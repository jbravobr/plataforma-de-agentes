import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROMPT = "sistema.txt"
FIXAS = (
    "-p",
    "--verbose",
    "--output-format",
    "stream-json",
    "--tools",
    "",
    "--strict-mcp-config",
    "--no-session-persistence",
    "--setting-sources",
    "",
    "--settings",
    '{"disableAllHooks":true}',
    "--disable-slash-commands",
)


@dataclass(frozen=True)
class Pedido:
    sistema: str
    mensagem: str
    modelo: str
    effort: str | None = None
    json_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class Chamada:
    argv: list[str]
    arquivos: dict[str, str]


@dataclass(frozen=True)
class Progresso:
    evento: dict[str, Any]


@dataclass(frozen=True)
class Resultado:
    evento: dict[str, Any]
    codigo: int | None


@dataclass(frozen=True)
class Erro:
    texto: str


Evento = Progresso | Resultado | Erro


def montar(claude: Sequence[str], pasta: Path, pedido: Pedido) -> Chamada:
    argv = [*claude, *FIXAS, "--system-prompt-file", str(pasta / PROMPT)]
    argv += ["--model", pedido.modelo]
    if pedido.effort:
        argv += ["--effort", pedido.effort]
    if pedido.json_schema is not None:
        argv += ["--json-schema", json.dumps(pedido.json_schema, ensure_ascii=False)]
    return Chamada(argv, {PROMPT: pedido.sistema})


def raiz_padrao() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["PROGRAMDATA"], "plataforma", "chamadas")
    return Path("/tmp/plataforma-chamadas")


def _texto(partes: list[bytes]) -> str:
    return b"".join(partes).decode("utf-8", errors="replace")[-2000:]


def _motivo(exc: OSError) -> str:
    return f"{type(exc).__name__}: {exc.strerror}"


def _linhas(stdout: Any) -> Iterator[Progresso | Resultado]:
    for linha in stdout:
        try:
            evento = json.loads(linha)
        except json.JSONDecodeError:
            continue
        if not isinstance(evento, dict):
            continue
        if evento.get("type") == "result":
            yield Resultado(evento, None)
        else:
            yield Progresso(evento)


def executar(claude: Sequence[str], raiz: Path, pedido: Pedido) -> Iterator[Evento]:
    try:
        raiz.mkdir(parents=True, exist_ok=True)
        temporaria = tempfile.TemporaryDirectory(dir=raiz, ignore_cleanup_errors=True)
    except OSError as exc:
        yield Erro(f"a pasta da chamada não foi criada: {_motivo(exc)}")
        return
    with temporaria as nome:
        pasta = Path(nome)
        chamada = montar(claude, pasta, pedido)
        try:
            for arquivo, conteudo in chamada.arquivos.items():
                (pasta / arquivo).write_bytes(conteudo.encode("utf-8"))
            processo = subprocess.Popen(
                chamada.argv,
                cwd=pasta,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except OSError as exc:
            yield Erro(f"o claude não iniciou: {_motivo(exc)}")
            return
        stderr: list[bytes] = []
        leitor = threading.Thread(target=lambda: stderr.append(processo.stderr.read()))
        leitor.start()
        try:
            try:
                processo.stdin.write(pedido.mensagem.encode("utf-8"))
                processo.stdin.close()
            except OSError:
                pass
            resultado: Resultado | None = None
            saida = io.TextIOWrapper(processo.stdout, encoding="utf-8", errors="replace")
            for evento in _linhas(saida):
                if isinstance(evento, Resultado):
                    resultado = evento
                else:
                    yield evento
            codigo = processo.wait()
            leitor.join()
            if resultado is None:
                yield Erro(f"o claude saiu com código {codigo} sem result: {_texto(stderr)}")
            else:
                yield Resultado(resultado.evento, codigo)
        finally:
            if processo.poll() is None:
                processo.kill()
                processo.wait()
            leitor.join()
