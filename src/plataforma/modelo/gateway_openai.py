import time
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from plataforma.modelo.conexao import cause_text, origin
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.gateway import chave_do_gateway, resolve_model, url_do_gateway
from plataforma.modelo.passo import ChamadaDeFerramenta, Retornos, Turno, conduzir
from plataforma.modelo.provedor import (
    Answer,
    Desfecho,
    ErroDoProvedor,
    Ferramenta,
    Formato,
    Reply,
    T,
    with_one_repair,
)
from plataforma.modelo.tipos import Effort, Usage

TENTATIVAS = 3
PASSAGEIROS = {408, 409, 429}


class _Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class _Function(BaseModel):
    name: str
    arguments: str


class _ToolCall(BaseModel):
    id: str
    function: _Function


class _Message(BaseModel):
    content: str | None = None
    refusal: str | None = None
    tool_calls: list[_ToolCall] | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Completion(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    usage: _Usage


class _Model(BaseModel):
    id: str


class _Models(BaseModel):
    data: list[_Model]


class _Error(BaseModel):
    message: str


class _Failure(BaseModel):
    error: _Error


def _detalhe(body: bytes) -> str | None:
    try:
        return _Failure.model_validate_json(body).error.message
    except ValidationError:
        return None


def _espera(response: httpx.Response, tentativa: int) -> float:
    try:
        pedida = float(response.headers.get("Retry-After", ""))
    except ValueError:
        pedida = 0.0
    return pedida if 0 < pedida <= 60 else 0.5 * 2**tentativa


def _completion(body: bytes) -> _Completion:
    try:
        return _Completion.model_validate_json(body)
    except ValidationError as exc:
        raise ErroDoProvedor("a resposta do gateway não está no formato openai") from exc


def _reply(completion: _Completion) -> Reply:
    choice = completion.choices[0]
    usage = Usage(
        input_tokens=completion.usage.prompt_tokens,
        output_tokens=completion.usage.completion_tokens,
    )
    text = choice.message.content or ""
    refused = bool(choice.message.refusal) or choice.finish_reason == "content_filter"
    return Reply(text, refused, usage, text or "(resposta vazia)")


def _turno(completion: _Completion) -> Turno:
    message = completion.choices[0].message
    calls = message.tool_calls or []
    tool_calls = [
        {"id": c.id, "type": "function", "function": c.function.model_dump()} for c in calls
    ]
    return Turno(
        _reply(completion),
        {"role": "assistant", "content": message.content, "tool_calls": tool_calls},
        [ChamadaDeFerramenta(c.id, c.function.name, c.function.arguments) for c in calls],
    )


def _resultados(retornos: Retornos) -> list[dict[str, Any]]:
    return [
        {"role": "tool", "tool_call_id": chamada.id, "content": retorno.texto}
        for chamada, retorno in retornos
    ]


def _response_format(formato: Formato[Any]) -> dict[str, Any]:
    if formato.schema is None:
        return {}
    return {
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": formato.schema.__name__,
                "schema": esquema_estrito(formato.schema),
                "strict": True,
            },
        }
    }


class GatewayOpenAI:
    def __init__(self, http: httpx.Client, modelos: Mapping[str, str], *, max_tokens: int):
        self.http = http
        self._modelos = dict(modelos)
        self._max_tokens = max_tokens

    def model(self, alias: str) -> str:
        return resolve_model(self._modelos, alias)

    def destino(self) -> str:
        return origin(self.http.base_url)

    def listar(self) -> list[str]:
        response = self._send("GET", "/v1/models")
        if not response.is_success:
            raise ErroDoProvedor(
                f"o gateway respondeu {response.status_code}", status=response.status_code
            )
        try:
            return [model.id for model in _Models.model_validate_json(response.content).data]
        except ValidationError as exc:
            raise ErroDoProvedor("a lista de modelos não está no formato openai") from exc

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]:
        request = {**self._fixos(alias, effort), **_response_format(formato)}

        def send(messages: list[dict[str, Any]]) -> Reply:
            return _reply(self._completar(request, system, messages))

        return with_one_repair(send, message, formato.validar, alias)

    def executar_agente(
        self,
        system: str,
        message: str,
        ferramentas: Sequence[Ferramenta],
        alias: str,
        effort: Effort | None,
        limite: float | None,
    ) -> tuple[Desfecho, Usage]:
        tools = [
            {
                "type": "function",
                "function": {
                    "name": f.nome,
                    "description": f.descricao,
                    "parameters": esquema_estrito(f.entrada),
                    "strict": True,
                },
            }
            for f in ferramentas
        ]
        # Sem ferramenta, o pedido não leva a lista: a API da OpenAI recusa uma lista vazia.
        request = {**self._fixos(alias, effort), **({"tools": tools} if tools else {})}

        def enviar(messages: list[dict[str, Any]]) -> Turno:
            return _turno(self._completar(request, system, messages))

        return conduzir(enviar, _resultados, message, ferramentas, alias, limite)

    def _fixos(self, alias: str, effort: Effort | None) -> dict[str, Any]:
        return {
            "model": self.model(alias),
            "max_completion_tokens": self._max_tokens,
            **({"reasoning_effort": effort} if effort else {}),
        }

    def _completar(
        self, request: dict[str, Any], system: str, messages: list[dict[str, Any]]
    ) -> _Completion:
        turns = [{"role": "system", "content": system}, *messages]
        return _completion(self._post({**request, "messages": turns}).content)

    def _send(self, method: str, path: str, **extra: Any) -> httpx.Response:
        try:
            return self.http.request(method, path, **extra)
        except httpx.HTTPError as exc:
            raise ErroDoProvedor(f"sem conexão com {self.destino()} ({cause_text(exc)})") from exc

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        for tentativa in range(TENTATIVAS):
            response = self._send("POST", "/v1/chat/completions", json=body)
            status = response.status_code
            if response.is_success:
                return response
            if tentativa + 1 == TENTATIVAS or not (status in PASSAGEIROS or status >= 500):
                break
            time.sleep(_espera(response, tentativa))
        raise ErroDoProvedor(
            f"o gateway respondeu {status}", status=status, detalhe=_detalhe(response.content)
        )


def openai_client(url: str, chave: str) -> httpx.Client:
    return httpx.Client(
        base_url=url_do_gateway(url),
        headers={"Authorization": f"Bearer {chave_do_gateway(chave)}"},
        timeout=httpx.Timeout(600.0, connect=5.0),
    )
