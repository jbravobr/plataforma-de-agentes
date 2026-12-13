import json
import logging
import re
import threading
from collections import Counter
from enum import StrEnum
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import anthropic
import httpx
import pytest
import typer
from builders import mandate, snapshot
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, RootModel
from test_llm_evaluator import VALID

from plataforma.api.errors import _status_and_code, install_error_handlers, install_request_context
from plataforma.builder.assistant import BuilderReply
from plataforma.cli.common import EXIT_ERROR, boundary
from plataforma.config import ConfigError, ModelsConfig
from plataforma.evaluation.llm import LlmEvaluator
from plataforma.evaluation.ports import Claims, EvaluatorFailure, Usage
from plataforma.evaluation.prompt import ModelOutput
from plataforma.generators.adr import AdrDraft
from plataforma.generators.diagrams import DIAGRAM_TYPES
from plataforma.generators.dr import DrDraft
from plataforma.modelo import gateway_openai
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.gateway import anthropic_client
from plataforma.modelo.gateway_openai import GatewayOpenAI, openai_client
from plataforma.modelo.provedor import TEXTO, ErroDoProvedor, Pergunta
from plataforma.proposals.prompt import ProposalOutput
from plataforma.runs.worker import log_failure

SNAP = snapshot("PSR-1")
MANDATES = [mandate("ARQ-014", version=3)]
SCHEMAS = [ModelOutput, ProposalOutput, AdrDraft, DrDraft, BuilderReply, *DIAGRAM_TYPES.values()]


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


@pytest.fixture
def fake():
    gateway = FakeGateway()
    thread = threading.Thread(target=gateway.server.serve_forever, daemon=True)
    thread.start()
    yield gateway
    gateway.server.shutdown()
    gateway.server.server_close()


def provedor(fake, env=None):
    env = {"LLM_BASE_URL": fake.url, "LLM_API_KEY": "chave", **(env or {})}
    return GatewayOpenAI(
        openai_client(env), ModelsConfig(evaluation="avaliacao"), env, max_tokens=1000
    )


def evaluator(fake, env=None, effort="high"):
    question = Pergunta(
        provedor(fake, env), system="Você revisa.", alias="avaliacao", effort=effort
    )
    return LlmEvaluator(question, prompt_version="teste@v1")


def test_the_evaluator_asks_the_openai_gateway_for_its_strict_schema(fake):
    fake.reply(body=completion(VALID))

    result = evaluator(fake).evaluate(SNAP, MANDATES)

    assert isinstance(result, Claims)
    assert result.usage == Usage(input_tokens=100, output_tokens=20)
    [request] = fake.requests
    assert request["path"] == "/v1/chat/completions"
    assert request["authorization"] == "Bearer chave"
    body = request["body"]
    assert (body["model"], body["reasoning_effort"]) == ("avaliacao", "high")
    assert body["max_completion_tokens"] == 1000
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"] == "Você revisa."
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "ModelOutput",
            "schema": esquema_estrito(ModelOutput),
            "strict": True,
        },
    }


def test_llm_model_wins_over_the_alias_and_no_effort_sends_none(fake):
    fake.reply(body=completion(VALID))

    evaluator(fake, {"LLM_MODEL": "gpt-x"}, effort=None).evaluate(SNAP, MANDATES)

    body = fake.requests[0]["body"]
    assert body["model"] == "gpt-x"
    assert "reasoning_effort" not in body


def test_the_repair_resends_the_answer_as_the_assistant_turn(fake):
    fake.reply(body=completion("não é json"))
    fake.reply(body=completion(VALID))

    result = evaluator(fake).evaluate(SNAP, MANDATES)

    assert isinstance(result, Claims)
    assert result.usage == Usage(input_tokens=200, output_tokens=40)
    first, repair = (request["body"]["messages"] for request in fake.requests)
    assert [m["role"] for m in repair] == ["system", "user", "assistant", "user"]
    assert repair[:2] == first
    assert repair[2]["content"] == "não é json"


