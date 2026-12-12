from collections.abc import Mapping
from typing import Any

import anthropic
import httpx2

from plataforma.config import ConfigError, Effort, ModelsConfig, PlatformConfig
from plataforma.evaluation.ports import Usage
from plataforma.modelo.conexao import cause_text, origin
from plataforma.modelo.provedor import Answer, Formato, Reply, T, with_one_repair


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

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]:
        model = self.model(alias)
        extra = {"output_config": {"effort": effort}} if effort else {}

        def send(messages: list[dict[str, Any]]) -> Reply:
            response = self.client.messages.create(
                model=model,
                max_tokens=self._max_tokens,
                system=system,
                messages=messages,
                **extra,
            )
            return _reply(response)

        return with_one_repair(send, message, formato.validar, alias)


def connection_log_fields(exc: Exception) -> dict[str, str]:
    if not isinstance(exc, anthropic.APIConnectionError):
        return {}
    return {"cause": cause_text(exc.__cause__ or exc), "target": origin(exc.request.url)}


def gateway_url(env: Mapping[str, str]) -> str:
    """LLM_BASE_URL conferida, ou vazio. O erro não repete a URL, que pode trazer credencial."""
    text = env.get("LLM_BASE_URL", "").strip()
    if not text:
        return ""
    try:
        url = httpx2.URL(text)
    except httpx2.InvalidURL:
        url = httpx2.URL("")
    if url.scheme not in ("http", "https") or not url.host:
        raise ConfigError("LLM_BASE_URL não é uma URL http ou https")
    if url.path.rstrip("/").endswith("/v1"):
        raise ConfigError("LLM_BASE_URL não pode terminar em /v1: a plataforma põe o /v1")
    return text


def anthropic_client(env: Mapping[str, str]) -> anthropic.Anthropic:
    base_url = gateway_url(env)
    api_key = env.get("LLM_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "LLM_API_KEY vazio: use a chave do LiteLLM, ou a da API Anthropic com "
            "LLM_BASE_URL vazio; para rodar sem LLM, use --fake"
        )
    return anthropic.Anthropic(base_url=base_url or None, api_key=api_key)


def build_provedor(config: PlatformConfig, env: Mapping[str, str]) -> GatewayAnthropic:
    return GatewayAnthropic(
        anthropic_client(env), config.models, env, max_tokens=config.models.max_tokens
    )
