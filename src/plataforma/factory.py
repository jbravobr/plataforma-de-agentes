"""Factory: monta o grafo de um agente a partir do workflow do TOML dele, resolvendo cada nó e
roteador no registro. O registry já validou o workflow no boot (`check_definition`)."""

from collections.abc import Sequence
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import RUNS, AgentDefinition
from plataforma.generation.graph import GIVEN_PAGES
from plataforma.generation.types import ContextPage
from plataforma.ports import Ports, RunContext
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import State, compile_workflow


def build_agent_graph(
    agent: AgentDefinition, context: RunContext, checkpointer: BaseCheckpointSaver | None
):
    """Sem checkpointer, o grafo usa o de quem o chama: o do run de workflow, quando é o
    subgrafo de um passo."""
    start, _ = RUNS[agent.flow]
    return compile_workflow(
        agent.workflow,
        context,
        skills=SKILLS,
        routers=ROUTERS,
        start=start,
        checkpointer=checkpointer,
    )


def agent_input(
    agent: AgentDefinition,
    issue_key: str,
    options: dict[str, Any] | None = None,
    given_pages: Sequence[ContextPage] = (),
) -> State:
    """O estado inicial do grafo do agente: a issue e, se ele gera, as opções e as páginas que
    ele recebe prontas."""
    if agent.flow == "evaluation":
        return {"issue_key": issue_key}
    return {"issue_key": issue_key, "options": options or {}, GIVEN_PAGES: list(given_pages)}


def billed_alias(agent: AgentDefinition, ports: Ports) -> str:
    if agent.flow == "generation":
        return ports.generators[agent.id].model_alias
    return ports.evaluators[agent.id].model_alias


def run_result(agent: AgentDefinition, ports: Ports, values: State) -> dict[str, Any]:
    """O que o run do agente grava do estado do grafo: o modelo, a versão do prompt e o uso de
    tokens e, na avaliação, a avaliação e o snapshot quando já existem."""
    if agent.flow == "generation":
        generator = ports.generators[agent.id]
        return {
            "model_alias": generator.model_alias,
            "prompt_version": generator.prompt_version,
            "usage": values.get("usage"),
        }
    evaluator = ports.evaluators[agent.id]
    result = values.get("result")
    return {
        "evaluation": values.get("evaluation"),
        "snapshot": values.get("snapshot"),
        "model_alias": evaluator.model_alias,
        "prompt_version": evaluator.prompt_version,
        "usage": result.usage if result else None,
    }
