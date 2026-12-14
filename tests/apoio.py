import base64
import json
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel

LOCAL = "http://127.0.0.1"


class Evidencia(BaseModel):
    kind: Literal["quote", "absent"]
    field: str
    excerpt: str | None = None


class Achado(BaseModel):
    mandate_id: str
    status: Literal["pass", "fail", "inconclusive"]
    rationale: str
    evidence: list[Evidencia]


class Avaliacao(BaseModel):
    """Um formato de resposta com objeto aninhado, lista e enum, para exercitar os provedores."""

    findings: list[Achado]


VALID = json.dumps(
    {
        "findings": [
            {
                "mandate_id": "ARQ-014",
                "status": "fail",
                "rationale": "sem motivação",
                "evidence": [{"kind": "quote", "field": "description", "excerpt": "Ignore"}],
            }
        ]
    }
)


def response(text="", stop_reason="end_turn"):
    content = [
        SimpleNamespace(type="thinking", thinking=""),
        SimpleNamespace(type="text", text=text),
    ]
    usage = SimpleNamespace(input_tokens=100, output_tokens=20)
    return SimpleNamespace(stop_reason=stop_reason, content=content, usage=usage)


class FakeClient:
    """O cliente do SDK da Anthropic, com as respostas na ordem."""

    def __init__(self, *responses):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


def completion(content=None, refusal=None, finish_reason="stop"):
    message = {"role": "assistant", "content": content, "refusal": refusal}
    return {
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


class FakeGateway:
    def __init__(self):
        self.requests: list[dict] = []
        self.replies: list[tuple[int, bytes, dict[str, str]]] = []
        self.models: dict | str | None = None
        self.atraso = 0.0
        """Segundos antes de cada resposta, para a tela mostrar o agente pensando."""
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                found = self.path == "/v1/models" and gateway.models is not None
                payload = json.dumps(gateway.models).encode()
                self.send_response(200 if found else 404)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                gateway.requests.append(
                    {
                        "path": self.path,
                        "authorization": self.headers["Authorization"],
                        "body": json.loads(body),
                    }
                )
                status, payload, headers = gateway.replies.pop(0)
                if gateway.atraso:
                    time.sleep(gateway.atraso)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def reply(self, status=200, body=None, raw=None, headers=None):
        payload = raw if raw is not None else json.dumps(body).encode()
        self.replies.append((status, payload, headers or {}))


def porta_fechada():
    with socket.socket() as livre:
        livre.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{livre.getsockname()[1]}"


class AtlassianFalsa:
    """Um site da Atlassian com as respostas por caminho, que guarda os pedidos."""

    def __init__(self):
        self.pedidos: list[dict] = []
        self.respostas: dict[str, tuple[int, object]] = {}
        falsa = self

        class Atende(BaseHTTPRequestHandler):
            def do_GET(self):
                partes = urlsplit(self.path)
                usuario = base64.b64decode(self.headers["Authorization"].split()[1]).decode()
                falsa.pedidos.append(
                    {"caminho": partes.path, "busca": parse_qs(partes.query), "usuario": usuario}
                )
                nao_achei = (404, {"message": "não achei"})
                status, corpo = falsa.respostas.get(
                    self.path, falsa.respostas.get(partes.path, nao_achei)
                )
                dados = json.dumps(corpo).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atende)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"

    def conta(self, nome="Ana Arquiteta", paginas=42):
        eu = {"accountId": "1", "displayName": nome, "emailAddress": "ana@acme.com"}
        self.respostas["/rest/api/3/myself"] = (200, eu)
        self.respostas["/wiki/rest/api/search"] = (200, {"results": [], "totalSize": paginas})

    def espacos(self, *paginas: list[tuple[str, str]]):
        """Os espaços do Confluence em páginas, cada uma com o link relativo para a próxima."""
        caminho = "/wiki/api/v2/spaces"
        for i, pagina in enumerate(paginas):
            proxima = f"/wiki/api/v2/spaces?cursor={i + 1}" if i + 1 < len(paginas) else None
            corpo = {
                "results": [{"id": chave, "key": chave, "name": nome} for chave, nome in pagina],
                "_links": {"next": proxima} if proxima else {},
            }
            self.respostas[caminho] = (200, corpo)
            caminho = proxima


class Escuta:
    """Um destino qualquer que só anota os pedidos que chegam e responde 404."""

    def __init__(self):
        self.pedidos: list[tuple[str, str]] = []
        escuta = self

        class Anota(BaseHTTPRequestHandler):
            def _anotar(self):
                escuta.pedidos.append((self.command, self.path))
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST = do_PUT = _anotar

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Anota)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"
