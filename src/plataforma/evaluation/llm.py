from collections.abc import Mapping
from typing import Any

import anthropic

from plataforma.config import ConfigError, Effort, ModelsConfig, PlatformConfig
from plataforma.evaluation.ports import Claims, EvaluatorFailure, EvaluatorResult, Usage
from plataforma.evaluation.prompt import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    OutputError,
    build_user_message,
    parse_output,
    repair_message,
)
from plataforma.evaluation.types import IssueSnapshot, Mandate


def resolve_model(models: ModelsConfig, base_url: str) -> str:
    """Com LiteLLM o alias vai como está; direto na Anthropic, traduz por [models.direct]."""
    alias = models.evaluation
    if base_url:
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


class LlmEvaluator:
    prompt_version = PROMPT_VERSION

    def __init__(
        self,
        client: Any,
        *,
        model_alias: str,
        model: str,
        max_tokens: int,
        effort: Effort | None,
    ):
        self._client = client
        self.model_alias = model_alias
        self.model = model
        self._max_tokens = max_tokens
        self._effort = effort

    def _create(self, messages: list[dict[str, Any]]) -> Any:
        extra = {"output_config": {"effort": self._effort}} if self._effort else {}
        return self._client.messages.create(
            model=self.model,
            max_tokens=self._max_tokens,
            system=SYSTEM_PROMPT,
            messages=messages,
            **extra,
        )

    @staticmethod
    def _interpret(response: Any) -> EvaluatorResult | OutputError:
        if response.stop_reason == "refusal":
            return EvaluatorFailure(reason="llm_refusal", detail="o modelo recusou a avaliação")
        try:
            return Claims(findings=parse_output(_text(response)))
        except OutputError as error:
            return error

    def evaluate(self, snapshot: IssueSnapshot, mandates: list[Mandate]) -> EvaluatorResult:
        question = {"role": "user", "content": build_user_message(snapshot, mandates)}
        response = self._create([question])
        first = self._interpret(response)
        if not isinstance(first, OutputError):
            return first.model_copy(update={"usage": _usage(response)})
        repair = [
            question,
            {"role": "assistant", "content": response.content},
            {"role": "user", "content": repair_message(first)},
        ]
        retry = self._create(repair)
        second = self._interpret(retry)
        usage = _usage(response, retry)
        if isinstance(second, OutputError):
            return EvaluatorFailure(reason="invalid_llm_output", detail=str(second), usage=usage)
        return second.model_copy(update={"usage": usage})


def build_llm_evaluator(config: PlatformConfig, env: Mapping[str, str]) -> LlmEvaluator:
    base_url = env.get("LLM_BASE_URL", "").strip()
    api_key = env.get("LLM_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "LLM_API_KEY vazio: use a chave do LiteLLM, ou a da API Anthropic com "
            "LLM_BASE_URL vazio; para rodar sem LLM, use --fake"
        )
    client = anthropic.Anthropic(base_url=base_url or None, api_key=api_key)
    return LlmEvaluator(
        client,
        model_alias=config.models.evaluation,
        model=resolve_model(config.models, base_url),
        max_tokens=config.models.max_tokens,
        effort=config.models.effort,
    )
