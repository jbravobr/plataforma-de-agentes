from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, model_validator

from plataforma.agents import JOBS, Flow, IssueWithOptionsInput
from plataforma.api.deps import AppContext, Context, CurrentUser
from plataforma.api.errors import BUDGET_EXCEEDED, ErrorBody
from plataforma.api.pagination import Page, decode_cursor, encode_cursor
from plataforma.api.routes.skills import AgentWorkflowView, workflow_view
from plataforma.domain import Frozen
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.types import Evaluation, FindingStatus, IssueSnapshot
from plataforma.generators.catalog import generator_sections, input_model
from plataforma.pinning import pinned_workflow
from plataforma.proposals.types import FindingProposal
from plataforma.runs.lifecycle import FINAL
from plataforma.runs.types import (
    ErrorCode,
    FindingFeedback,
    JobKind,
    ProposalInput,
    Run,
    RunEvent,
    RunStatus,
    WorkflowRunInput,
)
from plataforma.workflows.definition import WorkflowNotFoundError
from plataforma.workflows.run import StepProgress, StepRecord, progress

router = APIRouter(tags=["execuções"])

ERROR_MESSAGES: dict[ErrorCode, str] = {
    "worker_lost": "a execução foi interrompida várias vezes e desistimos",
    "issue_not_found": "a issue não existe ou você não tem permissão para lê-la",
    "jira_not_connected": "conecte sua conta do Jira para executar",
    "jira_reconnect_required": "reconecte sua conta do Jira",
    "jira_error": "o Jira respondeu com erro",
    "confluence_error": "o Confluence respondeu com erro",
    "llm_error": "o modelo de linguagem não respondeu",
    "llm_refusal": "o modelo recusou propor a correção",
    "invalid_llm_output": "o modelo não devolveu a proposta no formato pedido",
    "config_error": "a configuração do servidor está incompleta",
    "domain_rule": "a execução foi recusada por uma regra do domínio",
    "definition_changed": "a definição do agente ou do workflow mudou desde que a execução "
    "começou; peça uma execução nova",
    "budget_exceeded": "o orçamento diário do agente acabou no meio da execução; o que ela "
    "gastou até ali conta no dia",
    "internal_error": "erro interno",
}
Limit = Annotated[int, Query(ge=1, le=100)]


class AgentView(BaseModel):
    id: str
    version: str = Field(description="Versão SemVer do TOML do agente.")
    name: str
    description: str
    flow: Flow = Field(
        description="Sai do workflow. evaluation: avalia a issue; generation: um nó gera um "
        "artefato (Skill artifact.generate.*) e o agente propõe publicá-lo no Confluence."
    )
    input_schema: dict
    sections: list[str] = Field(
        description="Gerador: as seções do artefato, os campos lógicos que as regras dele "
        "citam em `fields`. Avaliação: vazia; os campos vêm de /jira/fields."
    )
    proposals: bool = Field(
        description="Se oferece propor correção de um achado fail: jira.issue.propose_update@1 "
        "nas permissões do agente."
    )
    suite: str | None = Field(description="Gabarito padrão do agente.")
    skills: list[str] = Field(description="As Skills que as permissões do agente liberam.")
    workflow: AgentWorkflowView = Field(description="Os nós (cada um uma Skill) e as arestas.")


class CreateRun(Frozen):
    """`input.options` só para agente cujo `input_schema` as aceita."""

    input: IssueWithOptionsInput
    idempotency_key: str = Field(min_length=1, max_length=200)


class RunAccepted(BaseModel):
    run_id: UUID
    status: RunStatus


class RunError(BaseModel):
    code: ErrorCode
    message: str


def run_error(run: Run) -> RunError | None:
    if run.error_code is None:
        return None
    return RunError(code=run.error_code, message=ERROR_MESSAGES[run.error_code])


