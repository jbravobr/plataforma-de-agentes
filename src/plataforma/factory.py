"""Factory: monta o grafo de um agente a partir do TOML dele."""

from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import AgentDefinition, Flow
from plataforma.evaluation.graph import build_evaluation_graph
from plataforma.generation.graph import build_generation_graph
from plataforma.ports import RunContext

GraphBuilder = Callable[[RunContext, BaseCheckpointSaver], Any]
FLOWS: dict[Flow, GraphBuilder] = {
    "evaluation": build_evaluation_graph,
    "generation": build_generation_graph,
}
"""Um builder por template de fluxo do TOML. O de avaliação roda no AgentRunner (job
agent_run); o de geração, no GenerationRunner (job generation)."""


def build_agent_graph(
    agent: AgentDefinition, context: RunContext, checkpointer: BaseCheckpointSaver
):
    """O grafo do template `flow` do agente, com as portas do run."""
    return FLOWS[agent.flow](context, checkpointer)