@pytest.mark.parametrize(
    "reply",
    [completion(refusal="não posso"), completion("", finish_reason="content_filter")],
)
def test_a_refusal_is_a_refusal(fake, reply):
    fake.reply(body=reply)

    result = evaluator(fake).evaluate(SNAP, MANDATES)

    assert isinstance(result, EvaluatorFailure) and result.reason == "llm_refusal"
    assert len(fake.requests) == 1


def test_text_mode_sends_no_response_format(fake):
    fake.reply(body=completion("qualquer texto"))

    answer, _ = provedor(fake).responder_json("s", "m", TEXTO, "avaliacao", None)

    assert answer == "qualquer texto"
    assert "response_format" not in fake.requests[0]["body"]


@pytest.mark.parametrize(
    "status, raw, message",
    [
        (401, b"{}", "respondeu 401"),
        (200, b"<html>", "formato openai"),
        (200, b"{}", "formato openai"),
        (307, b"{}", "respondeu 307"),
        (200, json.dumps({**completion(VALID), "choices": []}).encode(), "formato openai"),
    ],
)
def test_a_gateway_failure_is_a_provider_error_that_runs_record_as_llm_error(
    fake, status, raw, message, caplog
):
    fake.reply(status, raw=raw)

    with pytest.raises(ErroDoProvedor, match=message) as caught:
        evaluator(fake).evaluate(SNAP, MANDATES)

    assert log_failure(caught.value) == "llm_error"
    assert message in caplog.records[-1].cause


def test_a_null_content_goes_to_the_repair_without_an_empty_turn(fake):
    fake.reply(body=completion(None))
    fake.reply(body=completion(VALID))

    result = evaluator(fake).evaluate(SNAP, MANDATES)

    assert isinstance(result, Claims)
    turns = fake.requests[1]["body"]["messages"]
    assert turns[2] == {"role": "assistant", "content": "(resposta vazia)"}


@pytest.mark.parametrize(
    ("status", "headers", "waits"),
    [
        (429, {}, [0.5, 1.0]),
        (503, {"Retry-After": "7"}, [7.0, 7.0]),
        (500, {"Retry-After": "3600"}, [0.5, 1.0]),
        (429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, [0.5, 1.0]),
        (429, {"Retry-After": "nan"}, [0.5, 1.0]),
        (429, {"Retry-After": "-1"}, [0.5, 1.0]),
    ],
)
def test_a_passing_failure_is_tried_again_twice(fake, monkeypatch, status, headers, waits):
    slept = []
    monkeypatch.setattr(gateway_openai.time, "sleep", slept.append)
    fake.reply(status, raw=b"{}", headers=headers)
    fake.reply(status, raw=b"{}", headers=headers)
    fake.reply(body=completion("ok"))

    answer, usage = provedor(fake).responder_json("s", "m", TEXTO, "avaliacao", None)

    assert answer == "ok"
    assert usage == Usage(input_tokens=100, output_tokens=20)
    assert slept == waits


@pytest.mark.parametrize(("status", "calls"), [(503, 3), (400, 1), (401, 1)])
def test_only_a_passing_failure_is_tried_again(fake, monkeypatch, status, calls):
    monkeypatch.setattr(gateway_openai.time, "sleep", lambda seconds: None)
    for _ in range(3):
        fake.reply(status, raw=b"{}")

    with pytest.raises(ErroDoProvedor, match=f"respondeu {status}") as caught:
        provedor(fake).responder_json("s", "m", TEXTO, "avaliacao", None)

    assert caught.value.status == status
    assert len(fake.requests) == calls


@pytest.mark.parametrize(
    ("raw", "detail"),
    [
        (b'{"error": {"message": "modelo inexistente"}}', "modelo inexistente"),
        (b'{"error": "texto solto"}', None),
        (b"<html>", None),
        (b"[1]", None),
    ],
)
def test_the_gateway_message_stays_out_of_the_error_text(fake, raw, detail):
    fake.reply(400, raw=raw)

    with pytest.raises(ErroDoProvedor) as caught:
        provedor(fake).responder_json("s", "m", TEXTO, "avaliacao", None)

    assert str(caught.value) == "o gateway respondeu 400"
    assert caught.value.detalhe == detail


