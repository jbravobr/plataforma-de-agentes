"""O que define um agente gerador concreto e os dois geradores montados a partir disso: o fake
determinístico do modo local e o que pergunta ao modelo."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from plataforma.agents import AgentDefinition, IssueWithOptionsInput
from plataforma.config import PlatformConfig
from plataforma.domain import Frozen
from plataforma.evaluation.llm import JsonQuestion, Refused, anthropic_client, resolve_model
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import OutputError
from plataforma.generation.ports import (
    Generated,
    GeneratorOutputError,
    GeneratorRefusedError,
    Options,
)
from plataforma.generation.types import Artifact, GenerationContext
from plataforma.generators.prompt import prompt_version, system_prompt

Opt = TypeVar("Opt", bound=BaseModel)
T = TypeVar("T")
A = TypeVar("A", bound=Artifact)
FAKE_MODEL = "fake-gerador"


class NoOptions(Frozen):
    """Agente sem opções."""


class Ask:
    """Faz as perguntas de uma geração ao modelo, somando o uso. Recusa e saída fora do
    formato depois do reparo viram os erros do gerador."""

    def __init__(self, question: JsonQuestion):
        self._question = question
        self.usage = Usage(input_tokens=0, output_tokens=0)

    def __call__(self, content: str, parse: Callable[[str], T]) -> T:
        result, usage = self._question.ask(content, parse)
        self.usage += usage
        match result:
            case Refused():
                raise GeneratorRefusedError("o modelo recusou gerar o artefato")
            case OutputError():
                raise GeneratorOutputError(f"artefato fora do formato depois do reparo: {result}")
        return result


def without_problems(artifact: A) -> A:
    """O artefato que passa nas regras dele; senão, o erro que volta ao modelo no reparo."""
    if problems := artifact.problems():
        raise OutputError("o artefato quebra regras: " + "; ".join(problems))
    return artifact


@dataclass(frozen=True)
class GeneratorSpec(Generic[Opt]):
    """Um agente gerador concreto. `fake` e `write` montam o mesmo tipo de artefato: o fake a
    partir do contexto, sem rede; `write` perguntando ao modelo com `Ask`. `input_type`, quando
    existe, é o corpo do pedido com as opções do agente tipadas (a API valida por ele)."""

    version: str
    artifact_type: type[Artifact]
    options_type: type[Opt]
    fake: Callable[[GenerationContext, Opt], Artifact]
    write: Callable[[Ask, GenerationContext, Opt], Artifact]
    input_type: type[IssueWithOptionsInput] | None = None

    def options(self, raw: Options) -> Opt:
        return self.options_type.model_validate(raw)


class SpecFakeGenerator:
    def __init__(self, spec: GeneratorSpec[Any], agent_id: str):
        self.model_alias = FAKE_MODEL
        self.prompt_version = prompt_version(agent_id, f"{spec.version}-fake")
        self.artifact_type = spec.artifact_type
        self._spec = spec

    def generate(self, context: GenerationContext, options: Options) -> Generated:
        return Generated(self._spec.fake(context, self._spec.options(options)))


class LlmGenerator:
    def __init__(
        self,
        spec: GeneratorSpec[Any],
        question: JsonQuestion,
        *,
        model_alias: str,
        prompt_version: str,
    ):
        self.model_alias = model_alias
        self.prompt_version = prompt_version
        self.artifact_type = spec.artifact_type
        self._spec = spec
        self._question = question

    def generate(self, context: GenerationContext, options: Options) -> Generated:
        ask = Ask(self._question)
        artifact = self._spec.write(ask, context, self._spec.options(options))
        return Generated(artifact, ask.usage)


def build_llm_generator(
    config: PlatformConfig, env: Mapping[str, str], agent: AgentDefinition, spec: GeneratorSpec
) -> LlmGenerator:
    """Papel, alias e esforço do TOML do agente; sem alias ou esforço no TOML, os de [models]
    do platform.toml, como no avaliador."""
    client, base_url = anthropic_client(env)
    alias = agent.model.alias or config.models.evaluation
    question = JsonQuestion(
        client,
        model=resolve_model(config.models, alias, base_url),
        max_tokens=config.models.max_tokens,
        effort=agent.model.effort or config.models.effort,
        system=system_prompt(agent.prompt.role),
    )
    return LlmGenerator(
        spec, question, model_alias=alias, prompt_version=prompt_version(agent.id, spec.version)
    )
