from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import AgentRegistry
from plataforma.generation.graph import GenerationDeps, build_generation_graph
from plataforma.proposals.runner import drive_until_decision
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import Claim, GenerationInput, Outcome


class GenerationRunner:
    """Roda o grafo do template do agente gerador no thread do run, até a proposta esperar
    decisão e, depois da aprovação, até a publicação."""

    def __init__(
        self,
        *,
        deps: GenerationDeps,
        agents: AgentRegistry,
        checkpointer: BaseCheckpointSaver,
        queue: RunQueue,
    ):
        self._deps = deps
        self._agents = agents
        self._checkpointer = checkpointer
        self._queue = queue

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, GenerationInput)
        agent = self._agents.get(run.job.agent_id)
        graph = build_generation_graph(self._deps, run, agent, self._checkpointer)
        generator = self._deps.generators[agent.id]

        def model(values: dict[str, Any]) -> dict[str, Any]:
            return {
                "model_alias": generator.model_alias,
                "prompt_version": generator.prompt_version,
                "usage": values.get("usage"),
            }

        config = {"configurable": {"thread_id": str(run.thread_id)}}
        start = {"issue_key": run.job.issue_key, "options": run.job.options}
        return drive_until_decision(
            graph, config, start, claim, self._queue, self._deps.proposals, model
        )
