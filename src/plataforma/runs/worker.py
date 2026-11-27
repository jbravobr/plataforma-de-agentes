import logging
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
from typing import Any
from uuid import UUID

import anthropic
from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import AgentRegistry
from plataforma.config import ConfigError
from plataforma.confluence.ports import ConfluenceError
from plataforma.domain import DomainError
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.ports import Evaluator, IssueNotFoundError, IssueSource
from plataforma.factory import build_agent_graph
from plataforma.gabarito.service import GabaritoService
from plataforma.generation.ports import Generator, GeneratorOutputError, GeneratorRefusedError
from plataforma.jira.access import JiraError, JiraNotConnectedError, JiraReconnectRequiredError
from plataforma.logs import bound
from plataforma.proposals.ports import ProposerOutputError, ProposerRefusedError
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, Claim, ErrorCode, Failed, Outcome, Succeeded

logger = logging.getLogger(__name__)

Handler = Callable[[Claim], Outcome]
Sweep = Callable[[], list[UUID]]
SourceFactory = Callable[[UUID], IssueSource]

ERROR_CODES: dict[type[Exception], ErrorCode] = {
    ProposerRefusedError: "llm_refusal",
    ProposerOutputError: "invalid_llm_output",
    GeneratorRefusedError: "llm_refusal",
    GeneratorOutputError: "invalid_llm_output",
    ConfluenceError: "confluence_error",
    IssueNotFoundError: "issue_not_found",
    JiraNotConnectedError: "jira_not_connected",
    JiraReconnectRequiredError: "jira_reconnect_required",
    JiraError: "jira_error",
    anthropic.APIError: "llm_error",
    ConfigError: "config_error",
    DomainError: "domain_rule",
}


def error_code(exc: Exception) -> ErrorCode:
    for cls in type(exc).__mro__:
        if cls in ERROR_CODES:
            return ERROR_CODES[cls]
    return "internal_error"


def run_graph(graph: Any, payload: Any, config: dict, queue: RunQueue, claim: Claim) -> None:
    """Roda o grafo até o fim ou até um interrupt, gravando um evento por nó concluído. O nó
    que devolve `event_detail` no estado põe esse detalhe (ids e contagens, nunca texto da
    issue) no evento dele."""
    started = time.perf_counter()
    updates = graph.stream(payload, config, stream_mode="updates", durability="sync")
    for update in updates:
        for node, values in update.items():
            if node.startswith("__"):
                continue
            finished = time.perf_counter()
            duration_ms = round((finished - started) * 1000)
            detail = values.get("event_detail") if isinstance(values, dict) else None
            queue.record_node(claim, node, duration_ms, **(detail or {}))
            logger.info("nó concluído", extra={"node": node, "duration_ms": duration_ms})
            started = finished


class AgentRunner:
    """Roda o grafo do agente do run, montado pela factory, com checkpoint no thread do run.

    Lê os Mandates vigentes do catálogo a cada run: uma aprovação vale sem reiniciar o
    worker. Se um worker anterior morreu no meio, o grafo continua do último nó gravado.
    """

    def __init__(
        self,
        *,
        agents: AgentRegistry,
        sources: SourceFactory,
        evaluators: Mapping[str, Evaluator],
        catalog: MandateCatalog,
        checkpointer: BaseCheckpointSaver,
        queue: RunQueue,
        today: Callable[[], date],
    ):
        self._agents = agents
        self._sources = sources
        self._evaluators = evaluators
        self._catalog = catalog
        self._checkpointer = checkpointer
        self._queue = queue
        self._today = today

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, AgentRunInput)
        agent = self._agents.get(run.job.agent_id)
        evaluator = self._evaluators[agent.id]
        graph = build_agent_graph(
            agent,
            source=self._sources(run.requested_by),
            evaluator=evaluator,
            catalog=self._catalog,
            today=self._today(),
            checkpointer=self._checkpointer,
        )
        config = {"configurable": {"thread_id": str(run.thread_id)}}
        state = graph.get_state(config)
        if "evaluation" not in state.values:
            payload = None if state.next else {"issue_key": run.job.issue_key}
            run_graph(graph, payload, config, self._queue, claim)
            state = graph.get_state(config)
        values = state.values
        result = values.get("result")
        return Succeeded(
            evaluation=values["evaluation"],
            snapshot=values["snapshot"],
            model_alias=evaluator.model_alias,
            prompt_version=evaluator.prompt_version,
            usage=result.usage if result else None,
        )


