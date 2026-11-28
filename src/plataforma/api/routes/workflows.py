from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, JsonValue

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import BUDGET_EXCEEDED, ErrorBody
from plataforma.api.routes.runs import RunAccepted
from plataforma.domain import Frozen
from plataforma.runs.types import IssueKey
from plataforma.workflows.definition import WorkflowDefinition, workflow_job

router = APIRouter(tags=["workflows"])


class WorkflowStepView(BaseModel):
    id: str
    agent_id: str
    options: dict[str, JsonValue] = Field(description="As do TOML; o pedido pode trocá-las.")
    when: str = Field(description="`always` ou `step.<id>.<campo> in [valor, ...]`.")
    on_fail: Literal["stop", "continue"] = Field(
        description="O que fazer quando o passo não roda pela condição, falha, ou a proposta "
        "dele não é aplicada."
    )
    inputs: list[str] = Field(
        description="Passos geradores anteriores cujo artefato entra no contexto do agente."
    )


class WorkflowView(BaseModel):
    id: str
    version: str
    name: str
    description: str
    input: Literal["issue"] = Field(
        description="O input inicial: nesta fase, a issue_key e opções por passo."
    )
    steps: list[WorkflowStepView]


def workflow_view(workflow: WorkflowDefinition) -> WorkflowView:
    return WorkflowView(
        id=workflow.id,
        version=workflow.version,
        name=workflow.workflow.name,
        description=workflow.workflow.description,
        input=workflow.input.kind,
        steps=[
            WorkflowStepView(
                id=step.id,
                agent_id=step.agent,
                options=step.options,
                when="always" if step.when is None else str(step.when),
                on_fail=step.on_fail,
                inputs=step.inputs,
            )
            for step in workflow.steps
        ],
    )


class WorkflowRunRequest(Frozen):
    issue_key: IssueKey
    options_by_step: dict[str, dict[str, JsonValue]] = Field(
        default_factory=dict,
        description="Por id do passo, opções que trocam as do TOML; o agente do passo tem de "
        "aceitá-las.",
    )


class CreateWorkflowRun(Frozen):
    input: WorkflowRunRequest
    idempotency_key: str = Field(min_length=1, max_length=200)


@router.get("/workflows")
def list_workflows(_user: CurrentUser, ctx: Context) -> list[WorkflowView]:
    return [workflow_view(workflow) for workflow in ctx.workflows]


@router.post(
    "/workflows/{workflow_id}/runs",
    status_code=202,
    responses={
        200: {"model": RunAccepted, "description": "Pedido repetido: a mesma execução"},
        404: {"model": ErrorBody, "description": "not_found: workflow inexistente"},
        409: {
            "model": ErrorBody,
            "description": "idempotency_conflict, ou Jira sem conexão utilizável: "
            "jira_not_connected ou jira_reconnect_required",
        },
        422: {
            "model": ErrorBody,
            "description": "validation_error: passo que o workflow não tem, ou opção que o "
            "agente do passo não aceita",
        },
        **BUDGET_EXCEEDED,
    },
)
def create_workflow_run(
    workflow_id: str, body: CreateWorkflowRun, user: CurrentUser, ctx: Context, response: Response
) -> RunAccepted:
    """Enfileira o workflow para a issue. O run para em `waiting` a cada proposta de
    publicação de um passo; `GET /runs/{id}` mostra os passos."""
    workflow = ctx.workflows.get(workflow_id)
    job = workflow_job(workflow, ctx.agents, body.input.issue_key, body.input.options_by_step)
    needs_jira = ctx.settings.jira_access == "oauth"
    run, created = ctx.runs.request(
        user,
        job,
        body.idempotency_key,
        (lambda: ctx.jira.require_usable(user.id)) if needs_jira else lambda: None,
    )
    response.status_code = 202 if created else 200
    return RunAccepted(run_id=run.id, status=run.status)
