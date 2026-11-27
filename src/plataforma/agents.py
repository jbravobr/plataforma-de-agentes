"""Agentes da plataforma: um TOML por agente em `agents/`, validado e lido pelo registry."""

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, JsonValue, ValidationError

from plataforma.config import ConfigError, Effort, ModelsConfig, read_toml
from plataforma.domain import DomainError, Frozen
from plataforma.runs.types import AgentRunInput, GenerationInput, IssueKey

AgentId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=50)]
Flow = Literal["evaluation", "generation"]
"""Template de fluxo. Template novo é valor novo aqui, o job dele em JOBS e o builder dele na
factory."""
AgentInput = Literal["issue", "issue_with_options"]


class IssueInput(Frozen):
    issue_key: IssueKey


class IssueWithOptionsInput(Frozen):
    """A issue e as opções que o agente aceita (ex.: `diagram_kinds`)."""

    issue_key: IssueKey
    options: dict[str, JsonValue] = Field(default_factory=dict)


INPUTS: dict[AgentInput, type[Frozen]] = {
    "issue": IssueInput,
    "issue_with_options": IssueWithOptionsInput,
}
JOBS: dict[Flow, type[AgentRunInput] | type[GenerationInput]] = {
    "evaluation": AgentRunInput,
    "generation": GenerationInput,
}
"""O job que um pedido ao agente enfileira, pelo template de fluxo."""


class ModelChoice(Frozen):
    """Ausente: o padrão de [models] no platform.toml."""

    alias: str | None = None
    effort: Effort | None = None


class PromptChoice(Frozen):
    role: str = Field(min_length=1, description="Papel do agente no system prompt.")


class AgentDefinition(Frozen):
    id: AgentId
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    flow: Flow
    input: AgentInput
    proposals: bool = Field(description="Se oferece propor correção de um achado fail.")
    suite: str | None = Field(default=None, description="Gabarito padrão do agente.")
    model: ModelChoice = ModelChoice()
    prompt: PromptChoice


class AgentNotFoundError(DomainError):
    pass


def _field(loc: tuple) -> str:
    return ".".join(str(part) for part in loc) or "(raiz)"


def check_agents(
    directory: Path, models: ModelsConfig
) -> tuple[list[AgentDefinition], list[str]]:
    """Os agentes válidos de `directory` e os problemas, cada um com arquivo e campo."""
    if not directory.is_dir():
        return [], [f"{directory}: diretório de agentes não encontrado"]
    aliases = {models.evaluation, models.proposal, *models.direct} - {None}
    agents: list[AgentDefinition] = []
    problems: list[str] = []
    seen: dict[str, Path] = {}
    for path in sorted(directory.glob("*.toml")):
        try:
            agent = AgentDefinition.model_validate(read_toml(path))
        except ConfigError as exc:
            problems.append(str(exc))
            continue
        except ValidationError as exc:
            problems += [f"{path}: {_field(e['loc'])}: {e['msg']}" for e in exc.errors()]
            continue
        if agent.id != path.stem:
            problems.append(f"{path}: id: {agent.id!r} difere do nome do arquivo ({path.stem})")
        if agent.id in seen:
            problems.append(f"{path}: id: {agent.id!r} duplicado; já definido em {seen[agent.id]}")
        if agent.model.alias is not None and agent.model.alias not in aliases:
            problems.append(
                f"{path}: model.alias: {agent.model.alias!r} não é um alias de [models] do "
                "platform.toml"
            )
        seen.setdefault(agent.id, path)
        agents.append(agent)
    if not agents and not problems:
        problems.append(f"{directory}: nenhum agente (*.toml)")
    return agents, problems


class AgentRegistry:
    """Os agentes que a API lista e o worker executa, lidos uma vez no boot."""

    def __init__(self, agents: list[AgentDefinition]):
        self._by_id = {agent.id: agent for agent in agents}

    @classmethod
    def load(cls, directory: Path, models: ModelsConfig) -> "AgentRegistry":
        agents, problems = check_agents(directory, models)
        if problems:
            raise ConfigError("agentes inválidos:\n" + "\n".join(problems))
        return cls(agents)

    def __iter__(self) -> Iterator[AgentDefinition]:
        return iter(self._by_id.values())

    def ids(self) -> set[str]:
        return set(self._by_id)

    def get(self, agent_id: str) -> AgentDefinition:
        try:
            return self._by_id[agent_id]
        except KeyError:
            raise AgentNotFoundError(f"agente {agent_id} não encontrado") from None
