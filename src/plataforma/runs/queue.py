from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from plataforma.audit import finding_audit
from plataforma.budget import spent_since, usage_row
from plataforma.domain import DomainError
from plataforma.evaluation.ports import Usage
from plataforma.runs.lifecycle import (
    EVENT_OF,
    FINAL,
    RunTransition,
    on_lease_expired,
    transition_run,
)
from plataforma.runs.store import RunEventRow, RunRow
from plataforma.runs.types import (
    Claim,
    ErrorCode,
    Failed,
    JobInput,
    Outcome,
    ProposalInput,
    Run,
    RunEvent,
    RunStatus,
    Succeeded,
    request_hash,
)

JOB_COLUMNS = (
    "kind",
    "agent_id",
    "workflow_id",
    "issue_key",
    "suite_id",
    "source_run_id",
    "mandate_id",
    "options",
    "builder_request_id",
)
RUN_COLUMNS = tuple(field for field in Run.model_fields if field != "job")
FINISH_OF: dict[str, RunTransition] = {
    "succeeded": "succeed",
    "failed": "fail",
    "waiting": "wait",
}
ERROR_OF: dict[RunTransition, ErrorCode] = {"give_up": "worker_lost"}
STEP_DECISION: dict[RunTransition, RunTransition] = {"resume": "proceed", "cancel": "cancel"}
"""Decisão sobre a proposta de um passo de workflow: aprovada, o passo segue dentro do run pai;
recusada ou vencida, o passo é cancelado. Nos dois casos quem volta à fila é o pai."""


class IdempotencyConflictError(DomainError):
    pass


def run_from_row(row: RunRow) -> Run:
    data: dict[str, Any] = {column: getattr(row, column) for column in RUN_COLUMNS}
    data["job"] = {
        column: value for column in JOB_COLUMNS if (value := getattr(row, column)) is not None
    }
    return Run.model_validate(data)


