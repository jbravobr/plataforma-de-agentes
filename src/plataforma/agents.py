"""Agentes da plataforma: um TOML por agente em `agents/`, validado e lido pelo registry.

O TOML declara identidade, modelo, permissões, prompt e o workflow (nós que são Skills do
registro e as arestas entre eles). Nada nele aponta para código: os ids de Skill e de roteador
só resolvem no registro revisado em `plataforma/skills.py`."""

from collections.abc import Container, Iterable, Iterator
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, JsonValue, ValidationError, field_validator

from plataforma.config import ConfigError, Effort, ModelsConfig, read_toml
from plataforma.domain import DomainError, Frozen
from plataforma.evaluation.graph import IssueKeyInput
from plataforma.evaluation.types import Evaluation, IssueSnapshot
from plataforma.generation.graph import GENERATE
from plataforma.generation.ports import Options
from plataforma.runs.types import AgentRunInput, GenerationInput, IssueKey
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import Contract, NoFields, SkillId, Workflow, check_workflow

AgentId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=50)]
SemVer = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")]
Flow = Literal["evaluation", "generation"]
"""O job que um pedido ao agente enfileira, derivado do workflow: generation quando um nó gera
artefato (Skill artifact.generate.*), evaluation quando não."""
PROPOSE_UPDATE = "jira.issue.propose_update@1"
"""Com ela nas permissões, o agente oferece propor correção de um achado fail."""
PROPOSE_PUBLISH = "confluence.page.propose_publish@1"


class IssueInput(Frozen):
    issue_key: IssueKey


class IssueWithOptionsInput(Frozen):
    """A issue e as opções que o agente aceita (ex.: `diagram_kinds`)."""

    issue_key: IssueKey
    options: dict[str, JsonValue] = Field(default_factory=dict)


JOBS: dict[Flow, type[AgentRunInput] | type[GenerationInput]] = {
    "evaluation": AgentRunInput,
    "generation": GenerationInput,
}
"""O job que um pedido ao agente enfileira, pelo tipo do workflow."""


class GenerationStart(Contract):
    issue_key: str
    options: Options


class EvaluationResult(Contract):
    evaluation: Evaluation
    snapshot: IssueSnapshot


RUNS: dict[Flow, tuple[type[Contract], type[Contract]]] = {
    "evaluation": (IssueKeyInput, EvaluationResult),
    "generation": (GenerationStart, NoFields),
}
"""O que o runner do job põe no estado no começo e o que ele lê quando o grafo chega a END."""


class Identity(Frozen):
    id: AgentId
    version: SemVer
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    suite: str | None = Field(default=None, description="Gabarito padrão do agente.")


class ModelChoice(Frozen):
    """Ausente: o padrão de [models] no platform.toml."""

    alias: str | None = None
    effort: Effort | None = None


class Permissions(Frozen):
    skills: list[SkillId] = Field(
        min_length=1, description="As Skills que o workflow do agente pode usar."
    )

    @field_validator("skills")
    @classmethod
    def _unique(cls, skills: list[str]) -> list[str]:
        repeated = sorted({skill for skill in skills if skills.count(skill) > 1})
        if repeated:
            raise ValueError(f"Skill repetida: {', '.join(repeated)}")
        return skills


class PromptChoice(Frozen):
    role: str = Field(min_length=1, description="Papel do agente no system prompt.")


class AgentDefinition(Frozen):
    agent: Identity
    model: ModelChoice = ModelChoice()
    permissions: Permissions
    prompt: PromptChoice
    workflow: Workflow

    @property
    def id(self) -> str:
        return self.agent.id

    @property
    def name(self) -> str:
        return self.agent.name

    @property
    def description(self) -> str:
        return self.agent.description

    @property
    def version(self) -> str:
        return self.agent.version

    @property
    def suite(self) -> str | None:
        return self.agent.suite

    @property
    def generator(self) -> str | None:
        """A Skill que gera o artefato do agente; o gerador dele sai dela."""
        return next((s for s in self.workflow.nodes.values() if s.startswith(GENERATE)), None)

    @property
    def flow(self) -> Flow:
        return "evaluation" if self.generator is None else "generation"

    @property
    def proposals(self) -> bool:
        """Se oferece propor correção de um achado fail."""
        return PROPOSE_UPDATE in self.permissions.skills


class AgentNotFoundError(DomainError):
    pass


def _field(loc: tuple) -> str:
    return ".".join(str(part) for part in loc) or "(raiz)"


def check_definition(agent: AgentDefinition) -> list[str]:
    """O que o registro recusa num agente que passou no schema: Skill permitida que não existe,
    mais de um gerador e os problemas do workflow (`check_workflow`), com o input e o resultado
    do job do agente."""
    problems = [
        f"permissions.skills: {skill!r} não é uma Skill do registro"
        for skill in agent.permissions.skills
        if skill not in SKILLS
    ]
    generators = [name for name, s in agent.workflow.nodes.items() if s.startswith(GENERATE)]
    if len(generators) > 1:
        problems.append(
            f"workflow.nodes: mais de um nó gera artefato ({', '.join(generators)}); o agente "
            "tem um gerador só"
        )
    start, end = RUNS[agent.flow]
    return problems + check_workflow(
        agent.workflow,
        permitted=agent.permissions.skills,
        skills=SKILLS,
        routers=ROUTERS,
        start=start,
        end=end,
    )


def check_agents(
    directory: Path, models: ModelsConfig
) -> tuple[list[AgentDefinition], list[str]]:
    """Os agentes válidos de `directory` e os problemas, cada um com arquivo e campo."""
    if not directory.is_dir():
        return [], [f"{directory}: diretório de agentes não encontrado"]
    aliases = {models.evaluation, models.proposal, *models.direct, *models.headless} - {None}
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
        found = [f"{path}: {problem}" for problem in check_definition(agent)]
        if agent.id != path.stem:
            found.append(f"{path}: agent.id: {agent.id!r} difere do nome do arquivo ({path.stem})")
        if agent.id in seen:
            found.append(
                f"{path}: agent.id: {agent.id!r} duplicado; já definido em {seen[agent.id]}"
            )
        if agent.model.alias is not None and agent.model.alias not in aliases:
            found.append(
                f"{path}: model.alias: {agent.model.alias!r} não é um alias de [models] do "
                "platform.toml"
            )
        problems += found
        seen.setdefault(agent.id, path)
        if not found:
            agents.append(agent)
    if not agents and not problems:
        problems.append(f"{directory}: nenhum agente (*.toml)")
    return agents, problems


def unpublished(agents: Iterable[AgentDefinition], destinations: Container[str]) -> list[str]:
    """Agente que propõe publicar no Confluence sem destino em [generation.destinations] do
    platform.toml."""
    return [
        f"{agent.id}: workflow.nodes: {PROPOSE_PUBLISH} sem destino em "
        f"[generation.destinations.{agent.id}] do platform.toml"
        for agent in agents
        if PROPOSE_PUBLISH in agent.workflow.nodes.values() and agent.id not in destinations
    ]


def unbudgeted(agents: Iterable[AgentDefinition], limits: Container[str]) -> list[str]:
    """Agente sem teto de gasto em [budget] daily_usd do platform.toml: o orçamento só barra
    chave que tem teto, então ele gastaria sem limite."""
    return [
        f"{agent.id}: sem teto de gasto em [budget] daily_usd do platform.toml"
        for agent in agents
        if agent.id not in limits
    ]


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