class RunSummary(BaseModel):
    id: UUID
    kind: JobKind = Field(
        description="agent_run: avaliação da issue; proposal: proposta de correção de um achado "
        "fail de outra avaliação; suite_eval: eval de gabarito; generation: geração de "
        "artefato; workflow: workflow de agentes."
    )
    source_run_id: UUID | None = Field(description="Proposta: a avaliação que achou o fail.")
    mandate_id: str | None = Field(description="Proposta: o Mandate do achado.")
    agent_id: str | None = Field(description="Vazio só no run de workflow.")
    workflow_id: str | None = Field(description="Run de workflow: o workflow.")
    parent_run_id: UUID | None = Field(description="Passo de workflow: o run do workflow.")
    step_id: str | None = Field(description="Passo de workflow: o id do passo.")
    issue_key: str
    status: RunStatus
    overall: FindingStatus | None
    error: RunError | None
    created_at: datetime
    finished_at: datetime | None
    payload_purged_at: datetime | None = Field(
        description="Quando a retenção apagou o snapshot, a avaliação e os eventos do run; "
        "o veredito some junto. null enquanto o conteúdo existe."
    )


class RunDetail(RunSummary):
    attempts: int
    evaluation: Evaluation | None
    snapshot: IssueSnapshot | None
    model_alias: str | None
    prompt_version: str | None
    usage: Usage | None
    started_at: datetime | None
    feedback: list[FindingFeedback]
    proposal_id: UUID | None
    proposals: list[FindingProposal] = Field(
        description="Pedidos de proposta feitos a partir dos achados desta execução, do mais "
        "antigo ao mais novo. Um achado tem no máximo um com o run ainda não terminado."
    )
    steps: list[StepProgress] | None = Field(
        description="Run de workflow: cada passo na ordem do TOML, com o run filho, a proposta "
        "e o motivo de não ter rodado. null nos outros runs."
    )


def _summary(run: Run) -> dict:
    proposal = run.job if isinstance(run.job, ProposalInput) else None
    workflow = run.job if isinstance(run.job, WorkflowRunInput) else None
    return {
        "id": run.id,
        "kind": run.job.kind,
        "source_run_id": proposal and proposal.source_run_id,
        "mandate_id": proposal and proposal.mandate_id,
        "agent_id": None if workflow else run.job.agent_id,
        "workflow_id": workflow and workflow.workflow_id,
        "parent_run_id": run.parent_run_id,
        "step_id": run.step_id,
        "issue_key": run.job.issue_key,
        "status": run.status,
        "overall": run.evaluation.overall if run.evaluation else None,
        "error": run_error(run),
        "created_at": run.created_at,
        "finished_at": run.finished_at,
        "payload_purged_at": run.payload_purged_at,
    }


class FeedbackRequest(Frozen):
    """Discordar com `suite_id` propõe um caso no gabarito: o snapshot da execução fica
    visível a todo arquiteto. `verdict` é o veredito que você considera correto."""

    agree: bool
    comment: str = Field(default="", max_length=4000)
    verdict: FindingStatus | None = None
    suite_id: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "FeedbackRequest":
        if self.agree and (self.verdict or self.suite_id):
            raise ValueError("concordo não leva verdict nem suite_id")
        if self.suite_id and (self.verdict is None or not self.comment.strip()):
            raise ValueError("propor caso no gabarito exige verdict e comment")
        return self


@router.get("/agents")
def list_agents(_user: CurrentUser, ctx: Context) -> list[AgentView]:
    sections = generator_sections(ctx.agents)
    return [
        AgentView(
            id=agent.id,
            version=agent.version,
            name=agent.name,
            description=agent.description,
            flow=agent.flow,
            proposals=agent.proposals,
            suite=agent.suite,
            skills=list(agent.permissions.skills),
            workflow=workflow_view(agent.workflow),
            input_schema=input_model(agent).model_json_schema(),
            sections=list(sections.get(agent.id, ())),
        )
        for agent in ctx.agents
    ]