def test_an_empty_refusal_with_an_answer_is_the_answer(fake):
    fake.reply(body=completion(VALID, refusal=""))

    assert isinstance(evaluator(fake).evaluate(SNAP, MANDATES), Claims)


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"LLM_BASE_URL": "http://gw"},
        {"LLM_API_KEY": "k"},
        {"LLM_BASE_URL": "  ", "LLM_API_KEY": "k"},
        {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "  "},
        {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "sk-SEGREDO\u200b"},
        {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "sk-SEGREDO\nresto"},
        {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "sk-SEGREDO\x00"},
        {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "sk-SEGREDOé"},
    ],
)
def test_the_openai_client_needs_a_printable_ascii_key_and_a_url(env):
    with pytest.raises(ConfigError) as caught:
        openai_client(env)

    assert "SEGREDO" not in str(caught.value)


def test_the_openai_client_trims_and_waits_5_seconds_to_connect():
    client = openai_client({"LLM_BASE_URL": " http://gw ", "LLM_API_KEY": " k "})

    assert (client.timeout.connect, client.timeout.read) == (5.0, 600.0)
    assert client.headers["Authorization"] == "Bearer k"
    assert str(client.base_url) == "http://gw"


BAD_URLS = [
    *("gw:4000", "gw", "ftp://gw", "http://", "http://u:senha@gw:porta"),
    *("http://gw/v1", "https://u:senha@gw/api/v1/"),
]


def test_a_url_with_a_credential_would_replace_the_key_and_is_refused():
    with pytest.raises(ConfigError, match="LLM_BASE_URL") as caught:
        openai_client({"LLM_BASE_URL": "https://ana:senha@gw", "LLM_API_KEY": "k"})

    assert "senha" not in str(caught.value) and "ana" not in str(caught.value)


@pytest.mark.parametrize("client", [openai_client, anthropic_client])
@pytest.mark.parametrize("url", BAD_URLS)
def test_a_bad_base_url_is_a_config_error_without_the_credential(client, url):
    with pytest.raises(ConfigError, match="LLM_BASE_URL") as caught:
        client({"LLM_BASE_URL": url, "LLM_API_KEY": "k"})

    assert "senha" not in str(caught.value)


def test_no_connection_is_a_provider_error(fake):
    fake.server.shutdown()
    fake.server.server_close()

    with pytest.raises(ErroDoProvedor) as caught:
        evaluator(fake).evaluate(SNAP, MANDATES)

    assert re.match(
        rf"sem conexão com {re.escape(fake.url)} \(ConnectError: .+\)", str(caught.value)
    )


def test_a_redirect_is_an_error_and_is_not_followed(fake):
    fake.reply(307, raw=b"{}", headers={"Location": "/outro"})
    fake.reply(body=completion("do destino"))

    with pytest.raises(ErroDoProvedor, match="respondeu 307"):
        provedor(fake).responder_json("s", "m", TEXTO, "avaliacao", None)

    assert [request["path"] for request in fake.requests] == ["/v1/chat/completions"]


