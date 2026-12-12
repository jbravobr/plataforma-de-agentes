import time
from collections.abc import Mapping
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from plataforma.config import ConfigError, Effort, ModelsConfig
from plataforma.evaluation.ports import Usage
from plataforma.modelo.conexao import cause_text, origin
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.gateway import gateway_url, resolve_model, url_without_credential
from plataforma.modelo.provedor import (
    Answer,
    ErroDoProvedor,
    Formato,
    Reply,
    T,
    with_one_repair,
)

TENTATIVAS = 3
PASSAGEIROS = {408, 409, 429}


class _Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class _Message(BaseModel):
    content: str | None = None
    refusal: str | None = None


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
    """A mesma regra do SDK da Anthropic: o Retry-After de até 60 s ou a espera que dobra."""
    try:
        pedida = float(response.headers.get("Retry-After", ""))
    except ValueError:
        pedida = 0.0
    return pedida if 0 < pedida <= 60 else 0.5 * 2**tentativa


def _reply(body: bytes) -> Reply:
    try:
        completion = _Completion.model_validate_json(body)
    except ValidationError as exc:
        raise ErroDoProvedor("a resposta do gateway não está no formato openai") from exc
    choice = completion.choices[0]
    usage = Usage(
        input_tokens=completion.usage.prompt_tokens,
        output_tokens=completion.usage.completion_tokens,
    )
    text = choice.message.content or ""
    refused = bool(choice.message.refusal) or choice.finish_reason == "content_filter"
    return Reply(text, refused, usage, text or "(resposta vazia)")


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
    def __init__(
        self, http: httpx.Client, models: ModelsConfig, env: Mapping[str, str], *, max_tokens: int
    ):
        self.http = http
        self._models = models
        self._env = dict(env)
        self._max_tokens = max_tokens

    def model(self, alias: str) -> str:
        return resolve_model(self._models, alias, self._env)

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
        request = {
            "model": self.model(alias),
            "max_completion_tokens": self._max_tokens,
            **({"reasoning_effort": effort} if effort else {}),
            **_response_format(formato),
        }

        def send(messages: list[dict[str, Any]]) -> Reply:
            turns = [{"role": "system", "content": system}, *messages]
            return _reply(self._post({**request, "messages": turns}).content)

        return with_one_repair(send, message, formato.validar, alias)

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


def openai_client(env: Mapping[str, str]) -> httpx.Client:
    url_without_credential(env, "LLM_BASE_URL")
    base_url = gateway_url(env)
    api_key = env.get("LLM_API_KEY", "").strip()
    if not base_url or not api_key:
        raise ConfigError("o formato openai precisa de LLM_BASE_URL e de LLM_API_KEY")
    if not (api_key.isascii() and api_key.isprintable()):
        raise ConfigError("LLM_API_KEY tem caractere fora do ASCII imprimível")
    return httpx.Client(
        base_url=base_url,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(600.0, connect=5.0),
    )