class SuiteEvalRunner:
    """Roda o gabarito com o avaliador do agente da suite e, se ele é gerador, com o gerador
    dele; o EvalRun gravado tem o id do run da fila."""

    def __init__(
        self,
        service: GabaritoService,
        agents: AgentRegistry,
        evaluators: Mapping[str, Evaluator],
        generators: Mapping[str, Generator] | None = None,
    ):
        self._service = service
        self._agents = agents
        self._evaluators = evaluators
        self._generators = generators or {}

    def __call__(self, claim: Claim) -> Outcome:
        job = claim.run.job
        agent_id = self._agents.get(job.agent_id).id
        run = self._service.run_suite(
            job.suite_id,
            self._evaluators[agent_id],
            git_sha=None,
            run_id=str(claim.run.id),
            generator=self._generators.get(agent_id),
        )
        return Succeeded(model_alias=run.model_alias, prompt_version=run.prompt_version)


@contextmanager
def _heartbeat(queue: RunQueue, claim: Claim, every: float) -> Iterator[None]:
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(every):
            try:
                if not queue.heartbeat(claim):
                    logger.warning("lease perdido", extra={"run_id": str(claim.run.id)})
                    return
            except Exception:
                logger.exception("heartbeat falhou", extra={"run_id": str(claim.run.id)})

    thread = threading.Thread(target=beat, name=f"heartbeat-{claim.run.id}", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


class Worker:
    def __init__(
        self,
        queue: RunQueue,
        handlers: Mapping[str, Handler],
        *,
        heartbeat_every: float,
        sweep: Sweep = list,
    ):
        self._queue = queue
        self._handlers = handlers
        self._heartbeat_every = heartbeat_every
        self._sweep = sweep

    def _execute(self, claim: Claim) -> Outcome:
        try:
            return self._handlers[claim.run.job.kind](claim)
        except Exception as exc:
            code = error_code(exc)
            log = logger.exception if code == "internal_error" else logger.warning
            log("execução falhou", extra={"error_code": code, "error": type(exc).__name__})
            return Failed(error_code=code)

    def run_once(self) -> bool:
        """Devolve lease vencido à fila, encerra propostas vencidas ou cujo run terminou, pega
        um run e o executa. False se a fila está vazia."""
        for run_id, status in self._queue.reap_expired():
            logger.warning("lease vencido", extra={"run_id": str(run_id), "result": status})
        for proposal_id in self._sweep():
            logger.info("proposta encerrada na varredura", extra={"proposal_id": str(proposal_id)})
        claim = self._queue.claim()
        if claim is None:
            return False
        run = claim.run
        with bound(run_id=str(run.id), thread_id=str(run.thread_id), attempt=claim.attempt):
            logger.info("execução iniciada")
            started = time.perf_counter()
            with _heartbeat(self._queue, claim, self._heartbeat_every):
                outcome = self._execute(claim)
            recorded = self._queue.finish(claim, outcome)
            logger.info(
                "execução terminada" if recorded else "resultado descartado: lease perdido",
                extra={
                    "result": outcome.kind,
                    "error_code": getattr(outcome, "error_code", None),
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                },
            )
        return True

    def run_forever(self, stop: threading.Event, poll_seconds: float) -> None:
        while not stop.is_set():
            try:
                busy = self.run_once()
            except Exception:
                logger.exception("ciclo do worker falhou; tentando de novo")
                busy = False
            if not busy:
                stop.wait(poll_seconds)
