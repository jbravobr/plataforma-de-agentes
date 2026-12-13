from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import AgentRegistry
from plataforma.factory import billed_alias, build_agent_graph, run_result
from plataforma.modelo.medidor import cobrar
from plataforma.pinning import hold, of_agent
from plataforma.ports import Ports, RunContext
from plataforma.proposals.runner import drive_until_decision
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import Claim, GenerationInput, Outcome


class GenerationRunner:
    """Roda o grafo do template do agente gerador no thread do run, até a proposta esperar
    decisão e, depois da aprovação, até a publicação, sempre com o TOML da primeira execução
    (`hold`)."""

    def __init__(
        self,
        *,
        agents: AgentRegistry,
        ports: Ports,
        checkpointer: BaseCheckpointSaver,
        queue: RunQueue,
    ):
        self._ports = ports
        self._agents = agents
        self._checkpointer = checkpointer
        self._queue = queue

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, GenerationInput)
        agent_id = run.job.agent_id
        agent = hold(self._queue, run, lambda: of_agent(self._agents, agent_id)).agents[agent_id]
        cobrar(billed_alias(agent, self._ports))
        context = RunContext(agent, run, self._ports, self._ports.clock().date())
        graph = build_agent_graph(agent, context, self._checkpointer)

        def model(values: dict[str, Any]) -> dict[str, Any]:
            return run_result(agent, self._ports, values)

        config = {"configurable": {"thread_id": str(run.thread_id)}}
        start = {"issue_key": run.job.issue_key, "options": run.job.options}
        return drive_until_decision(
            graph, config, start, claim, self._queue, self._ports.proposals, model
        )
