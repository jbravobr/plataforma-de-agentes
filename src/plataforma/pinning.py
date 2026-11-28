"""A definição que um run roda, fixada na primeira execução.

O checkpoint de um run só vale para o grafo que o gravou. A primeira execução grava no run a
definição que roda: o TOML do agente, ou o do workflow e os dos agentes dos passos. Cada
execução seguinte compara essa definição com a que o registry leu no boot e recusa a
diferente, inclusive a que um deploy removeu, com `definition_changed`. O grafo novo nunca
roda sobre o checkpoint antigo."""

from collections.abc import Callable

from plataforma.agents import AgentDefinition, AgentNotFoundError, AgentRegistry
from plataforma.domain import DomainError, Frozen
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import Run
from plataforma.workflows.definition import (
    WorkflowDefinition,
    WorkflowNotFoundError,
    WorkflowRegistry,
)


class PinnedDefinition(Frozen):
    """O que o run roda: o workflow, se é um, e os agentes, por id."""

    workflow: WorkflowDefinition | None = None
    agents: dict[str, AgentDefinition]


class DefinitionChangedError(DomainError):
    """A definição do agente ou do workflow mudou (ou saiu) depois da primeira execução."""


def of_agent(agents: AgentRegistry, agent_id: str) -> PinnedDefinition:
    return PinnedDefinition(agents={agent_id: agents.get(agent_id)})


def of_workflow(
    workflows: WorkflowRegistry, agents: AgentRegistry, workflow_id: str
) -> PinnedDefinition:
    workflow = workflows.get(workflow_id)
    return PinnedDefinition(
        workflow=workflow, agents={step.agent: agents.get(step.agent) for step in workflow.steps}
    )


def hold(queue: RunQueue, run: Run, current: Callable[[], PinnedDefinition]) -> PinnedDefinition:
    """A definição atual, se é a gravada no run; na primeira execução, ela fica gravada.
    Diferente da gravada, ou fora do registry depois de gravada, levanta
    DefinitionChangedError. Run que nunca rodou de um agente ou workflow que não existe falha
    como antes, pelo NotFound do registry."""
    try:
        found = current()
    except (AgentNotFoundError, WorkflowNotFoundError):
        if run.definition is None:
            raise
        found = None
    dumped = None if found is None else found.model_dump(mode="json")
    pinned = queue.pin(run.id, dumped)
    if found is None or pinned != dumped:
        raise DefinitionChangedError(
            "a definição do agente ou do workflow mudou desde que a execução começou; peça "
            "uma execução nova"
        )
    return found


def pinned_workflow(run: Run) -> WorkflowDefinition | None:
    """O workflow gravado no run de workflow, ou None se o run ainda não rodou."""
    if run.definition is None:
        return None
    return PinnedDefinition.model_validate(run.definition).workflow
