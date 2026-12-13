from collections.abc import Mapping, Sequence
from typing import Any

import anthropic
import httpx2

from plataforma.config import ConfigError, Effort, ModelsConfig
from plataforma.evaluation.ports import Usage
from plataforma.modelo.conexao import cause_text, origin
from plataforma.modelo.esquema import esquema_estrito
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


def resolve_model(models: ModelsConfig, alias: str, env: Mapping[str, str]) -> str:
    if model := env.get("LLM_MODEL", "").strip():
        return model
    if env.get("LLM_BASE_URL", "").strip():
        return alias
    try:
        return models.direct[alias]
    except KeyError as exc:
        raise ConfigError(
            f"LLM_BASE_URL vazio e o alias {alias!r} não está em [models.direct]"
        ) from exc


def _reply(response: Any) -> Reply:
    usage = Usage(
        input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens
    )
    if response.stop_reason == "refusal":
        return Reply("", True, usage, response.content)
    text = "".join(block.text for block in response.content if block.type == "text")
    return Reply(text, False, usage, response.content)


def _resultados(retornos: Retornos) -> list[dict[str, Any]]:
    blocos = [
        {
            "type": "tool_result",
            "tool_use_id": chamada.id,
            "content": retorno.texto,
            "is_error": retorno.erro,
        }
        for chamada, retorno in retornos
    ]
    return [{"role": "user", "content": blocos}]


class GatewayAnthropic:
    def __init__(
        self, client: Any, models: ModelsConfig, env: Mapping[str, str], *, max_tokens: int
    ):
        self.client = client
        self._models = models
        self._env = dict(env)
        self._max_tokens = max_tokens

    def model(self, alias: str) -> str:
        return resolve_model(self._models, alias, self._env)

    def destino(self) -> str:
        return origin(self.client.base_url)

    def listar(self) -> list[str]:
        return [model.id for model in self.client.models.list()]

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]:
        fixos = self._fixos(system, alias, effort)

        def send(messages: list[dict[str, Any]]) -> Reply:
            return _reply(self.client.messages.create(messages=messages, **fixos))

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
        fixos = self._fixos(system, alias, effort)
        tools = [
            {
                "name": f.nome,
                "description": f.descricao,
                "input_schema": esquema_estrito(f.entrada),
            }
            for f in ferramentas
        ]

        def enviar(messages: list[dict[str, Any]]) -> Turno:
            response = self.client.messages.create(messages=messages, tools=tools, **fixos)
            chamadas = [
                ChamadaDeFerramenta(block.id, block.name, block.input)
                for block in response.content
                if block.type == "tool_use"
            ]
            turno = {"role": "assistant", "content": response.content}
            return Turno(_reply(response), turno, chamadas)

        return conduzir(enviar, _resultados, message, ferramentas, alias, limite)

    def _fixos(self, system: str, alias: str, effort: Effort | None) -> dict[str, Any]:
        return {
            "model": self.model(alias),
            "max_tokens": self._max_tokens,
            "system": system,
            **({"output_config": {"effort": effort}} if effort else {}),
        }


def connection_log_fields(exc: Exception) -> dict[str, str]:
    if not isinstance(exc, anthropic.APIConnectionError):
        return {}
    return {"cause": cause_text(exc.__cause__ or exc), "target": origin(exc.request.url)}


def failure_log_fields(exc: Exception) -> dict[str, str]:
    """Só o texto do ErroDoProvedor entra no log: o do SDK pode trazer a resposta do gateway."""
    fields = {"error": type(exc).__name__, **connection_log_fields(exc)}
    if isinstance(exc, ErroDoProvedor):
        fields["cause"] = str(exc)
    return fields


def http_url(env: Mapping[str, str], name: str) -> str:
    """A URL da variável, conferida, ou vazio. O erro não repete a URL, que pode trazer
    credencial."""
    text = env.get(name, "").strip()
    if not text:
        return ""
    try:
        url = httpx2.URL(text)
    except httpx2.InvalidURL:
        url = httpx2.URL("")
    if url.scheme not in ("http", "https") or not url.host:
        raise ConfigError(f"{name} não é uma URL http ou https")
    return text


def url_without_credential(env: Mapping[str, str], name: str) -> str:
    """O httpx troca o Bearer pela credencial da URL, e a chave não chegaria ao destino."""
    url = http_url(env, name)
    if httpx2.URL(url).userinfo:
        raise ConfigError(f"{name} não pode trazer credencial")
    return url


def gateway_url(env: Mapping[str, str]) -> str:
    url = http_url(env, "LLM_BASE_URL")
    if httpx2.URL(url).path.rstrip("/").endswith("/v1"):
        raise ConfigError("LLM_BASE_URL não pode terminar em /v1: a plataforma põe o /v1")
    return url


def anthropic_client(env: Mapping[str, str]) -> anthropic.Anthropic:
    base_url = gateway_url(env)
    api_key = env.get("LLM_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "LLM_API_KEY vazio: use a chave do LiteLLM, ou a da API Anthropic com "
            "LLM_BASE_URL vazio; para rodar sem LLM, use --fake"
        )
    return anthropic.Anthropic(base_url=base_url or None, api_key=api_key)
