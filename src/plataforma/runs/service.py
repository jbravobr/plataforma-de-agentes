from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Engine, select, tuple_
from sqlalchemy.orm import Session

from plataforma.budget import Budget
from plataforma.domain import DomainError
from plataforma.evaluation.types import FindingStatus
from plataforma.gabarito.service import GabaritoService, NotFoundError
from plataforma.gabarito.types import EvalRun
from plataforma.identity import User
from plataforma.runs.queue import RunQueue, run_from_row
from plataforma.runs.store import FindingFeedbackRow, RunRow
from plataforma.runs.types import (
    FindingFeedback,
    JobInput,
    Run,
    RunEvent,
    RunStatus,
    SuiteEvalInput,
    evaluation_of,
)

Position = tuple[datetime, UUID]
PRIVATE_KINDS = ("agent_run", "proposal", "generation", "workflow")
"""Jobs que só quem pediu vê: leram o Jira com o acesso dessa pessoa."""


class FeedbackExistsError(DomainError):
    pass


class RunService:
    """Operações das execuções em nome de uma pessoa.

    Execução de agente e de proposta: só quem pediu vê (os dados vieram do Jira dela).
    Eval de gabarito: todo arquiteto autenticado vê, como os casos do gabarito.
    """

    def __init__(
        self,
        engine: Engine,
        queue: RunQueue,
        gabarito: GabaritoService,
        clock: Callable[[], datetime],
        budget: Budget,
        new_id: Callable[[], UUID] = uuid4,
    ):
        self._engine = engine
        self._queue = queue
        self._gabarito = gabarito
        self._clock = clock
        self._budget = budget
        self._new_id = new_id

    # -- execuções de agente ----------------------------------------------

    def request(
        self,
        user: User,
        job: JobInput,
        idempotency_key: str,
        before_create: Callable[[], None] = lambda: None,
    ) -> tuple[Run, bool]:
        """Pedido repetido devolve o run existente. `before_create` e o orçamento só valem para
        run novo: um pedido repetido depois que a condição mudou (Jira desconectado, gasto do
        dia no teto) ainda acha o run."""
        existing = self._queue.find(user.id, job, idempotency_key)
        if existing is not None:
            return existing, False
        before_create()
        return self._enqueue(user, job, idempotency_key)

    def _enqueue(self, user: User, job: JobInput, idempotency_key: str | None) -> tuple[Run, bool]:
        """O run novo entra na fila e o orçamento o admite na mesma transação: recusado, o
        insert é desfeito."""
        with Session(self._engine) as session, session.begin():
            run, created = self._queue.enqueue_in(session, user.id, job, idempotency_key)
            if created:
                self._budget.admit(session, job)
            return run, created

    def visible(self, user: User, run_id: UUID, kinds=PRIVATE_KINDS) -> Run:
        run = self._queue.get(run_id)
        if run is None or run.requested_by != user.id or run.job.kind not in kinds:
            raise NotFoundError(f"execução {run_id} não encontrada")
        return run

    def list_runs(
        self, user: User, status: RunStatus | None, after: Position | None, limit: int
    ) -> tuple[list[Run], Position | None]:
        """Avaliações e propostas, mais recentes primeiro; `after` é a posição do último item
        da página anterior."""
        query = (
            select(RunRow)
            .where(RunRow.requested_by == user.id, RunRow.kind.in_(PRIVATE_KINDS))
            .order_by(RunRow.created_at.desc(), RunRow.id.desc())
            .limit(limit + 1)
        )
        if status:
            query = query.where(RunRow.status == status)
        if after:
            query = query.where(tuple_(RunRow.created_at, RunRow.id) < tuple_(*after))
        with Session(self._engine) as session:
            runs = [run_from_row(row) for row in session.scalars(query)]
        page = runs[:limit]
        more = len(runs) > limit
        return page, (page[-1].created_at, page[-1].id) if more else None

    def events(self, user: User, run_id: UUID) -> list[RunEvent]:
        self.visible(user, run_id)
        return self._queue.events(run_id)

    def cancel(self, user: User, run_id: UUID) -> Run:
        """Só run na fila. Depois que a proposta existe (em waiting ou aprovada e de volta à fila),
        o run termina pela decisão da proposta, nunca por cancelamento. Workflow que já começou
        termina pelos passos."""
        run = self.visible(user, run_id)
        if run.proposal_id is not None:
            raise DomainError(
                "a execução pertence a uma proposta aberta; rejeite a proposta enquanto ela "
                "aguarda decisão, e depois da aprovação a escrita não pode ser cancelada"
            )
        if run.job.kind == "workflow" and run.attempts > 0:
            raise DomainError("o workflow já começou e termina pelos passos")
        return self._queue.cancel(run_id)

    def steps_of(self, run: Run) -> tuple[dict, dict[str, Run]]:
        """Como cada passo do workflow `run`, que a pessoa já vê, terminou, e o run filho de
        cada passo que começou."""
        return self._queue.steps_of(run.id)

    # -- feedback ----------------------------------------------------------

    def feedback_of(self, user: User, run_id: UUID) -> list[FindingFeedback]:
        query = (
            select(FindingFeedbackRow)
            .where(FindingFeedbackRow.run_id == run_id, FindingFeedbackRow.user_id == user.id)
            .order_by(FindingFeedbackRow.created_at)
        )
        with Session(self._engine) as session:
            return [
                FindingFeedback.model_validate(row, from_attributes=True)
                for row in session.scalars(query)
            ]

    def give_feedback(
        self,
        user: User,
        run_id: UUID,
        mandate_id: str,
        *,
        agree: bool,
        verdict: FindingStatus | None,
        comment: str,
        suite_id: str | None,
    ) -> FindingFeedback:
        """Concordo grava o feedback. Discordo com suite_id também propõe um caso no gabarito,
        com o snapshot da execução e o rótulo de quem discordou."""
        run = self.visible(user, run_id, kinds=("agent_run",))
        if run.status != "succeeded":
            raise DomainError(f"execução {run_id} está {run.status}; feedback só após sucesso")
        if mandate_id not in {finding.mandate_id for finding in evaluation_of(run).findings}:
            raise NotFoundError(f"a execução {run_id} não tem achado para {mandate_id}")
        if any(item.mandate_id == mandate_id for item in self.feedback_of(user, run_id)):
            raise FeedbackExistsError(f"você já deu feedback sobre {mandate_id} nesta execução")
        case_id = None
        if suite_id is not None:
            case, _ = self._gabarito.propose_case_from_run(
                user.subject, suite_id, str(run.id), run.snapshot, mandate_id, verdict, comment
            )
            case_id = case.id
        feedback = FindingFeedback(
            id=self._new_id(),
            run_id=run.id,
            mandate_id=mandate_id,
            user_id=user.id,
            agree=agree,
            verdict=verdict,
            comment=comment,
            suite_id=suite_id,
            case_id=case_id,
            created_at=self._clock(),
        )
        with Session(self._engine) as session, session.begin():
            session.add(FindingFeedbackRow(**feedback.model_dump()))
        return feedback

    # -- eval de gabarito --------------------------------------------------

    def request_eval(
        self, user: User, suite_id: str, idempotency_key: str | None
    ) -> tuple[Run, bool]:
        suite, _ = self._gabarito.get_suite(suite_id)
        if suite.status != "active":
            raise DomainError(f"suite {suite_id} está {suite.status}; só active roda")
        job = SuiteEvalInput(agent_id=suite.agent_id, suite_id=suite_id)
        return self._enqueue(user, job, idempotency_key)

    def _report(self, run: Run) -> EvalRun | None:
        if run.status != "succeeded":
            return None
        return self._gabarito.get_run(str(run.id))

    def eval_runs(self, suite_id: str) -> list[tuple[Run, EvalRun | None]]:
        self._gabarito.get_suite(suite_id)
        query = (
            select(RunRow)
            .where(RunRow.kind == "suite_eval", RunRow.suite_id == suite_id)
            .order_by(RunRow.created_at.desc(), RunRow.id.desc())
        )
        with Session(self._engine) as session:
            runs = [run_from_row(row) for row in session.scalars(query)]
        return [(run, self._report(run)) for run in runs]

    def eval_run(self, run_id: UUID) -> tuple[Run, EvalRun | None]:
        run = self._queue.get(run_id)
        if run is None or run.job.kind != "suite_eval":
            raise NotFoundError(f"execução de gabarito {run_id} não encontrada")
        return run, self._report(run)
