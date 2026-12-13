"""Execução de um workflow de agentes: o grafo pai, com um nó por passo, e o runner do job
`workflow`.

O nó de cada passo decide pelo `when`, cria (ou acha) o run filho do passo e roda nele o grafo
do agente, montado pela factory, como subgrafo: o checkpointer é o do pai, então um passo
concluído não roda de novo na retomada e um passo interrompido continua do último nó salvo. A
proposta de um passo pausa o pai; a decisão o retoma, o passo segue (aprovada) ou termina
(recusada ou vencida), e `on_fail` decide se o workflow para."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from plataforma.agents import JOBS, AgentDefinition, AgentRegistry
from plataforma.domain import Frozen
from plataforma.evaluation.types import FindingStatus
from plataforma.factory import agent_input, billed_alias, build_agent_graph, run_result
from plataforma.generation.graph import artifact_id, page_title
from plataforma.generation.types import ContextPage
from plataforma.generators.catalog import agent_options
from plataforma.modelo.medidor import cobrar, medir
from plataforma.pinning import hold, of_workflow
from plataforma.ports import Ports, RunContext
from plataforma.proposals.types import PageProposal, ProposalStatus
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import (
    Claim,
    ErrorCode,
    Failed,
    Outcome,
    Run,
    RunStatus,
    Succeeded,
    Waiting,
    WorkflowRunInput,
)
from plataforma.runs.worker import failed, record_nodes, run_graph
from plataforma.workflows.definition import (
    Condition,
    Step,
    WorkflowDefinition,
    WorkflowRegistry,
)

StepStatus = Literal["succeeded", "failed", "not_applied", "skipped"]
"""Como o passo terminou: rodou até o fim (gerador: com a proposta aplicada); falhou com
erro; a proposta foi recusada, venceu ou não chegou ao Confluence; ou não rodou pelo `when`."""


class StepRecord(Frozen):
    status: StepStatus
    run_id: UUID | None = None
    overall: FindingStatus | None = None
    proposal_id: UUID | None = None
    proposal_status: ProposalStatus | None = None
    error_code: ErrorCode | None = None
    reason: str | None = None

    def produced(self) -> dict[str, str]:
        """O que o passo deixa para o `when` dos seguintes, pelo campo da linguagem."""
        found = {"overall": self.overall, "status": self.proposal_status}
        return {field: value for field, value in found.items() if value is not None}


WORKFLOW_STATE_TYPES = (StepRecord,)
ProgressStatus = Literal[
    "pending", "running", "waiting", "succeeded", "failed", "not_applied", "skipped", "not_run"
]
"""Onde o passo está: além de como terminou (StepStatus), ainda não começou (pending), roda
ou espera a decisão da proposta, ou não vai rodar porque o workflow terminou antes (not_run)."""


class StepProgress(Frozen):
    """Um passo do workflow num run: o run filho, a proposta e o motivo de não ter rodado."""

    id: str
    agent_id: str
    status: ProgressStatus
    run_id: UUID | None = None
    overall: FindingStatus | None = None
    proposal_id: UUID | None = None
    proposal_status: ProposalStatus | None = None
    error_code: ErrorCode | None = None
    reason: str | None = None


CHILD_PROGRESS: dict[RunStatus, ProgressStatus] = {
    "queued": "running",
    "running": "running",
    "waiting": "waiting",
    "succeeded": "succeeded",
    "failed": "failed",
    "cancelled": "not_applied",
}
"""O passo cujo run filho existe e o pai ainda não gravou como terminou: o status do filho. O
filho termina sem registro quando o pai termina antes (worker_lost, definition_changed) e
`_end_steps` o falha ou cancela."""


def progress(
    workflow: WorkflowDefinition,
    finished: bool,
    records: Mapping[str, StepRecord],
    children: Mapping[str, Run],
) -> list[StepProgress]:
    """Cada passo do workflow na ordem do TOML. Passo que terminou: como terminou; com run
    filho e sem registro: pelo status do filho (CHILD_PROGRESS); sem nenhum dos dois: pending,
    ou not_run se o run do workflow já terminou (com o passo que o parou no motivo)."""
    stopped = next(
        (
            step.id
            for step in workflow.steps
            if step.id in records
            and records[step.id].status != "succeeded"
            and step.on_fail == "stop"
        ),
        None,
    )
    found: list[StepProgress] = []
    for step in workflow.steps:
        base = {"id": step.id, "agent_id": step.agent}
        record, child = records.get(step.id), children.get(step.id)
        if record is not None:
            found.append(StepProgress(**base, **record.model_dump()))
        elif child is not None:
            found.append(
                StepProgress(
                    **base,
                    status=CHILD_PROGRESS[child.status],
                    run_id=child.id,
                    proposal_id=child.proposal_id,
                    error_code=child.error_code,
                )
            )
        elif finished:
            reason = f"o workflow parou no passo {stopped}" if stopped else None
            found.append(StepProgress(**base, status="not_run", reason=reason))
        else:
            found.append(StepProgress(**base, status="pending"))
    return found


"""Tipos do estado do grafo pai que voltam do checkpoint, além dos dos agentes."""


def _merge(left: dict, right: dict) -> dict:
    return {**left, **right}


class WorkflowState(TypedDict, total=False):
    issue_key: str
    steps: Annotated[dict[str, StepRecord], _merge]
    pages: Annotated[dict[str, ContextPage], _merge]
    """O artefato de cada passo gerador com a proposta aplicada, como página de contexto."""
    stopped: str
    """O passo em que o workflow parou por `on_fail = "stop"`."""


def unmet(condition: Condition | None, steps: Mapping[str, StepRecord]) -> str | None:
    """None quando o passo roda; senão, o motivo de não rodar."""
    if condition is None:
        return None
    record = steps.get(condition.step)
    value = record.produced().get(condition.field) if record else None
    if value is None:
        return f"{condition}: o passo {condition.step} não produziu {condition.field}"
    if value not in condition.values:
        return f"{condition}: {condition.field} de {condition.step} é {value}"
    return None


@dataclass(frozen=True)
class WorkflowContext:
    """O que os nós do grafo pai usam: o workflow, o claim do run dele, os agentes, as portas
    e a fila."""

    workflow: WorkflowDefinition
    claim: Claim
    agents: AgentRegistry
    ports: Ports
    queue: RunQueue

    @property
    def run(self) -> Run:
        return self.claim.run

    @property
    def job(self) -> WorkflowRunInput:
        assert isinstance(self.run.job, WorkflowRunInput)
        return self.run.job


def _page(
    agent: AgentDefinition, ports: Ports, values: dict[str, Any], proposal: PageProposal
) -> ContextPage:
    """O artefato publicado do passo como página de contexto para os passos seguintes, com as
    páginas do Confluence de onde ele veio: quem vê a proposta de um passo seguinte precisa
    ler também essas."""
    artifact = ports.generators[agent.id].artifact_type.model_validate(values["artifact"])
    issue = values["context"].issue
    return ContextPage(
        page_id=artifact_id(agent.id, issue.issue_key, artifact.KIND),
        title=page_title(issue, artifact.LABEL),
        url=proposal.page_url or "",
        text=artifact.render_text(),
        truncated=False,
        sources=proposal.payload.sources,
    )


class StepNode:
    """O nó de um passo no grafo pai."""

    def __init__(self, step: Step, context: WorkflowContext):
        self._step = step
        self._context = context
        self._agent = context.agents.get(step.agent)

    def _ended(self, record: StepRecord, page: ContextPage | None = None) -> dict[str, Any]:
        """Grava como o passo terminou no run do workflow e devolve a atualização do estado."""
        step, context = self._step, self._context
        context.queue.record_step(context.run.id, step.id, record.model_dump(mode="json"))
        update: dict[str, Any] = {"steps": {step.id: record}}
        if page is not None:
            update["pages"] = {step.id: page}
        if record.status != "succeeded" and step.on_fail == "stop":
            update["stopped"] = step.id
        return update

    def _closed(self, child: Run) -> StepRecord:
        """O passo cujo run filho já terminou sem o subgrafo chegar ao fim: a proposta foi
        recusada ou venceu (cancelled), ou o passo falhou antes de o nó devolver."""
        if child.status == "failed":
            return StepRecord(status="failed", run_id=child.id, error_code=child.error_code)
        proposal = self._context.ports.proposals.get(child.proposal_id)
        return StepRecord(
            status="not_applied",
            run_id=child.id,
            proposal_id=proposal.id,
            proposal_status=proposal.status,
        )

    def _finished(self, child: Run, values: dict[str, Any]) -> dict[str, Any]:
        agent, ports = self._agent, self._context.ports
        self._context.queue.finish_step(child.id, Succeeded(**run_result(agent, ports, values)))
        if agent.flow == "evaluation":
            record = StepRecord(
                status="succeeded", run_id=child.id, overall=values["evaluation"].overall
            )
            return self._ended(record)
        proposal = ports.proposals.get(UUID(values["proposal_id"]))
        applied = proposal.status == "applied"
        record = StepRecord(
            status="succeeded" if applied else "not_applied",
            run_id=child.id,
            proposal_id=proposal.id,
            proposal_status=proposal.status,
        )
        page = _page(agent, ports, values, proposal) if applied else None
        return self._ended(record, page)

    def __call__(self, state: WorkflowState) -> dict[str, Any]:
        step, context, agent = self._step, self._context, self._agent
        reason = unmet(step.when, state.get("steps", {}))
        if reason is not None:
            return self._ended(StepRecord(status="skipped", reason=reason))
        issue_key = context.job.issue_key
        options = agent_options(agent, {**step.options, **context.job.options.get(step.id, {})})
        job = JOBS[agent.flow].model_validate(
            {"agent_id": agent.id, "issue_key": issue_key}
            | ({"options": options} if agent.flow == "generation" else {})
        )
        child = context.queue.start_step(context.run, step.id, job)
        if child.status in ("cancelled", "failed"):
            return self._ended(self._closed(child))
        pages = state.get("pages", {})
        given = [pages[source] for source in step.inputs if source in pages]
        run_context = RunContext(agent, child, context.ports, context.ports.clock().date())
        graph = build_agent_graph(agent, run_context, None)
        with medir(child.usage) as medidor:
            cobrar(billed_alias(agent, context.ports))
            try:
                updates = graph.stream(
                    agent_input(agent, issue_key, options, given),
                    stream_mode=["updates", "values"],
                )
                values = record_nodes(updates, context.queue, context.claim, target=child.id)
            except GraphBubbleUp:
                raise
            except Exception as exc:
                falha = failed(exc, medidor)
                context.queue.finish_step(child.id, falha)
                record = StepRecord(status="failed", run_id=child.id, error_code=falha.error_code)
                return self._ended(record)
        return self._finished(child, values)


def build_workflow_graph(context: WorkflowContext, checkpointer: BaseCheckpointSaver | None):
    """Um nó por passo, na ordem do TOML; depois de cada passo, END se o workflow parou."""
    steps = context.workflow.steps
    graph = StateGraph(WorkflowState)
    for step in steps:
        graph.add_node(step.id, StepNode(step, context))
    graph.add_edge(START, steps[0].id)
    for step, following in zip(steps, steps[1:], strict=False):
        graph.add_conditional_edges(
            step.id,
            lambda state, target=following.id: END if state.get("stopped") else target,
            [following.id, END],
        )
    graph.add_edge(steps[-1].id, END)
    return graph.compile(checkpointer=checkpointer)


def outcome(values: Mapping[str, Any]) -> Outcome:
    """O run do workflow falha com o erro do passo que o parou por erro; parar pela condição
    ou por proposta não aplicada é um fim previsto do workflow."""
    stopped = values.get("stopped")
    record = values["steps"][stopped] if stopped else None
    if record is not None and record.status == "failed":
        return Failed(error_code=record.error_code)
    return Succeeded()


class WorkflowRunner:
    """Roda o grafo pai no thread do run do workflow, até a proposta de um passo esperar
    decisão ou até o fim. Um passo que espera fica em waiting junto com o pai. Só retoma com o
    TOML do workflow e os dos agentes dos passos iguais aos da primeira execução (`hold`)."""

    def __init__(
        self,
        *,
        workflows: WorkflowRegistry,
        agents: AgentRegistry,
        ports: Ports,
        checkpointer: BaseCheckpointSaver,
        queue: RunQueue,
    ):
        self._workflows = workflows
        self._agents = agents
        self._ports = ports
        self._checkpointer = checkpointer
        self._queue = queue

    def _steps(self, run: Run) -> Callable[[str], UUID]:
        known: dict[str, UUID] = {}

        def step_run(step_id: str) -> UUID:
            if step_id not in known:
                _, children = self._queue.steps_of(run.id)
                known.update({found: child.id for found, child in children.items()})
            return known[step_id]

        return step_run

    def _waiting(self, graph, config: dict, workflow: WorkflowDefinition, proposal_id: UUID):
        """O passo que espera a decisão grava o modelo e o uso de tokens do subgrafo até a
        proposta: o gasto do gerador entra no orçamento mesmo se a proposta for recusada. O
        subgrafo roda dentro do nó do passo, então o estado dele só está no checkpoint do
        namespace do passo (`<passo>:<task>`), no thread do pai."""
        task = next(task for task in graph.get_state(config).tasks if task.interrupts)
        step = next(step for step in workflow.steps if step.id == task.name)
        namespace = {**config["configurable"], "checkpoint_ns": f"{task.name}:{task.id}"}
        saved = self._checkpointer.get_tuple({"configurable": namespace})
        values = saved.checkpoint["channel_values"] if saved is not None else {}
        model = run_result(self._agents.get(step.agent), self._ports, values)
        return Waiting(
            proposal_id=proposal_id,
            **{key: value for key, value in model.items() if key in Waiting.model_fields},
        )

    def __call__(self, claim: Claim) -> Outcome:
        run = claim.run
        assert isinstance(run.job, WorkflowRunInput)
        workflow_id = run.job.workflow_id
        pinned = hold(
            self._queue, run, lambda: of_workflow(self._workflows, self._agents, workflow_id)
        )
        context = WorkflowContext(pinned.workflow, claim, self._agents, self._ports, self._queue)
        graph = build_workflow_graph(context, self._checkpointer)
        config = {"configurable": {"thread_id": str(run.thread_id)}}
        step_run = self._steps(run)
        while True:
            state = graph.get_state(config)
            if state.interrupts:
                proposal_id = UUID(state.interrupts[0].value["proposal_id"])
                if self._ports.proposals.get(proposal_id).status == "pending":
                    step = self._waiting(graph, config, pinned.workflow, proposal_id)
                    self._queue.finish_step(step_run(state.next[0]), step)
                    return Waiting(proposal_id=proposal_id)
                payload: Any = Command(resume=str(proposal_id))
            elif state.next or not state.values:
                payload = None if state.next else {"issue_key": run.job.issue_key}
            else:
                return outcome(state.values)
            run_graph(graph, payload, config, self._queue, claim)
