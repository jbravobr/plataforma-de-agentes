import logging
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import anthropic
from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import AgentRegistry
from plataforma.budget import Budget, BudgetExceededError
from plataforma.config import ConfigError
from plataforma.confluence.ports import ConfluenceError
from plataforma.domain import DomainError
from plataforma.evaluation.ports import IssueNotFoundError, IssueSource
from plataforma.factory import agent_input, billed_alias, build_agent_graph, run_result
from plataforma.gabarito.measure import AgentMeasure
from plataforma.gabarito.service import GabaritoService
from plataforma.generation.ports import GeneratorOutputError, GeneratorRefusedError
from plataforma.jira.access import JiraError, JiraNotConnectedError, JiraReconnectRequiredError
from plataforma.logs import bound
from plataforma.modelo.gateway import failure_log_fields
from plataforma.modelo.medidor import Medidor, cobrar, medir
from plataforma.modelo.provedor import ErroDoProvedor, LimiteEsgotado
from plataforma.pinning import DefinitionChangedError, hold, of_agent
from plataforma.ports import Ports, RunContext
from plataforma.proposals.ports import ProposerOutputError, ProposerRefusedError
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, Claim, ErrorCode, Failed, Outcome, Succeeded

logger = logging.getLogger(__name__)

Handler = Callable[[Claim], Outcome]
Sweep = Callable[[], list[UUID]]
Housekeeping = Callable[[], object]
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
    ErroDoProvedor: "llm_error",
    LimiteEsgotado: "budget_exceeded",
    ConfigError: "config_error",
    DefinitionChangedError: "definition_changed",
    DomainError: "domain_rule",
}


def error_code(exc: Exception) -> ErrorCode:
    for cls in type(exc).__mro__:
        if cls in ERROR_CODES:
            return ERROR_CODES[cls]
    return "internal_error"


def log_failure(exc: Exception) -> ErrorCode:
    code = error_code(exc)
    extra = {"error_code": code, **failure_log_fields(exc)}
    if code == "internal_error":
        logger.error("execução falhou", exc_info=exc, extra=extra)
    else:
        logger.warning("execução falhou", extra=extra)
    return code


def failed(exc: Exception, medidor: Medidor) -> Failed:
    """O run que parou na exceção: o código, o motivo que o provedor deu e o que já gastou."""
    reason = exc.motivo if isinstance(exc, ErroDoProvedor) else None
    return Failed(error_code=log_failure(exc), reason=reason, **medidor.gasto())


def record_nodes(
    updates: Iterator[Any], queue: RunQueue, claim: Claim, target: UUID | None = None
) -> dict[str, Any]:
    """Grava um evento por nó concluído, em `target` ou no run do claim, e devolve o último
    estado. `updates` é um stream de um nível com os modos updates e values: o LangGraph só
    roda o nó seguinte depois que o evento do anterior está gravado. O nó que devolve
    `event_detail` no estado põe esse detalhe (ids e contagens, nunca texto da issue) no
    evento dele."""
    started = time.perf_counter()
    state: dict[str, Any] = {}
    for mode, chunk in updates:
        if mode == "values":
            state = chunk
            continue
        for node, values in chunk.items():
            if node.startswith("__"):
                continue
            finished = time.perf_counter()
            duration_ms = round((finished - started) * 1000)
            detail = values.get("event_detail") if isinstance(values, dict) else None
            queue.record_node(claim, node, duration_ms, target=target, **(detail or {}))
            logger.info("nó concluído", extra={"node": node, "duration_ms": duration_ms})
            started = finished
    return state


def run_graph(graph: Any, payload: Any, config: dict, queue: RunQueue, claim: Claim) -> None:
    """Roda o grafo até o fim ou até um interrupt, gravando um evento por nó concluído. Num
    run de workflow, o nó de cada passo grava os eventos do subgrafo dele (StepNode)."""
    updates = graph.stream(payload, config, stream_mode=["updates", "values"], durability="sync")
    record_nodes(updates, queue, claim)


