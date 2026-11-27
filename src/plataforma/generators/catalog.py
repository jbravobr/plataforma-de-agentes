"""Os agentes geradores concretos, pelo id do agente (o nome do TOML em agents/)."""

from collections.abc import Iterable, Mapping

from plataforma.agents import INPUTS, AgentDefinition
from plataforma.config import ConfigError, PlatformConfig
from plataforma.domain import Frozen
from plataforma.generation.fake import FakeGenerator, NoteArtifact
from plataforma.generation.ports import Generator
from plataforma.generators.adr import ADR
from plataforma.generators.diagrams import DIAGRAMS
from plataforma.generators.dr import DR
from plataforma.generators.spec import GeneratorSpec, SpecFakeGenerator, build_llm_generator

GENERATORS: dict[str, GeneratorSpec] = {
    "architecture_diagrams": DIAGRAMS,
    "adr_writer": ADR,
    "dr_planner": DR,
}


def build_generator(
    config: PlatformConfig, fake: bool, env: Mapping[str, str], agent: AgentDefinition
) -> Generator:
    """O fake do agente, ou o que pergunta ao modelo. Agente gerador fora do catálogo só roda
    com o gerador fake genérico (nota da issue), que existe para os testes do núcleo."""
    spec = GENERATORS.get(agent.id)
    if spec is None:
        if fake:
            return FakeGenerator()
        raise ConfigError(f"o agente {agent.id} não tem gerador; use PLATAFORMA_EVALUATOR=fake")
    if fake:
        return SpecFakeGenerator(spec, agent.id)
    return build_llm_generator(config, env, agent, spec)


def generator_sections(agents: Iterable[AgentDefinition]) -> dict[str, tuple[str, ...]]:
    """As seções do artefato de cada agente gerador: os campos lógicos que as regras dele citam.
    Agente gerador fora do catálogo gera a nota do fake genérico."""
    return {
        agent.id: GENERATORS[agent.id].artifact_type.SECTIONS
        if agent.id in GENERATORS
        else NoteArtifact.SECTIONS
        for agent in agents
        if agent.flow == "generation"
    }


def input_model(agent: AgentDefinition) -> type[Frozen]:
    """O corpo do pedido ao agente: com as opções tipadas do gerador quando ele as aceita."""
    spec = GENERATORS.get(agent.id)
    if agent.input == "issue_with_options" and spec is not None and spec.input_type is not None:
        return spec.input_type
    return INPUTS[agent.input]