def nodes(schema):
    if isinstance(schema, dict):
        yield schema
        for key, value in schema.items():
            if key in ("properties", "$defs"):
                for sub in value.values():
                    yield from nodes(sub)
            else:
                yield from nodes(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from nodes(item)


@pytest.mark.parametrize("shape", SCHEMAS, ids=lambda shape: shape.__name__)
def test_every_consumer_schema_becomes_strict(shape):
    schema = esquema_estrito(shape)
    allowed = set(KEPT_WORDS)

    assert schema["type"] == "object"
    for node in nodes(schema):
        assert set(node) <= allowed
        if "properties" in node:
            assert node["required"] == list(node["properties"])
            assert node["additionalProperties"] is False
        elif node.get("type") == "object":
            pytest.fail(f"objeto sem properties: {node}")
    original = shape.model_json_schema()
    unions = [
        len(n.get("anyOf") or n["oneOf"]) for n in nodes(original) if {"anyOf", "oneOf"} & set(n)
    ]
    assert [len(n["anyOf"]) for n in nodes(schema) if "anyOf" in n] == unions
    kept = set(KEPT_WORDS) - {
        *("anyOf", "properties", "required", "additionalProperties", "items", "$defs")
    }
    assert words(schema, kept) == words(original, kept)


KEPT_WORDS = (
    *("type", "description", "title", "enum", "const", "$ref", "pattern", "format"),
    *("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"),
    *("minItems", "maxItems", "properties", "required", "additionalProperties"),
    *("anyOf", "items", "$defs"),
)


def words(schema, wanted):
    return Counter(
        (key, json.dumps(node[key], sort_keys=True))
        for node in nodes(schema)
        for key in node
        if key in wanted
    )


def test_a_provider_error_is_llm_error_in_the_api_and_exit_2_in_the_cli():
    error = ErroDoProvedor("o gateway respondeu 500")

    assert _status_and_code(error) == (502, "llm_error")
    with pytest.raises(typer.Exit) as exited, boundary():
        raise error
    assert exited.value.exit_code == EXIT_ERROR


@pytest.mark.parametrize(
    "erro",
    [
        ErroDoProvedor("o claude saiu com código 1 sem result: C:\\Users\\fulano\\segredo"),
        anthropic.APIConnectionError(
            message="segredo do gateway", request=httpx.Request("GET", "http://x")
        ),
    ],
)
def test_the_api_hides_the_provider_detail_and_the_log_keeps_it(erro, caplog):
    app = FastAPI()
    install_request_context(app)
    install_error_handlers(app)

    @app.get("/falha")
    def falha():
        raise erro

    with caplog.at_level(logging.WARNING), TestClient(app) as cliente:
        resposta = cliente.get("/falha")

    corpo = resposta.json()
    assert (resposta.status_code, corpo["code"]) == (502, "llm_error")
    assert corpo["message"] == "o modelo de linguagem não respondeu"
    assert "segredo" not in resposta.text
    (registro,) = [r for r in caplog.records if r.getMessage() == "o provedor de modelo falhou"]
    assert (registro.request_id, registro.error) == (corpo["request_id"], type(erro).__name__)
    detalhe = getattr(registro, "cause", "")
    assert ("segredo" in detalhe) is isinstance(erro, ErroDoProvedor)


class _Sub(BaseModel):
    a: int


class _RefWithDescription(BaseModel):
    sub: _Sub = Field(description="um sub")


class _Map(BaseModel):
    mapa: dict[str, int]


class _Pair(BaseModel):
    par: tuple[int, int]


class _Uri(BaseModel):
    url: str = Field(json_schema_extra={"format": "uri"})


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")
    a: int


_List = RootModel[list[int]]


class _Node(BaseModel):
    filhos: list["_Node"]


class _Anything(BaseModel):
    valor: Any


class _AnyItem(BaseModel):
    valores: list[Any]


class _Color(StrEnum):
    BLUE = "azul"


class _Defaults(BaseModel):
    cor: _Color = _Color.BLUE
    sub: _Sub = _Sub(a=1)


def test_a_default_beside_a_ref_is_dropped():
    properties = esquema_estrito(_Defaults)["properties"]

    assert properties == {"cor": {"$ref": "#/$defs/_Color"}, "sub": {"$ref": "#/$defs/_Sub"}}


@pytest.mark.parametrize(
    "shape, problem",
    [
        (_RefWithDescription, "$ref com outras chaves"),
        (_Map, "objeto sem properties"),
        (_Pair, "prefixItems"),
        (_Uri, "format='uri'"),
        (_Open, "additionalProperties=True"),
        (_List, "a raiz não é um objeto"),
        (RootModel[_Sub | _Map], "a raiz não é um objeto"),
        (RootModel[_Sub], "a raiz não é um objeto"),
        (_Node, "a raiz não é um objeto"),
        (_Anything, "_Anything/valor: nó sem type"),
        (_AnyItem, "_AnyItem/valores/items: nó sem type"),
    ],
)
def test_a_schema_the_strict_mode_does_not_take_fails_where_it_is_built(shape, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        esquema_estrito(shape)
