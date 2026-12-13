"""O servidor MCP de um passo: o streamable HTTP sem sessão, só com as ferramentas."""

import hmac
import json
import os
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, NamedTuple

from pydantic import BaseModel, ValidationError

from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.passo import Passo, Retorno
from plataforma.modelo.ponte_claude import CORPO_MAXIMO, SERVIDOR_MCP
from plataforma.modelo.provedor import ErroDoProvedor

# Acima do limite da ferramenta, o claude não mostra o texto ao modelo e o grava num arquivo do
# host. Sem a anotação, o limite é bem menor; 500 mil caracteres é o teto dela.
ANOTACAO = {"anthropic/maxResultSizeChars": 500_000}
TEXTO_MAXIMO = 400_000
VERSOES = ("2025-11-25", "2025-06-18", "2025-03-26")


class Escuta(NamedTuple):
    endereco: str
    porta: int


SO_O_HOST = Escuta("127.0.0.1", 0)


class _Pedido(BaseModel):
    id: int | str | None = None
    method: str
    params: dict[str, Any] = {}


class _Chamada(BaseModel):
    name: str
    arguments: dict[str, Any] = {}


def _cabe(retorno: Retorno) -> Retorno:
    tamanho = len(retorno.texto.encode("utf-16-le", "surrogatepass")) // 2
    if tamanho <= TEXTO_MAXIMO:
        return retorno
    return Retorno(
        f"O resultado tem {tamanho} caracteres e passa do limite de {TEXTO_MAXIMO}. "
        "Peça uma parte menor.",
        True,
    )


class _Handler(BaseHTTPRequestHandler):
    timeout = 30
    server: "ServidorMcp"

    def do_GET(self) -> None:
        self._responder(405 if self._autorizado() else 401)

    do_DELETE = do_GET

    def do_POST(self) -> None:
        if not self._autorizado():
            self._responder(401)
            return
        tamanho = self.headers.get("Content-Length", "")
        if not (tamanho.isascii() and tamanho.isdecimal()):
            self._responder(411)
            return
        if len(tamanho) > 9 or int(tamanho) > CORPO_MAXIMO:
            self._responder(413)
            return
        try:
            pedido = _Pedido.model_validate_json(self.rfile.read(int(tamanho)))
        except ValidationError:
            self._responder(400)
            return
        if pedido.id is None:
            self._responder(202)
            return
        corpo = {"jsonrpc": "2.0", "id": pedido.id, **self.server.atender(pedido)}
        self._responder(200, json.dumps(corpo).encode("ascii"))

    def _autorizado(self) -> bool:
        enviado = self.headers.get("Authorization", "").encode("utf-8", "surrogateescape")
        return hmac.compare_digest(enviado, f"Bearer {self.server.token}".encode())

    def _responder(self, status: int, corpo: bytes = b"") -> None:
        try:
            self.send_response(status)
            if corpo:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        except OSError:
            # O claude morto no meio de uma ferramenta não recebe a resposta dela.
            self.close_connection = True

    def log_message(self, *args: Any) -> None:
        pass


class ServidorMcp(ThreadingHTTPServer):
    allow_reuse_address = os.name == "posix"
    daemon_threads = True

    def __init__(self, passo: Passo, escuta: Escuta):
        self.token = secrets.token_urlsafe(32)
        self._passo = passo
        self._ferramentas = [
            {
                "name": f.nome,
                "description": f.descricao,
                "inputSchema": esquema_estrito(f.entrada),
                "_meta": ANOTACAO,
            }
            for f in passo.ferramentas
        ]
        super().__init__(escuta, _Handler)

    @property
    def url(self) -> str:
        """O claude roda no host e chega por 127.0.0.1, também quando o servidor escuta em
        outro endereço, dentro de um contêiner."""
        return f"http://127.0.0.1:{self.server_address[1]}/mcp"

    def atender(self, pedido: _Pedido) -> dict[str, Any]:
        if pedido.method == "initialize":
            pedida = pedido.params.get("protocolVersion")
            return {
                "result": {
                    "protocolVersion": pedida if pedida in VERSOES else VERSOES[0],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVIDOR_MCP, "version": "1"},
                }
            }
        if pedido.method == "ping":
            return {"result": {}}
        if pedido.method == "tools/list":
            return {"result": {"tools": self._ferramentas}}
        if pedido.method == "tools/call":
            try:
                chamada = _Chamada.model_validate(pedido.params)
            except ValidationError:
                return {"error": {"code": -32602, "message": "params inválidos"}}
            retorno = _cabe(self._passo.chamar(chamada.name, chamada.arguments))
            conteudo = [{"type": "text", "text": retorno.texto}]
            return {"result": {"content": conteudo, "isError": retorno.erro}}
        return {"error": {"code": -32601, "message": "método desconhecido"}}


@contextmanager
def servir(passo: Passo, escuta: Escuta) -> Iterator[ServidorMcp]:
    try:
        servidor = ServidorMcp(passo, escuta)
    except OSError as exc:
        raise ErroDoProvedor(
            f"o servidor MCP do passo não abriu em {escuta.endereco}:{escuta.porta}"
            f" ({type(exc).__name__})"
        ) from exc
    threading.Thread(target=servidor.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield servidor
    finally:
        servidor.shutdown()
        servidor.server_close()
