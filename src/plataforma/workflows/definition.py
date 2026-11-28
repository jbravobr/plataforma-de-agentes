"""O TOML de um workflow de agentes (`workflows/<id>.toml`), validado e lido pelo registry.

Cada passo chama um agente com opções. `when` decide se o passo roda, numa linguagem fechada
sobre o que passos anteriores produziram; `on_fail` diz se o workflow para ou segue quando o
passo não roda pela condição, falha, ou tem a proposta recusada, vencida ou não aplicada;
`inputs` põe os artefatos de passos geradores anteriores no contexto do agente."""

import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BeforeValidator,
    Field,
    JsonValue,
    PlainSerializer,
    ValidationError,
    field_validator,
)

from plataforma.agents import AgentDefinition, AgentId, AgentRegistry, Flow, SemVer
from plataforma.config import ConfigError, read_toml
from plataforma.domain import DomainError, Frozen
from plataforma.evaluation.types import FindingStatus
from plataforma.generation.graph import GIVEN_PAGES
from plataforma.generators.catalog import agent_options
from plataforma.proposals.lifecycle import FINAL
from plataforma.runs.types import WorkflowRunInput
from plataforma.skills import SKILLS
from plataforma.workflow import fields_of

StepId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=50)]
ConditionField = Literal["overall", "status"]
PRODUCES: dict[Flow, tuple[ConditionField, tuple[str, ...]]] = {
    "evaluation": ("overall", get_args(FindingStatus)),
    "generation": ("status", tuple(sorted(FINAL))),
}
"""O que um passo deixa para o `when` dos seguintes, pelo tipo do agente: o veredito geral da
avaliação, ou o status final da proposta de publicação."""
WHEN = re.compile(
    r"^step\.(?P<step>[a-z][a-z0-9_]*)\.(?P<field>[a-z_]+) in "
    r"\[(?P<values>[a-z_]+(?: *, *[a-z_]+)*)\]$"
)


class Condition(Frozen):
    """`step.<id>.<campo> in [valor, ...]`: vale quando o passo `step` produziu `campo` com um
    dos valores."""

    step: StepId
    field: ConditionField
    values: tuple[str, ...] = Field(min_length=1)

    def __str__(self) -> str:
        return f"step.{self.step}.{self.field} in [{', '.join(self.values)}]"


def parse_when(text: Any) -> Any:
    """`always` (None) ou uma Condition; texto fora da linguagem levanta ValueError. Nada é
    avaliado como código."""
    if not isinstance(text, str):
        return text
    text = " ".join(text.split())
    if text == "always":
        return None
    found = WHEN.match(text)
    if found is None:
        raise ValueError("use `always` ou `step.<id>.<campo> in [valor, ...]`")
    values = tuple(value.strip() for value in found["values"].split(","))
    return {"step": found["step"], "field": found["field"], "values": values}


When = Annotated[
    Condition | None,
    BeforeValidator(parse_when),
    PlainSerializer(lambda when: "always" if when is None else str(when), return_type=str),
]


class Step(Frozen):
    id: StepId
    agent: AgentId
    options: dict[str, JsonValue] = Field(
        default_factory=dict, description="Opções do agente; o pedido pode trocá-las por passo."
    )
    when: When = Field(default=None, description="`always` ou `step.<id>.<campo> in [...]`.")
    on_fail: Literal["stop", "continue"] = "stop"
    inputs: list[StepId] = Field(
        default_factory=list,
        description="Passos geradores anteriores cujo artefato entra no contexto do agente.",
    )


class WorkflowIdentity(Frozen):
    id: AgentId
    version: SemVer
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)


class WorkflowInput(Frozen):
    """O input inicial. Nesta fase só `issue`: a issue_key e, por passo, opções que trocam as
    do TOML."""

    kind: Literal["issue"] = "issue"


class WorkflowDefinition(Frozen):
    workflow: WorkflowIdentity
    input: WorkflowInput = WorkflowInput()
    steps: list[Step] = Field(min_length=1)

    @field_validator("steps")
    @classmethod
    def _unique(cls, steps: list[Step]) -> list[Step]:
        ids = [step.id for step in steps]
        repeated = sorted({step_id for step_id in ids if ids.count(step_id) > 1})
        if repeated:
            raise ValueError(f"id de passo repetido: {', '.join(repeated)}")
        return steps

    @property
    def id(self) -> str:
        return self.workflow.id

    @property
    def version(self) -> str:
        return self.workflow.version


class WorkflowNotFoundError(DomainError):
    pass


class UnknownStepError(DomainError):
    """O pedido traz opções para um passo que o workflow não tem."""


def reads_given_pages(agent: AgentDefinition) -> bool:
    """Se o workflow do agente tem um nó que recebe páginas prontas no contexto."""
    return any(GIVEN_PAGES in fields_of(SKILLS[s].input) for s in agent.workflow.nodes.values())


