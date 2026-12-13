from collections.abc import Callable
from typing import Any
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from plataforma.agents import AgentRegistry
from plataforma.modelo.medidor import cobrar
from plataforma.ports import Ports, RunContext
from plataforma.proposals.graph import build_proposal_graph
from plataforma.proposals.repository import Proposals
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import Claim, Outcome, ProposalInput, Succeeded, Waiting
from plataforma.runs.worker import run_graph

ModelInfo = Callable[[dict[str, Any]], dict[str, Any]]
"""Alias, versão do prompt e uso de tokens do run, a partir do estado do grafo."""


def drive_until_decision(
    graph: Any,
    config: dict,
    start: dict[str, Any],
    claim: Claim,
    queue: RunQueue,
    proposals: Proposals,
    model: ModelInfo,
) -> Outcome:
    """Roda um grafo que abre uma proposta e espera a decisão (`await_approval`).

    O primeiro claim vai até o interrupt e devolve `Waiting`. Depois que alguém aprova, o run
    volta à fila e o claim seguinte retoma com `Command(resume=...)` até a escrita. Um worker
    que morre no meio deixa o checkpoint do último nó concluído, e o próximo continua dali.
    """
    while True:
        state = graph.get_state(config)
        if state.interrupts:
            proposal_id = UUID(state.values["proposal_id"])
            if proposals.get(proposal_id).status == "pending":
                return Waiting(proposal_id=proposal_id, **model(state.values))
            payload: Any = Command(resume=str(proposal_id))
        elif state.next or not state.values:
            payload = None if state.next else start
        else:
            return Succeeded(**model(state.values))
        run_graph(graph, payload, config, queue, claim)


class ProposalRunner:
    """Roda o grafo da proposta de correção no thread do run."""

    def __init__(
        self,
        *,
        agents: AgentRegistry,
        ports: Ports,
        checkpointer: BaseCheckpointSaver,
        queue: RunQueue,
    ):
        self._agents = agents
        self._ports = ports
        self._checkpointer = checkpointer
        self._queue = queue

    def _model(self, values: dict[str, Any]) -> dict[str, Any]:
        drafted = values.get("drafted")
        return {
            "model_alias": self._ports.proposer.model_alias,
            "prompt_version": self._ports.proposer.prompt_version,
            "usage": drafted.usage if drafted else None,
        }

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, ProposalInput)
        agent = self._agents.get(run.job.agent_id)
        cobrar(self._ports.proposer.model_alias)
        context = RunContext(agent, run, self._ports, self._ports.clock().date())
        graph = build_proposal_graph(context, self._checkpointer)
        config = {"configurable": {"thread_id": str(run.thread_id)}}
        start = {"source_run_id": str(run.job.source_run_id), "mandate_id": run.job.mandate_id}
        return drive_until_decision(
            graph, config, start, claim, self._queue, self._ports.proposals, self._model
        )
