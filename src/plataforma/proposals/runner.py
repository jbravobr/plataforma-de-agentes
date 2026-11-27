from typing import Any
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from plataforma.proposals.graph import ProposalDeps, ProposalState, build_proposal_graph
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import Claim, Outcome, ProposalInput, Succeeded, Waiting
from plataforma.runs.worker import run_graph


class ProposalRunner:
    """Roda o grafo da proposta no thread do run.

    O primeiro claim vai até o interrupt de `await_approval` e devolve `Waiting`. Depois que
    alguém aprova, o run volta à fila e o claim seguinte retoma com `Command(resume=...)` até
    a escrita. Um worker que morre no meio deixa o checkpoint do último nó concluído, e o
    próximo continua dali.
    """

    def __init__(self, *, deps: ProposalDeps, checkpointer: BaseCheckpointSaver, queue: RunQueue):
        self._deps = deps
        self._checkpointer = checkpointer
        self._queue = queue

    def _model(self, values: ProposalState) -> dict[str, Any]:
        drafted = values.get("drafted")
        return {
            "model_alias": self._deps.proposer.model_alias,
            "prompt_version": self._deps.proposer.prompt_version,
            "usage": drafted.usage if drafted else None,
        }

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, ProposalInput)
        graph = build_proposal_graph(self._deps, run, self._checkpointer)
        config = {"configurable": {"thread_id": str(run.thread_id)}}
        start = {"source_run_id": str(run.job.source_run_id), "mandate_id": run.job.mandate_id}
        while True:
            state = graph.get_state(config)
            if state.interrupts:
                proposal_id = UUID(state.values["proposal_id"])
                if self._deps.proposals.get(proposal_id).status == "pending":
                    return Waiting(proposal_id=proposal_id, **self._model(state.values))
                payload: Any = Command(resume=str(proposal_id))
            elif state.next or not state.values:
                payload = None if state.next else start
            else:
                return Succeeded(**self._model(state.values))
            run_graph(graph, payload, config, self._queue, claim)
