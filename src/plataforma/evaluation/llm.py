from collections.abc import Callable, Mapping
from typing import Any, TypeVar

import anthropic
import httpx2

from plataforma.agents import AgentDefinition
from plataforma.config import ConfigError, Effort, ModelsConfig, PlatformConfig
from plataforma.evaluation.ports import Claims, EvaluatorFailure, EvaluatorResult, Usage
from plataforma.evaluation.prompt import (
    OutputError,
    build_user_message,
    parse_output,
    prompt_version,
    repair_message,
    system_prompt,
)
from plataforma.evaluation.types import IssueSnapshot, Mandate

T = TypeVar("T")


class Refused:
    """O modelo recusou responder (stop_reason refusal)."""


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


def _text(response: Any) -> str:
    return "".join(block.text for block in response.content if block.type == "text")


def _usage(*responses: Any) -> Usage:
    return sum(
        (
            Usage(input_tokens=r.usage.input_tokens, output_tokens=r.usage.output_tokens)
            for r in responses
        ),
        Usage(input_tokens=0, output_tokens=0),
    )


class JsonQuestion:
    """Pergunta ao modelo que exige um objeto JSON, com uma tentativa de reparo. Sem
    temperature nem prefill; o esforço vai em output_config."""

    def __init__(
        self, client: Any, *, model: str, max_tokens: int, effort: Effort | None, system: str
    ):
        self._client = client
        self.model = model
        self._max_tokens = max_tokens
        self.effort = effort
        self._system = system

    def _create(self, messages: list[dict[str, Any]]) -> Any:
        extra = {"output_config": {"effort": self.effort}} if self.effort else {}
        return self._client.messages.create(
            model=self.model,
            max_tokens=self._max_tokens,
            system=self._system,
            messages=messages,
            **extra,
        )

    @staticmethod
    def _interpret(response: Any, parse: Callable[[str], T]) -> T | OutputError | Refused:
        if response.stop_reason == "refusal":
            return Refused()
        try:
            return parse(_text(response))
        except OutputError as error:
            return error

    def ask(
        self, content: str, parse: Callable[[str], T]
    ) -> tuple[T | OutputError | Refused, Usage]:
        question = {"role": "user", "content": content}
        response = self._create([question])
        first = self._interpret(response, parse)
        if not isinstance(first, OutputError):
            return first, _usage(response)
        repair = [
            question,
            {"role": "assistant", "content": response.content},
            {"role": "user", "content": repair_message(first)},
        ]
        retry = self._create(repair)
        return self._interpret(retry, parse), _usage(response, retry)


class LlmEvaluator:
    def __init__(
        self,
        client: Any,
        *,
        model_alias: str,
        model: str,
        max_tokens: int,
        effort: Effort | None,
        system: str,
        prompt_version: str,
    ):
        self.model_alias = model_alias
        self.model = model
        self.prompt_version = prompt_version
        self.question = JsonQuestion(
            client, model=model, max_tokens=max_tokens, effort=effort, system=system
        )

    def evaluate(self, snapshot: IssueSnapshot, mandates: list[Mandate]) -> EvaluatorResult:
        result, usage = self.question.ask(build_user_message(snapshot, mandates), parse_output)
        match result:
            case Refused():
                detail = "o modelo recusou a avaliação"
                return EvaluatorFailure(reason="llm_refusal", detail=detail, usage=usage)
            case OutputError():
                return EvaluatorFailure(
                    reason="invalid_llm_output", detail=str(result), usage=usage
                )
        return Claims(findings=result, usage=usage)


LOGGABLE_CAUSES = (httpx2.ConnectError, httpx2.ProxyError, httpx2.UnsupportedProtocol)


def origin(url: httpx2.URL) -> str:
    """Esquema, host e porta, sem a credencial que a URL traga."""
    return f"{url.scheme}://{url.netloc.decode()}"


def connection_log_fields(exc: Exception) -> dict[str, str]:
    """Só LOGGABLE_CAUSES levam a mensagem; a de outros erros pode trazer a chave
    (cabeçalho inválido)."""
    if not isinstance(exc, anthropic.APIConnectionError):
        return {}
    cause = exc.__cause__ or exc
    detail = f": {cause}" if isinstance(cause, LOGGABLE_CAUSES) else ""
    return {
        "cause": f"{type(cause).__name__}{detail}",
        "target": origin(exc.request.url),
    }


def anthropic_client(env: Mapping[str, str]) -> tuple[anthropic.Anthropic, str]:
    """Cliente do SDK apontado ao LiteLLM (LLM_BASE_URL) ou, sem ele, direto à Anthropic."""
    base_url = env.get("LLM_BASE_URL", "").strip()
    api_key = env.get("LLM_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "LLM_API_KEY vazio: use a chave do LiteLLM, ou a da API Anthropic com "
            "LLM_BASE_URL vazio; para rodar sem LLM, use --fake"
        )
    return anthropic.Anthropic(base_url=base_url or None, api_key=api_key), base_url


def build_llm_evaluator(
    config: PlatformConfig, env: Mapping[str, str], agent: AgentDefinition
) -> LlmEvaluator:
    """O avaliador do agente: papel, alias e esforço do TOML dele; sem alias ou esforço no
    TOML, os de [models] do platform.toml."""
    client, _ = anthropic_client(env)
    alias = agent.model.alias or config.models.evaluation
    return LlmEvaluator(
        client,
        model_alias=alias,
        model=resolve_model(config.models, alias, env),
        max_tokens=config.models.max_tokens,
        effort=agent.model.effort or config.models.effort,
        system=system_prompt(agent.prompt.role),
        prompt_version=prompt_version(agent.id),
    )