class RunQueue:
    """A tabela `runs` como fila: claim com SKIP LOCKED, lease, heartbeat e reaper.

    `attempts` é o token de cerca. Cada claim incrementa; heartbeat, eventos de nó e
    resultado só gravam se o worker ainda tem o número atual.
    """

    def __init__(
        self,
        engine: Engine,
        *,
        clock: Callable[[], datetime],
        lease: timedelta,
        max_attempts: int,
        new_id: Callable[[], UUID] = uuid4,
    ):
        self._engine = engine
        self._clock = clock
        self._lease = lease
        self._max_attempts = max_attempts
        self._new_id = new_id

    # -- apoio -------------------------------------------------------------

    @staticmethod
    def _event(
        session: Session,
        run_id: UUID,
        kind: str,
        at: datetime,
        node: str | None = None,
        **detail: Any,
    ) -> None:
        session.add(RunEventRow(run_id=run_id, at=at, kind=kind, node=node, detail=detail))

    def _apply(self, session: Session, row: RunRow, event: RunTransition, **detail: Any) -> None:
        """Passo de workflow nunca tem lease: ele roda dentro do lease do run pai."""
        now = self._clock()
        row.status = transition_run(row.status, event)
        leased = row.status == "running" and row.parent_run_id is None
        row.lease_until = now + self._lease if leased else None
        if event == "resume":
            row.resumed_at_attempt = row.attempts
        if row.status in FINAL:
            row.finished_at = now
        if error_code := ERROR_OF.get(event):
            row.error_code = error_code
            detail["error_code"] = error_code
        self._event(session, row.id, EVENT_OF[event], now, attempt=row.attempts, **detail)
        if row.status in FINAL and row.parent_run_id is None:
            self._end_steps(session, row)

    def _end_steps(self, session: Session, parent: RunRow) -> None:
        """Run de workflow que terminou não deixa passo vivo: o que esperava decisão é
        cancelado e o que rodava falha com o erro do pai (worker_lost, ou o da exceção)."""
        steps = session.scalars(
            select(RunRow)
            .where(RunRow.parent_run_id == parent.id, RunRow.status.not_in(FINAL))
            .with_for_update()
        ).all()
        for step in steps:
            if step.status == "waiting":
                self._apply(session, step, "cancel")
            else:
                step.error_code = parent.error_code or "internal_error"
                self._apply(session, step, "fail", error_code=step.error_code)

    @staticmethod
    def _locked(session: Session, run_id: UUID) -> RunRow | None:
        return session.scalar(select(RunRow).where(RunRow.id == run_id).with_for_update())

    @staticmethod
    def _holds(row: RunRow | None, claim: Claim) -> bool:
        return row is not None and row.status == "running" and row.attempts == claim.attempt

    # -- pedir -------------------------------------------------------------

    @staticmethod
    def _repeated(row: RunRow, digest: str) -> Run:
        if row.request_hash != digest:
            raise IdempotencyConflictError(
                f"idempotency_key {row.idempotency_key} já foi usada com outro pedido"
            )
        return run_from_row(row)

    def find(self, user_id: UUID, job: JobInput, idempotency_key: str) -> Run | None:
        """Run já pedido com esta chave e este pedido; pedido diferente, 409."""
        with Session(self._engine) as session:
            row = session.scalar(
                select(RunRow).where(
                    RunRow.requested_by == user_id, RunRow.idempotency_key == idempotency_key
                )
            )
            return None if row is None else self._repeated(row, request_hash(job))

    @staticmethod
    def _live_twin(session: Session, job: JobInput) -> RunRow | None:
        """O run que ainda prepara ou escreve uma proposta para o mesmo achado. Trava o run de
        origem, para que dois pedidos simultâneos para o achado entrem um de cada vez."""
        if not isinstance(job, ProposalInput):
            return None
        session.execute(
            select(RunRow.id).where(RunRow.id == job.source_run_id).with_for_update(key_share=True)
        )
        return session.scalar(
            select(RunRow).where(
                RunRow.source_run_id == job.source_run_id,
                RunRow.mandate_id == job.mandate_id,
                RunRow.status.not_in(FINAL),
            )
        )

    def enqueue(
        self,
        user_id: UUID,
        job: JobInput,
        idempotency_key: str | None,
    ) -> tuple[Run, bool]:
        """Mesmo (usuário, chave) e mesmo pedido devolve o run existente; pedido diferente, 409.
        Um achado tem uma proposta em andamento de cada vez: o pedido de outra devolve o run
        dela."""
        with Session(self._engine) as session, session.begin():
            return self.enqueue_in(session, user_id, job, idempotency_key)

    def enqueue_in(
        self, session: Session, user_id: UUID, job: JobInput, idempotency_key: str | None
    ) -> tuple[Run, bool]:
        """`enqueue` na transação de quem chama: o run só existe se ela confirmar."""
        digest = request_hash(job)
        now = self._clock()
        values = {
            "id": self._new_id(),
            "thread_id": self._new_id(),
            "requested_by": user_id,
            "idempotency_key": idempotency_key,
            "request_hash": digest,
            "status": "queued",
            "attempts": 0,
            "created_at": now,
            **job.model_dump(),
        }
        twin = self._live_twin(session, job)
        if twin is not None:
            return run_from_row(twin), False
        inserted = session.scalar(
            insert(RunRow)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["requested_by", "idempotency_key"])
            .returning(RunRow.id)
        )
        if inserted is None:
            row = session.scalar(
                select(RunRow).where(
                    RunRow.requested_by == user_id, RunRow.idempotency_key == idempotency_key
                )
            )
            return self._repeated(row, digest), False
        self._event(session, inserted, "queued", now, job=job.kind)
        return run_from_row(session.get(RunRow, inserted)), True

    def cancel(self, run_id: UUID) -> Run:
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, run_id)
            self._apply(session, row, "cancel")
            return run_from_row(row)

    def settle_waiting(self, session: Session, run_id: UUID, event: RunTransition) -> bool:
        """Retoma (resume) ou cancela um run em waiting na transação de quem decide a proposta.
        False, sem mudar nada, se o run ainda não chegou a waiting. Passo de workflow: a
        decisão retoma o run pai, que aplica `on_fail`, e o passo segue ou é cancelado
        (STEP_DECISION). Trava o pai antes do passo, como `_end_steps`."""
        parent_id = session.scalar(select(RunRow.parent_run_id).where(RunRow.id == run_id))
        parent = None if parent_id is None else self._locked(session, parent_id)
        row = self._locked(session, run_id)
        if row.status != "waiting" or (parent is not None and parent.status != "waiting"):
            return False
        if parent is not None:
            self._apply(session, parent, "resume")
            event = STEP_DECISION[event]
        self._apply(session, row, event)
        return True

    # -- passos de workflow ------------------------------------------------

    def start_step(self, parent: Run, step_id: str, job: JobInput) -> Run:
        """O run filho do passo, já `running`: nunca entra na fila, quem o roda é o run pai.
        Idempotente por (pai, passo): o passo que roda de novo depois de worker morto acha o
        mesmo filho, no estado em que ficou."""
        now = self._clock()
        values = {
            "id": self._new_id(),
            "thread_id": self._new_id(),
            "requested_by": parent.requested_by,
            "request_hash": request_hash(job),
            "status": "running",
            "attempts": 0,
            "created_at": now,
            "started_at": now,
            "parent_run_id": parent.id,
            "step_id": step_id,
            **job.model_dump(),
        }
        with Session(self._engine) as session, session.begin():
            inserted = session.scalar(
                insert(RunRow)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["parent_run_id", "step_id"])
                .returning(RunRow.id)
            )
            if inserted is not None:
                self._event(session, inserted, "started", now, parent_run_id=str(parent.id))
                return run_from_row(session.get(RunRow, inserted))
            row = session.scalar(
                select(RunRow).where(RunRow.parent_run_id == parent.id, RunRow.step_id == step_id)
            )
            return run_from_row(row)

    def finish_step(self, run_id: UUID, outcome: Outcome) -> None:
        """Grava o resultado do passo no run filho que roda; filho que já esperava ou já
        terminou (o passo rodou de novo depois de worker morto) fica como está."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, run_id)
            if row.status == "running":
                self._record(session, row, outcome)

    def record_step(self, run_id: UUID, step_id: str, record: dict[str, Any]) -> None:
        """Como o passo terminou, na coluna `steps` do run do workflow."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, run_id)
            row.steps = {**(row.steps or {}), step_id: record}

    def steps_of(self, run_id: UUID) -> tuple[dict[str, dict[str, Any]], dict[str, Run]]:
        """Como cada passo do workflow terminou e o run filho de cada passo que começou."""
        with Session(self._engine) as session:
            records = session.scalar(select(RunRow.steps).where(RunRow.id == run_id))
            children = session.scalars(select(RunRow).where(RunRow.parent_run_id == run_id))
            return records or {}, {row.step_id: run_from_row(row) for row in children}

    def pin(self, run_id: UUID, definition: dict[str, Any] | None) -> dict[str, Any] | None:
        """A definição que o run roda: a gravada nele, ou `definition` na primeira execução."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, run_id)
            if row.definition is None:
                row.definition = definition
            return row.definition

    # -- worker ------------------------------------------------------------

    def claim(self) -> Claim | None:
        with Session(self._engine) as session, session.begin():
            row = session.scalar(
                select(RunRow)
                .where(RunRow.status == "queued")
                .order_by(RunRow.created_at, RunRow.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return None
            row.attempts += 1
            row.started_at = row.started_at or self._clock()
            self._apply(session, row, "claim")
            session.flush()
            return Claim(run=run_from_row(row), attempt=row.attempts)

    def heartbeat(self, claim: Claim) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(RunRow)
                .where(
                    RunRow.id == claim.run.id,
                    RunRow.status == "running",
                    RunRow.attempts == claim.attempt,
                )
                .values(lease_until=self._clock() + self._lease)
            )
        return result.rowcount == 1

    def record_node(
        self,
        claim: Claim,
        node: str,
        duration_ms: int,
        *,
        target: UUID | None = None,
        **detail: Any,
    ) -> bool:
        """Evento de nó concluído no run do claim, ou em `target`, o passo do workflow cujo
        subgrafo rodou o nó; só grava quem ainda detém o claim."""
        with Session(self._engine) as session, session.begin():
            if not self._holds(self._locked(session, claim.run.id), claim):
                return False
            self._event(
                session,
                target or claim.run.id,
                "node_finished",
                self._clock(),
                node,
                attempt=claim.attempt,
                duration_ms=duration_ms,
                **detail,
            )
            return True

    def _record(self, session: Session, row: RunRow, outcome: Outcome) -> None:
        """Os achados de uma avaliação entram na auditoria na mesma transação do sucesso, no
        run da fila e no passo de workflow. O uso de tokens novo desde o último resultado entra
        no orçamento do agente do run; o run de workflow não gasta, os passos dele gastam. A
        falha não apaga o modelo e o uso que o run já tinha gravado."""
        before = None if row.usage is None else Usage.model_validate(row.usage)
        failed = isinstance(outcome, Failed)
        values = outcome.model_dump(mode="json", exclude={"kind", "reason"}, exclude_none=failed)
        for column, value in values.items():
            setattr(row, column, value)
        spent = spent_since(before, getattr(outcome, "usage", None))
        if spent is not None and row.agent_id is not None:
            at = self._clock()
            session.add(usage_row(row.agent_id, row.model_alias, spent, at, run_id=row.id))
        detail = {"error_code": row.error_code} if row.error_code else {}
        if failed and outcome.reason:
            detail["reason"] = outcome.reason
        self._apply(session, row, FINISH_OF[outcome.kind], **detail)
        if isinstance(outcome, Succeeded) and outcome.evaluation is not None:
            session.add_all(finding_audit(row, outcome.evaluation, row.finished_at))

    def finish(self, claim: Claim, outcome: Outcome) -> bool:
        """Grava o resultado se o worker ainda detém o run; senão, descarta (cercado)."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, claim.run.id)
            if not self._holds(row, claim):
                return False
            self._record(session, row, outcome)
            return True

    def reap_expired(self) -> list[tuple[UUID, RunStatus]]:
        """Runs `running` com lease vencido voltam para a fila ou falham com worker_lost. Run
        retomado depois da espera conta as tentativas desde a retomada."""
        with Session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(RunRow)
                .where(RunRow.status == "running", RunRow.lease_until < self._clock())
                .with_for_update(skip_locked=True)
            ).all()
            for row in rows:
                spent = row.attempts - row.resumed_at_attempt
                self._apply(session, row, on_lease_expired(spent, self._max_attempts))
            return [(row.id, row.status) for row in rows]

    # -- leitura -----------------------------------------------------------

    def get(self, run_id: UUID) -> Run | None:
        with Session(self._engine) as session:
            row = session.get(RunRow, run_id)
            return None if row is None else run_from_row(row)

    def events(self, run_id: UUID) -> list[RunEvent]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(RunEventRow).where(RunEventRow.run_id == run_id).order_by(RunEventRow.id)
            )
            return [RunEvent.model_validate(row, from_attributes=True) for row in rows]
