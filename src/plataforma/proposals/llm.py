from collections.abc import Mapping
from typing import Any

from plataforma.config import Effort, PlatformConfig
from plataforma.evaluation.llm import JsonQuestion, Refused, anthropic_client, resolve_model
from plataforma.evaluation.prompt import OutputError
from plataforma.evaluation.types import Finding, IssueSnapshot, Mandate
from plataforma.proposals.ports import ProposerOutputError, ProposerRefusedError
from plataforma.proposals.prompt import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_user_message,
    parse_proposal,
)
from plataforma.proposals.types import Draft


class LlmProposer:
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
        self.model_alias = model_alias
        self.model = model
        self._question = JsonQuestion(
            client, model=model, max_tokens=max_tokens, effort=effort, system=SYSTEM_PROMPT
        )

    def propose(self, snapshot: IssueSnapshot, mandate: Mandate, finding: Finding) -> Draft:
        content = build_user_message(snapshot, mandate, finding)
        result, usage = self._question.ask(content, parse_proposal)
        match result:
            case Refused():
                raise ProposerRefusedError("o modelo recusou propor")
            case OutputError():
                raise ProposerOutputError("o modelo não devolveu a proposta no formato pedido")
        return Draft(**result.model_dump(), usage=usage)


def build_llm_proposer(config: PlatformConfig, env: Mapping[str, str]) -> LlmProposer:
    """Alias [models] proposal; sem ele, o mesmo da avaliação."""
    client, base_url = anthropic_client(env)
    alias = config.models.proposal or config.models.evaluation
    return LlmProposer(
        client,
        model_alias=alias,
        model=resolve_model(config.models, alias, base_url),
        max_tokens=config.models.max_tokens,
        effort=config.models.effort,
    )
