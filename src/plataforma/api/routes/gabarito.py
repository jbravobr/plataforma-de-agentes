from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from plataforma.api.deps import Context, CurrentUser
from plataforma.api.errors import BUDGET_EXCEEDED
from plataforma.api.pagination import Page, decode_cursor, encode_cursor
from plataforma.api.routes.runs import RunAccepted, RunError, run_error
from plataforma.domain import Frozen
from plataforma.evaluation.types import FindingStatus, IssueSnapshot
from plataforma.gabarito.report import misses, pending
from plataforma.gabarito.types import (
    AgreementReport,
    Case,
    CaseEvent,
    CaseResult,
    CaseSource,
    CaseStatus,
    Consensus,
    CritiqueKind,
    CritiqueStatus,
    CritiqueTarget,
    EvalRun,
    Label,
    Rate,
    Slug,
    Suite,
    SuiteStatus,
    Thresholds,
)
from plataforma.gabarito.types import Critique as StoredCritique
from plataforma.runs.types import Run, RunStatus

router = APIRouter(tags=["gabaritos"])
Limit = Annotated[int, Query(ge=1, le=100)]


class SuiteCreate(Frozen):
    """Cria em draft. Quem cria precisa estar em `owners`."""

    id: Slug
    name: str
    agent_id: str
    description: str = ""
    owners: list[str] = Field(min_length=1)
    mandate_ids: list[str] = Field(min_length=1)
    thresholds: Thresholds


class ThresholdsPatch(Frozen):
    max_false_fail_rate: Rate | None = None
    max_false_pass_rate: Rate | None = None
    max_inconclusive_rate: Rate | None = None
    max_invalid_evidence_rate: Rate | None = None
    min_cases: int | None = Field(default=None, ge=0)


class SuitePatch(Frozen):
    """Só owners. Campos ausentes não mudam; status segue draft -> active -> archived."""

    name: str | None = None
    description: str | None = None
    owners: list[str] | None = Field(default=None, min_length=1)
    mandate_ids: list[str] | None = Field(default=None, min_length=1)
    status: SuiteStatus | None = None
    thresholds: ThresholdsPatch | None = None


class SuiteDetail(BaseModel):
    suite: Suite
    case_counts: dict[CaseStatus, int]


class CaseCreate(Frozen):
    snapshot: IssueSnapshot
    tags: list[str] = Field(default_factory=list)


class CaseSummary(BaseModel):
    id: str
    suite_id: str
    issue_key: str
    status: CaseStatus
    tags: list[str]
    source: CaseSource
    created_by: str
    created_at: datetime


class CaseDetail(BaseModel):
    case: Case
    labels: list[Label] = Field(description="Todos os rótulos, inclusive os substituídos.")


class LabelCreate(Frozen):
    mandate_id: str
    verdict: FindingStatus
    rationale: str


class CaseConsensus(BaseModel):
    case_id: str
    mandates: dict[str, Consensus]


class CritiqueCreate(Frozen):
    target: CritiqueTarget
    target_id: str
    kind: CritiqueKind
    body: str
    proposed_verdict: FindingStatus | None = None
    suite_id: str | None = Field(default=None, description="Obrigatório quando o alvo é mandate.")


class CritiqueResolve(Frozen):
    accept: bool
    note: str


class Critique(StoredCritique):
    """A crítica gravada mais o caso do alvo, que o servidor deriva a cada leitura."""

    case_id: str | None = Field(
        description="Caso alvo, ou o caso do rótulo alvo. Nulo para gabarito e regra."
    )


def _shown(ctx: Context, critiques: list[StoredCritique]) -> list[Critique]:
    cases = ctx.gabarito.cases_of(critiques)
    return [
        Critique(**critique.model_dump(), case_id=case_id)
        for critique, case_id in zip(critiques, cases, strict=True)
    ]


class EvalRunRequest(Frozen):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class EvalRunSummary(BaseModel):
    id: UUID
    suite_id: str
    status: RunStatus
    error: RunError | None
    created_at: datetime
    finished_at: datetime | None
    gate_passed: bool | None
    cases_scored: int | None


class EvalRunDetail(EvalRunSummary):
    started_at: datetime | None
    report: EvalRun | None
    pending: list[CaseResult] = Field(
        description="Disputados, sem rótulo ou com rótulo de versão antiga, fora da métrica."
    )
    errors: list[CaseResult] = Field(description="Onde o avaliador errou contra o consenso.")


def _eval_summary(run: Run, report: EvalRun | None) -> dict:
    return {
        "id": run.id,
        "suite_id": run.job.suite_id,
        "status": run.status,
        "error": run_error(run),
        "created_at": run.created_at,
        "finished_at": run.finished_at,
        "gate_passed": report.metrics.gate.passed if report else None,
        "cases_scored": report.metrics.cases_scored if report else None,
    }


# -- configurar ---------------------------------------------------------------


@router.get("/suites")
def list_suites(_user: CurrentUser, ctx: Context) -> list[Suite]:
    return ctx.gabarito.list_suites()


@router.post("/suites", status_code=201)
def create_suite(body: SuiteCreate, user: CurrentUser, ctx: Context) -> Suite:
    return ctx.gabarito.create_suite(user.subject, Suite(**body.model_dump()))


@router.get("/suites/{suite_id}")
def get_suite(suite_id: str, _user: CurrentUser, ctx: Context) -> SuiteDetail:
    suite, counts = ctx.gabarito.get_suite(suite_id)
    return SuiteDetail(suite=suite, case_counts=counts)


@router.patch("/suites/{suite_id}")
def update_suite(suite_id: str, body: SuitePatch, user: CurrentUser, ctx: Context) -> Suite:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    return ctx.gabarito.update_suite(user.subject, suite_id, changes)