def _when(step: Step, field: str, before: Mapping[str, AgentDefinition]) -> Iterator[str]:
    condition = step.when
    if condition is None:
        return
    source = before.get(condition.step)
    if source is None:
        yield f"{field}.when: {condition.step!r} não é um passo anterior"
        return
    produced, allowed = PRODUCES[source.flow]
    if condition.field != produced:
        yield (
            f"{field}.when: o passo {condition.step!r} ({source.flow}) produz {produced}, "
            f"não {condition.field}"
        )
        return
    unknown = [value for value in condition.values if value not in allowed]
    if unknown:
        yield f"{field}.when: {', '.join(unknown)} fora de {produced} ({', '.join(allowed)})"


def _inputs(
    step: Step, agent: AgentDefinition, field: str, before: Mapping[str, AgentDefinition]
) -> Iterator[str]:
    for source in step.inputs:
        if source not in before:
            yield f"{field}.inputs: {source!r} não é um passo anterior"
        elif before[source].flow != "generation":
            yield f"{field}.inputs: o passo {source!r} não gera artefato"
    if step.inputs and not reads_given_pages(agent):
        yield f"{field}.inputs: o agente {agent.id} não recebe páginas no contexto"


def check_definition(workflow: WorkflowDefinition, agents: AgentRegistry) -> list[str]:
    """O que o registro recusa num workflow que passou no schema: agente que não existe;
    `when` que cita passo que não é anterior, campo que aquele passo não produz ou valor fora
    dele; `inputs` que não é um passo gerador anterior ou agente que não recebe páginas; e
    opções que o agente não aceita."""
    problems: list[str] = []
    before: dict[str, AgentDefinition] = {}
    known = agents.ids()
    for index, step in enumerate(workflow.steps):
        field = f"steps[{index}]"
        if step.agent not in known:
            problems.append(f"{field}.agent: {step.agent!r} não é um agente de agents/")
            continue
        agent = agents.get(step.agent)
        problems += _when(step, field, before)
        problems += _inputs(step, agent, field, before)
        try:
            agent_options(agent, step.options)
        except ValidationError as exc:
            problems += [f"{field}.options.{_field(e['loc'])}: {e['msg']}" for e in exc.errors()]
        before[step.id] = agent
    return problems


def _field(loc: tuple) -> str:
    return ".".join(str(part) for part in loc) or "(raiz)"


def workflow_job(
    workflow: WorkflowDefinition,
    agents: AgentRegistry,
    issue_key: str,
    options_by_step: Mapping[str, Mapping[str, JsonValue]],
) -> WorkflowRunInput:
    """O job do pedido. As opções de cada passo trocam as do TOML; o resultado tem de ser
    aceito pelo agente do passo (ValidationError se não)."""
    steps = {step.id: step for step in workflow.steps}
    unknown = sorted(set(options_by_step) - set(steps))
    if unknown:
        raise UnknownStepError(f"o workflow {workflow.id} não tem o passo {', '.join(unknown)}")
    for step_id, given in options_by_step.items():
        step = steps[step_id]
        agent_options(agents.get(step.agent), {**step.options, **given})
    return WorkflowRunInput(
        workflow_id=workflow.id,
        issue_key=issue_key,
        options={step_id: dict(given) for step_id, given in options_by_step.items()},
    )


def check_workflows(
    directory: Path, agents: AgentRegistry
) -> tuple[list[WorkflowDefinition], list[str]]:
    """Os workflows válidos de `directory` e os problemas, cada um com arquivo e campo.
    Diretório sem nenhum TOML é válido: workflow é opcional."""
    if not directory.is_dir():
        return [], [f"{directory}: diretório de workflows não encontrado"]
    workflows: list[WorkflowDefinition] = []
    problems: list[str] = []
    for path in sorted(directory.glob("*.toml")):
        try:
            workflow = WorkflowDefinition.model_validate(read_toml(path))
        except ConfigError as exc:
            problems.append(str(exc))
            continue
        except ValidationError as exc:
            problems += [f"{path}: {_field(e['loc'])}: {e['msg']}" for e in exc.errors()]
            continue
        found = [f"{path}: {problem}" for problem in check_definition(workflow, agents)]
        if workflow.id != path.stem:
            found.append(
                f"{path}: workflow.id: {workflow.id!r} difere do nome do arquivo ({path.stem})"
            )
        problems += found
        if not found:
            workflows.append(workflow)
    return workflows, problems


class WorkflowRegistry:
    """Os workflows que a API lista e o worker executa, lidos uma vez no boot."""

    def __init__(self, workflows: list[WorkflowDefinition]):
        self._by_id = {workflow.id: workflow for workflow in workflows}

    @classmethod
    def load(cls, directory: Path, agents: AgentRegistry) -> "WorkflowRegistry":
        workflows, problems = check_workflows(directory, agents)
        if problems:
            raise ConfigError("workflows inválidos:\n" + "\n".join(problems))
        return cls(workflows)

    def __iter__(self) -> Iterator[WorkflowDefinition]:
        return iter(self._by_id.values())

    def get(self, workflow_id: str) -> WorkflowDefinition:
        try:
            return self._by_id[workflow_id]
        except KeyError:
            raise WorkflowNotFoundError(f"workflow {workflow_id} não encontrado") from None