class AgentRunner:
    """Roda o grafo do agente do run, montado pela factory, com checkpoint no thread do run.

    Lê os Mandates vigentes do catálogo a cada run: uma aprovação vale sem reiniciar o
    worker. Se um worker anterior morreu no meio, o grafo continua do último nó gravado, desde
    que o TOML do agente seja o da primeira execução (`hold`).
    """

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

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, AgentRunInput)
        agent_id = run.job.agent_id
        agent = hold(self._queue, run, lambda: of_agent(self._agents, agent_id)).agents[agent_id]
        cobrar(billed_alias(agent, self._ports))
        context = RunContext(agent, run, self._ports, self._ports.clock().date())
        graph = build_agent_graph(agent, context, self._checkpointer)
        config = {"configurable": {"thread_id": str(run.thread_id)}}
        state = graph.get_state(config)
        if "evaluation" not in state.values:
            payload = None if state.next else agent_input(agent, run.job.issue_key)
            run_graph(graph, payload, config, self._queue, claim)
            state = graph.get_state(config)
        return Succeeded(**run_result(agent, self._ports, state.values))


class SuiteEvalRunner:
    """Roda o gabarito com o workflow do agente da suite, o avaliador dele e, se ele gera, o
    gerador dele; o EvalRun gravado tem o id do run da fila. O run grava o uso de tokens dos
    casos, que conta no orçamento do agente, com o alias que gastou (o EvalRun guarda os dois
    aliases do agente gerador). Entre um caso e o seguinte confere o teto do agente: chegou,
    o eval para com budget_exceeded e grava o que os casos medidos gastaram."""

    def __init__(
        self, service: GabaritoService, agents: AgentRegistry, ports: Ports, budget: Budget
    ):
        self._service = service
        self._agents = agents
        self._ports = ports
        self._budget = budget

    def __call__(self, claim: Claim) -> Outcome:
        job = claim.run.job
        agent = self._agents.get(job.agent_id)
        evaluator, generator = (
            self._ports.evaluators[agent.id],
            self._ports.generators.get(agent.id),
        )
        billed = (generator or evaluator).model_alias
        cobrar(billed)
        measure = AgentMeasure(
            agent,
            evaluator,
            generator,
            self._ports.config,
            claim.run,
            guard=lambda used: self._budget.check_room(agent.id, billed, used),
        )
        try:
            run = self._service.run_suite(job.suite_id, measure, None, str(claim.run.id))
        except BudgetExceededError as exc:
            logger.warning("eval parado pelo orçamento", extra={"error": str(exc)})
            return Failed(error_code="budget_exceeded", model_alias=billed, usage=measure.usage())
        return Succeeded(
            model_alias=measure.billed_alias,
            prompt_version=run.prompt_version,
            usage=measure.usage(),
        )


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
        retention: Housekeeping = lambda: None,
    ):
        self._queue = queue
        self._handlers = handlers
        self._heartbeat_every = heartbeat_every
        self._sweep = sweep
        self._retention = retention

    def _execute(self, claim: Claim) -> Outcome:
        with medir(claim.run.usage) as medidor:
            try:
                return self._handlers[claim.run.job.kind](claim)
            except Exception as exc:
                return failed(exc, medidor)

    def run_once(self) -> bool:
        """Devolve lease vencido à fila, encerra propostas vencidas ou cujo run terminou, aplica
        a retenção do dia, pega um run e o executa. False se a fila está vazia."""
        for run_id, status in self._queue.reap_expired():
            logger.warning("lease vencido", extra={"run_id": str(run_id), "result": status})
        for proposal_id in self._sweep():
            logger.info("proposta encerrada na varredura", extra={"proposal_id": str(proposal_id)})
        if report := self._retention():
            logger.info("retenção aplicada", extra={"result": repr(report)})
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