@router.post("/suites/{suite_id}/archive")
def archive_suite(suite_id: str, user: CurrentUser, ctx: Context) -> Suite:
    return ctx.gabarito.archive_suite(user.subject, suite_id)


# -- incrementar --------------------------------------------------------------


@router.get("/suites/{suite_id}/cases")
def list_cases(
    suite_id: str,
    _user: CurrentUser,
    ctx: Context,
    status: CaseStatus | None = None,
    tag: str | None = None,
    cursor: str | None = None,
    limit: Limit = 50,
) -> Page[CaseSummary]:
    after = decode_cursor(cursor, str)
    cases = [
        case
        for case in ctx.gabarito.list_cases(suite_id, status)
        if (tag is None or tag in case.tags) and (after is None or case.id > after)
    ]
    page = cases[:limit]
    return Page(
        items=[
            CaseSummary(**case.model_dump(exclude={"snapshot"}), issue_key=case.snapshot.issue_key)
            for case in page
        ],
        next_cursor=encode_cursor(page[-1].id) if len(cases) > limit else None,
    )


@router.post("/suites/{suite_id}/cases", status_code=201)
def add_case(suite_id: str, body: CaseCreate, user: CurrentUser, ctx: Context) -> Case:
    return ctx.gabarito.add_case(user.subject, suite_id, body.snapshot, body.tags)


@router.get("/cases/{case_id}")
def get_case(case_id: str, _user: CurrentUser, ctx: Context) -> CaseDetail:
    case, labels = ctx.gabarito.get_case(case_id)
    return CaseDetail(case=case, labels=labels)


def _case_event(event: CaseEvent):
    def transition(case_id: str, user: CurrentUser, ctx: Context) -> Case:
        return ctx.gabarito.transition_case(user.subject, case_id, event)

    transition.__name__ = f"{event}_case"
    transition.__doc__ = f"Aplica '{event}' ao caso (só owners da suite)."
    return transition


for _event in ("accept", "reject", "retire"):
    router.post(f"/cases/{{case_id}}/{_event}")(_case_event(_event))


@router.post("/cases/{case_id}/labels", status_code=201)
def label_case(case_id: str, body: LabelCreate, user: CurrentUser, ctx: Context) -> Label:
    """Rotular de novo substitui o seu rótulo anterior; os dos outros ficam."""
    return ctx.gabarito.label(user.subject, case_id, body.mandate_id, body.verdict, body.rationale)


@router.get("/cases/{case_id}/consensus")
def case_consensus(case_id: str, _user: CurrentUser, ctx: Context) -> CaseConsensus:
    return CaseConsensus(case_id=case_id, mandates=ctx.gabarito.case_consensus(case_id))


# -- criticar -----------------------------------------------------------------


@router.get("/suites/{suite_id}/critiques")
def list_critiques(
    suite_id: str, _user: CurrentUser, ctx: Context, status: CritiqueStatus | None = None
) -> list[Critique]:
    ctx.gabarito.get_suite(suite_id)
    return _shown(ctx, ctx.gabarito.list_critiques(suite_id, status))


@router.post("/critiques", status_code=201)
def open_critique(body: CritiqueCreate, user: CurrentUser, ctx: Context) -> Critique:
    critique = ctx.gabarito.open_critique(
        user.subject,
        body.target,
        body.target_id,
        body.kind,
        body.body,
        body.proposed_verdict,
        body.suite_id,
    )
    return _shown(ctx, [critique])[0]


@router.get("/critiques/{critique_id}")
def get_critique(critique_id: str, _user: CurrentUser, ctx: Context) -> Critique:
    return _shown(ctx, [ctx.gabarito.get_critique(critique_id)])[0]


@router.post("/critiques/{critique_id}/resolve")
def resolve_critique(
    critique_id: str, body: CritiqueResolve, user: CurrentUser, ctx: Context
) -> Critique:
    critique = ctx.gabarito.resolve_critique(user.subject, critique_id, body.accept, body.note)
    return _shown(ctx, [critique])[0]


# -- medir --------------------------------------------------------------------


@router.get("/suites/{suite_id}/agreement")
def suite_agreement(suite_id: str, _user: CurrentUser, ctx: Context) -> AgreementReport:
    return ctx.gabarito.agreement(suite_id)


@router.post(
    "/suites/{suite_id}/eval-runs",
    status_code=202,
    responses={
        200: {"model": RunAccepted, "description": "Pedido repetido: a mesma execução"},
        **BUDGET_EXCEEDED,
    },
)
def request_eval(
    suite_id: str, body: EvalRunRequest, user: CurrentUser, ctx: Context, response: Response
) -> RunAccepted:
    """Enfileira a avaliação dos casos aceitos; o worker roda e grava o relatório."""
    run, created = ctx.runs.request_eval(user, suite_id, body.idempotency_key)
    response.status_code = 202 if created else 200
    return RunAccepted(run_id=run.id, status=run.status)


@router.get("/suites/{suite_id}/eval-runs")
def list_eval_runs(suite_id: str, _user: CurrentUser, ctx: Context) -> list[EvalRunSummary]:
    return [
        EvalRunSummary(**_eval_summary(run, report)) for run, report in ctx.runs.eval_runs(suite_id)
    ]


@router.get("/eval-runs/{run_id}")
def get_eval_run(run_id: UUID, _user: CurrentUser, ctx: Context) -> EvalRunDetail:
    run, report = ctx.runs.eval_run(run_id)
    return EvalRunDetail(
        **_eval_summary(run, report),
        started_at=run.started_at,
        report=report,
        pending=pending(report) if report else [],
        errors=misses(report) if report else [],
    )
