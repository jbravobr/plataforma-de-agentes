import json
import re
from collections import Counter
from enum import StrEnum
from typing import Any

import pytest
from apoio import VALID, Avaliacao, completion
from pydantic import BaseModel, ConfigDict, Field, RootModel

from plataforma.modelo import gateway_openai
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.gateway import anthropic_client
from plataforma.modelo.gateway_openai import GatewayOpenAI, openai_client
from plataforma.modelo.provedor import TEXTO, ErroDoProvedor, Refused, formato_json
from plataforma.modelo.tipos import ConfigError, Usage

SCHEMAS = [Avaliacao]
MAPA = {"rapido": "modelo-rapido"}


def provedor(fake, modelos=MAPA):
    return GatewayOpenAI(openai_client(fake.url, "chave"), modelos, max_tokens=1000)


def avaliar(fake, effort="high"):
    return provedor(fake).responder_json(
        "Você revisa.", "Avalie o card.", formato_json(Avaliacao), "rapido", effort
    )


def test_the_openai_gateway_gets_the_strict_schema_of_the_answer(fake):
    fake.reply(body=completion(VALID))

    answer, usage = avaliar(fake)

    assert isinstance(answer, Avaliacao)
    assert usage == Usage(input_tokens=100, output_tokens=20)
    [request] = fake.requests
    assert request["path"] == "/v1/chat/completions"
    assert request["authorization"] == "Bearer chave"
    body = request["body"]
    assert (body["model"], body["reasoning_effort"]) == ("modelo-rapido", "high")
    assert body["max_completion_tokens"] == 1000
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"] == "Você revisa."
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "Avaliacao",
            "schema": esquema_estrito(Avaliacao),
            "strict": True,
        },
    }


def test_no_effort_sends_none(fake):
    fake.reply(body=completion(VALID))

    avaliar(fake, effort=None)

    assert "reasoning_effort" not in fake.requests[0]["body"]


def test_a_level_outside_the_map_is_a_config_error(fake):
    with pytest.raises(ConfigError, match="'forte'"):
        provedor(fake).model("forte")


def test_the_repair_resends_the_answer_as_the_assistant_turn(fake):
    fake.reply(body=completion("não é json"))
    fake.reply(body=completion(VALID))

    answer, usage = avaliar(fake)

    assert isinstance(answer, Avaliacao)
    assert usage == Usage(input_tokens=200, output_tokens=40)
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

    answer, _ = avaliar(fake)

    assert isinstance(answer, Refused)
    assert len(fake.requests) == 1


def test_text_mode_sends_no_response_format(fake):
    fake.reply(body=completion("qualquer texto"))

    answer, _ = provedor(fake).responder_json("s", "m", TEXTO, "rapido", None)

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
def test_a_gateway_failure_is_a_provider_error(fake, status, raw, message):
    fake.reply(status, raw=raw)

    with pytest.raises(ErroDoProvedor, match=message):
        avaliar(fake)


def test_a_null_content_goes_to_the_repair_without_an_empty_turn(fake):
    fake.reply(body=completion(None))
    fake.reply(body=completion(VALID))

    answer, _ = avaliar(fake)

    assert isinstance(answer, Avaliacao)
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

    answer, usage = provedor(fake).responder_json("s", "m", TEXTO, "rapido", None)

    assert answer == "ok"
    assert usage == Usage(input_tokens=100, output_tokens=20)
    assert slept == waits


@pytest.mark.parametrize(("status", "calls"), [(503, 3), (400, 1), (401, 1)])
def test_only_a_passing_failure_is_tried_again(fake, monkeypatch, status, calls):
    monkeypatch.setattr(gateway_openai.time, "sleep", lambda seconds: None)
    for _ in range(3):
        fake.reply(status, raw=b"{}")

    with pytest.raises(ErroDoProvedor, match=f"respondeu {status}") as caught:
        provedor(fake).responder_json("s", "m", TEXTO, "rapido", None)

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
        provedor(fake).responder_json("s", "m", TEXTO, "rapido", None)

    assert str(caught.value) == "o gateway respondeu 400"
    assert caught.value.detalhe == detail


def test_an_empty_refusal_with_an_answer_is_the_answer(fake):
    fake.reply(body=completion(VALID, refusal=""))

    answer, _ = avaliar(fake)

    assert isinstance(answer, Avaliacao)


@pytest.mark.parametrize(
    ("url", "chave"),
    [
        ("", "k"),
        ("  ", "k"),
        ("http://gw", ""),
        ("http://gw", "  "),
        ("http://gw", "sk-SEGREDO\u200b"),
        ("http://gw", "sk-SEGREDO\nresto"),
        ("http://gw", "sk-SEGREDO\x00"),
        ("http://gw", "sk-SEGREDOé"),
    ],
)
def test_the_openai_client_needs_a_printable_ascii_key_and_a_url(url, chave):
    with pytest.raises(ConfigError) as caught:
        openai_client(url, chave)

    assert "SEGREDO" not in str(caught.value)


def test_the_openai_client_trims_and_waits_5_seconds_to_connect():
    client = openai_client(" http://gw ", " k ")

    assert (client.timeout.connect, client.timeout.read) == (5.0, 600.0)
    assert client.headers["Authorization"] == "Bearer k"
    assert str(client.base_url) == "http://gw"


BAD_URLS = [
    *("gw:4000", "gw", "ftp://gw", "http://", "http://u:senha@gw:porta"),
    *("http://gw/v1", "https://u:senha@gw/api/v1/"),
]


def test_a_url_with_a_credential_would_replace_the_key_and_is_refused():
    with pytest.raises(ConfigError, match="usuário e senha") as caught:
        openai_client("https://ana:senha@gw", "k")

    assert "senha@" not in str(caught.value) and "ana" not in str(caught.value)


@pytest.mark.parametrize("client", [openai_client, anthropic_client])
@pytest.mark.parametrize("url", BAD_URLS)
def test_a_bad_base_url_is_a_config_error_without_the_credential(client, url):
    with pytest.raises(ConfigError, match="URL do gateway") as caught:
        client(url, "k")

    assert "senha@" not in str(caught.value) and "u:" not in str(caught.value)


def test_no_connection_is_a_provider_error(fake):
    fake.server.shutdown()
    fake.server.server_close()

    with pytest.raises(ErroDoProvedor) as caught:
        avaliar(fake)

    assert re.match(
        rf"sem conexão com {re.escape(fake.url)} \(ConnectError: .+\)", str(caught.value)
    )


def test_a_redirect_is_an_error_and_is_not_followed(fake):
    fake.reply(307, raw=b"{}", headers={"Location": "/outro"})
    fake.reply(body=completion("do destino"))

    with pytest.raises(ErroDoProvedor, match="respondeu 307"):
        provedor(fake).responder_json("s", "m", TEXTO, "rapido", None)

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
