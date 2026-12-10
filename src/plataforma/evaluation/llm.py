from collections.abc import Mapping

from plataforma.agents import AgentDefinition
from plataforma.config import PlatformConfig
from plataforma.evaluation.ports import Claims, EvaluatorFailure, EvaluatorResult
from plataforma.evaluation.prompt import (
    ModelOutput,
    OutputError,
    build_user_message,
    prompt_version,
    system_prompt,
)
from plataforma.evaluation.types import IssueSnapshot, Mandate
from plataforma.modelo.gateway import build_provedor
from plataforma.modelo.provedor import Pergunta, Refused, formato_json

SAIDA = formato_json(ModelOutput, lambda output: output.findings)


class LlmEvaluator:
    def __init__(self, question: Pergunta, *, prompt_version: str):
        self.model_alias = question.alias
        self.model = question.model
        self.prompt_version = prompt_version
        self.question = question

    def evaluate(self, snapshot: IssueSnapshot, mandates: list[Mandate]) -> EvaluatorResult:
        result, usage = self.question.ask(build_user_message(snapshot, mandates), SAIDA)
        match result:
            case Refused():
                detail = "o modelo recusou a avaliação"
                return EvaluatorFailure(reason="llm_refusal", detail=detail, usage=usage)
            case OutputError():
                return EvaluatorFailure(
                    reason="invalid_llm_output", detail=str(result), usage=usage
                )
        return Claims(findings=result, usage=usage)


def build_llm_evaluator(
    config: PlatformConfig, env: Mapping[str, str], agent: AgentDefinition
) -> LlmEvaluator:
    """O avaliador do agente: papel, alias e esforço do TOML dele; sem alias ou esforço no
    TOML, os de [models] do platform.toml."""
    question = Pergunta(
        build_provedor(config, env),
        system=system_prompt(agent.prompt.role),
        alias=agent.model.alias or config.models.evaluation,
        effort=agent.model.effort or config.models.effort,
    )
    return LlmEvaluator(question, prompt_version=prompt_version(agent.id))
