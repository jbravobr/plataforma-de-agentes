"""Os geradores concretos, pela Skill de geração que o workflow do agente usa."""

from collections.abc import Iterable, Mapping
from typing import Any

from pydantic import JsonValue, TypeAdapter

from plataforma.agents import AgentDefinition, IssueInput, IssueWithOptionsInput
from plataforma.config import ConfigError, PlatformConfig
from plataforma.domain import Frozen
from plataforma.generation.fake import FakeGenerator, NoteArtifact
from plataforma.generation.ports import Generator
from plataforma.generators.adr import ADR
from plataforma.generators.diagrams import DIAGRAMS
from plataforma.generators.dr import DR
from plataforma.generators.spec import (
    GeneratorSpec,
    NoOptions,
    SpecFakeGenerator,
    build_llm_generator,
)

GENERATORS: dict[str, GeneratorSpec] = {
    "artifact.generate.diagrams@1": DIAGRAMS,
    "artifact.generate.adr@1": ADR,
    "artifact.generate.dr@1": DR,
}
NOTE = "artifact.generate.nota@1"
"""A nota do gerador fake genérico: só roda com o gerador fake e existe para os testes do
núcleo."""


def build_generator(
    config: PlatformConfig, fake: bool, env: Mapping[str, str], agent: AgentDefinition
) -> Generator:
    """O fake do agente, ou o que pergunta ao modelo, pela Skill de geração do workflow dele.
    Agente sem gerador do catálogo (a nota, ou nenhum) só roda com o gerador fake genérico."""
    spec = GENERATORS.get(agent.generator or "")
    if spec is None:
        if fake:
            return FakeGenerator()
        raise ConfigError(f"o agente {agent.id} não tem gerador; use PLATAFORMA_EVALUATOR=fake")
    if fake:
        return SpecFakeGenerator(spec, agent.id)
    return build_llm_generator(config, env, agent, spec)


def generator_sections(agents: Iterable[AgentDefinition]) -> dict[str, tuple[str, ...]]:
    """As seções do artefato de cada agente gerador: os campos lógicos que as regras dele citam.
    A nota do fake genérico tem as dela."""
    return {
        agent.id: GENERATORS[agent.generator].artifact_type.SECTIONS
        if agent.generator in GENERATORS
        else NoteArtifact.SECTIONS
        for agent in agents
        if agent.generator is not None
    }


def input_model(agent: AgentDefinition) -> type[Frozen]:
    """O corpo do pedido ao agente: com as opções tipadas quando o gerador as aceita, opções
    livres na nota do fake genérico e só a issue nos outros."""
    spec = GENERATORS.get(agent.generator or "")
    if spec is not None and spec.input_type is not None:
        return spec.input_type
    return IssueWithOptionsInput if agent.generator == NOTE else IssueInput


def agent_options(agent: AgentDefinition, options: Mapping[str, Any]) -> dict[str, JsonValue]:
    """As opções validadas pelo tipo que o agente aceita, em JSON; opção que ele não aceita
    levanta ValidationError."""
    field = input_model(agent).model_fields.get("options")
    adapter = TypeAdapter(NoOptions if field is None else field.annotation)
    return adapter.dump_python(adapter.validate_python(dict(options)), mode="json")