@router.post(
    "/agents/{agent_id}/runs",
    status_code=202,
    responses={
        200: {"model": RunAccepted, "description": "Pedido repetido: a mesma execução"},
        409: {
            "model": ErrorBody,
            "description": "idempotency_conflict, ou Jira sem conexão utilizável: "
            "jira_not_connected ou jira_reconnect_required",
        },
        422: {"model": ErrorBody, "description": "validation_error: opção que o agente não aceita"},
        **BUDGET_EXCEEDED,
    },
)
def create_run(
    agent_id: str, body: CreateRun, user: CurrentUser, ctx: Context, response: Response
) -> RunAccepted:
    """Avaliação (agent_run) ou geração (generation), pelo `flow` que sai do workflow do agente.
    A geração para em `waiting` com a proposta de publicação em `proposal_id`."""
    agent = ctx.agents.get(agent_id)
    given = input_model(agent).model_validate(body.input.model_dump(exclude_unset=True))
    job = JOBS[agent.flow].model_validate({"agent_id": agent.id, **given.model_dump(mode="json")})
    needs_jira = ctx.settings.jira_access == "oauth"
    run, created = ctx.runs.request(
        user,
        job,
        body.idempotency_key,
        (lambda: ctx.jira.require_usable(user.id)) if needs_jira else lambda: None,
    )
    response.status_code = 202 if created else 200
    return RunAccepted(run_id=run.id, status=run.status)


@router.get("/runs")
def list_runs(
    user: CurrentUser,
    ctx: Context,
    status: RunStatus | None = None,
    cursor: str | None = None,
    limit: Limit = 50,
) -> Page[RunSummary]:
    """As suas avaliações e propostas de correção, mais recentes primeiro."""
    after = decode_cursor(cursor, tuple[datetime, UUID])
    runs, last = ctx.runs.list_runs(user, status, after, limit)
    return Page(
        items=[RunSummary(**_summary(run)) for run in runs],
        next_cursor=encode_cursor(last) if last else None,
    )


def _steps(run: Run, ctx: AppContext) -> list[StepProgress] | None:
    """Os passos do workflow que o run roda: o gravado na primeira execução e, antes dela, o
    do registry. Run que nunca rodou de um workflow que saiu do registry não tem passos."""
    if not isinstance(run.job, WorkflowRunInput):
        return None
    try:
        workflow = pinned_workflow(run) or ctx.workflows.get(run.job.workflow_id)
    except WorkflowNotFoundError:
        return []
    records, children = ctx.runs.steps_of(run)
    return progress(
        workflow,
        run.status in FINAL,
        {step_id: StepRecord.model_validate(record) for step_id, record in records.items()},
        children,
    )


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, user: CurrentUser, ctx: Context) -> RunDetail:
    """Run de workflow: `steps` mostra cada passo; o run de cada passo é visível pelo próprio
    id, como qualquer avaliação ou geração."""
    run = ctx.runs.visible(user, run_id)
    return RunDetail(
        **_summary(run),
        attempts=run.attempts,
        evaluation=run.evaluation,
        snapshot=run.snapshot,
        model_alias=run.model_alias,
        prompt_version=run.prompt_version,
        usage=run.usage,
        started_at=run.started_at,
        feedback=ctx.runs.feedback_of(user, run.id),
        proposal_id=run.proposal_id,
        proposals=ctx.proposals.of_source(run),
        steps=_steps(run, ctx),
    )


@router.get("/runs/{run_id}/events")
def run_events(run_id: UUID, user: CurrentUser, ctx: Context) -> list[RunEvent]:
    return ctx.runs.events(user, run_id)


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: UUID, user: CurrentUser, ctx: Context) -> RunAccepted:
    run = ctx.runs.cancel(user, run_id)
    return RunAccepted(run_id=run.id, status=run.status)


@router.post(
    "/runs/{run_id}/findings/{mandate_id}/feedback",
    status_code=201,
    responses={
        409: {
            "model": ErrorBody,
            "description": "domain_rule (execução não concluída), feedback_exists ou "
            "payload_expired (a retenção apagou a avaliação da execução)",
        },
    },
)
def give_feedback(
    run_id: UUID, mandate_id: str, body: FeedbackRequest, user: CurrentUser, ctx: Context
) -> FindingFeedback:
    return ctx.runs.give_feedback(
        user,
        run_id,
        mandate_id,
        agree=body.agree,
        verdict=body.verdict,
        comment=body.comment,
        suite_id=body.suite_id,
    )
