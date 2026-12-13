import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel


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
