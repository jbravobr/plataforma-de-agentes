from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, JsonValue

from plataforma.domain import DomainError, Frozen, canonical_hash
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.types import Evaluation, FindingStatus, IssueSnapshot

RunStatus = Literal["queued", "running", "waiting", "succeeded", "failed", "cancelled"]
RunEventKind = Literal[
    "queued", "started", "node_finished", "waiting", "succeeded", "failed", "requeued", "cancelled"
]
ErrorCode = Literal[
    "worker_lost",
    "issue_not_found",
    "jira_not_connected",
    "jira_reconnect_required",
    "jira_error",
    "confluence_error",
    "llm_error",
    "llm_refusal",
    "invalid_llm_output",
    "config_error",
    "domain_rule",
    "definition_changed",
    "budget_exceeded",
    "internal_error",
]
IssueKey = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*-[1-9][0-9]*$", max_length=50)]


class AgentRunInput(Frozen):
    kind: Literal["agent_run"] = "agent_run"
    agent_id: str
    issue_key: IssueKey


class SuiteEvalInput(Frozen):
    kind: Literal["suite_eval"] = "suite_eval"
    agent_id: str
    suite_id: str


class ProposalInput(Frozen):
    """Pede ao agente uma proposta de correção para o achado `fail` de um run de avaliação.
    `issue_key` é a do run de origem, copiada para listar e mostrar o run sem consultá-lo."""

    kind: Literal["proposal"] = "proposal"
    agent_id: str
    issue_key: IssueKey
    source_run_id: UUID
    mandate_id: str


class GenerationInput(Frozen):
    """Pede a um agente gerador um artefato a partir da issue e das páginas ligadas a ela.
    `options`: as opções que o agente aceita (ex.: os tipos de diagrama)."""

    kind: Literal["generation"] = "generation"
    agent_id: str
    issue_key: IssueKey
    options: dict[str, JsonValue] = Field(default_factory=dict)


class WorkflowRunInput(Frozen):
    """Pede um workflow de agentes para uma issue. `options`: por id do passo, as opções que
    trocam as do TOML; o pedido já as validou contra o agente do passo."""

    kind: Literal["workflow"] = "workflow"
    workflow_id: str
    issue_key: IssueKey
    options: dict[str, dict[str, JsonValue]] = Field(default_factory=dict)


class BuilderInput(Frozen):
    """Abre no GitHub o PR ou a issue de um pedido ao Builder aprovado."""

    kind: Literal["builder"] = "builder"
    builder_request_id: UUID


JobInput = (
    AgentRunInput
    | SuiteEvalInput
    | ProposalInput
    | GenerationInput
    | WorkflowRunInput
    | BuilderInput
)
JobKind = Literal["agent_run", "suite_eval", "proposal", "generation", "workflow", "builder"]
Job = Annotated[JobInput, Field(discriminator="kind")]


def request_hash(job: JobInput) -> str:
    return canonical_hash(job.model_dump(mode="json"))


class Run(Frozen):
    id: UUID
    thread_id: UUID
    job: Job
    requested_by: UUID
    idempotency_key: str | None
    request_hash: str
    status: RunStatus
    attempts: int
    lease_until: datetime | None
    error_code: ErrorCode | None
    evaluation: Evaluation | None
    snapshot: IssueSnapshot | None
    model_alias: str | None
    prompt_version: str | None
    usage: Usage | None
    proposal_id: UUID | None
    parent_run_id: UUID | None = None
    step_id: str | None = None
    definition: dict[str, JsonValue] | None = None
    """A definição que o run roda, gravada na primeira execução (PinnedDefinition)."""
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    payload_purged_at: datetime | None = None


class PayloadExpiredError(DomainError):
    """A retenção já apagou o snapshot e a avaliação do run."""


def evaluation_of(run: Run) -> Evaluation:
    """A avaliação de um run de agente concluído, se a retenção ainda não a apagou."""
    if run.payload_purged_at is not None:
        raise PayloadExpiredError(
            f"o conteúdo da execução {run.id} expirou pela retenção em "
            f"{run.payload_purged_at.date().isoformat()}"
        )
    return run.evaluation


class RunEvent(Frozen):
    id: int
    run_id: UUID
    at: datetime
    kind: RunEventKind
    node: str | None
    detail: dict[str, str | int | float | None]


class Claim(Frozen):
    """Um run reivindicado por um worker. `attempt` é o token de cerca: só quem tem o
    número atual de tentativas grava o resultado."""

    run: Run
    attempt: int


class Succeeded(Frozen):
    """`model_alias` e `prompt_version` vazios no run de workflow: os modelos são dos passos."""

    kind: Literal["succeeded"] = "succeeded"
    evaluation: Evaluation | None = None
    snapshot: IssueSnapshot | None = None
    model_alias: str | None = None
    prompt_version: str | None = None
    usage: Usage | None = None


class Failed(Frozen):
    """`model_alias` e `usage`: o que o run gastou antes de parar, quando parou no meio (o
    gabarito que chegou ao teto do orçamento entre dois casos). `reason`: o motivo que o
    provedor deu, sem nada do pedido; vai para o evento de falha."""

    kind: Literal["failed"] = "failed"
    error_code: ErrorCode
    model_alias: str | None = None
    usage: Usage | None = None
    reason: str | None = None


class Waiting(Frozen):
    """O run abriu a proposta e espera a decisão de uma pessoa, sem lease."""

    kind: Literal["waiting"] = "waiting"
    proposal_id: UUID
    model_alias: str | None = None
    prompt_version: str | None = None
    usage: Usage | None = None


Outcome = Annotated[Succeeded | Failed | Waiting, Field(discriminator="kind")]


class FindingFeedback(Frozen):
    id: UUID
    run_id: UUID
    mandate_id: str
    user_id: UUID
    agree: bool
    verdict: FindingStatus | None
    comment: str
    suite_id: str | None
    case_id: str | None
    created_at: datetime
