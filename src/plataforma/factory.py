"""Factory: monta o grafo de um agente a partir do TOML dele."""

from collections.abc import Callable
from datetime import date
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import AgentDefinition, Flow
from plataforma.evaluation.graph import build_graph
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.ports import Evaluator, IssueSource

GraphBuilder = Callable[..., Any]
FLOWS: dict[Flow, GraphBuilder] = {"evaluation": build_graph}
"""Um builder por template de fluxo do TOML."""


def build_agent_graph(
    agent: AgentDefinition,
    *,
    source: IssueSource,
    evaluator: Evaluator,
    catalog: MandateCatalog,
    today: date,
    checkpointer: BaseCheckpointSaver | None = None,
):
    """O grafo do template `flow` do agente, com o avaliador montado para ele e só as regras
    ligadas a ele."""
    mandates = catalog.active(today, agent.id)
    return FLOWS[agent.flow](source, evaluator, mandates, today, checkpointer)
