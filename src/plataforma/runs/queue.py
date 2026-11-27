from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from plataforma.domain import DomainError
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
    JobInput,
    Outcome,
    ProposalInput,
    Run,
    RunEvent,
    RunStatus,
    request_hash,
)

JOB_COLUMNS = (
    "kind",
    "agent_id",
    "issue_key",
    "suite_id",
    "source_run_id",
    "mandate_id",
    "options",
)
RUN_COLUMNS = tuple(field for field in Run.model_fields if field != "job")
FINISH_OF: dict[str, RunTransition] = {
    "succeeded": "succeed",
    "failed": "fail",
    "waiting": "wait",
}
ERROR_OF: dict[RunTransition, ErrorCode] = {"give_up": "worker_lost"}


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
        now = self._clock()
        row.status = transition_run(row.status, event)
        row.lease_until = now + self._lease if row.status == "running" else None
        if event == "resume":
            row.resumed_at_attempt = row.attempts
        if row.status in FINAL:
            row.finished_at = now
        if error_code := ERROR_OF.get(event):
            row.error_code = error_code
            detail["error_code"] = error_code
        self._event(session, row.id, EVENT_OF[event], now, attempt=row.attempts, **detail)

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
        with Session(self._engine) as session, session.begin():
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
        False, sem mudar nada, se o run ainda não chegou a waiting."""
        row = self._locked(session, run_id)
        if row.status != "waiting":
            return False
        self._apply(session, row, event)
        return True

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

    def record_node(self, claim: Claim, node: str, duration_ms: int, **detail: Any) -> bool:
        with Session(self._engine) as session, session.begin():
            if not self._holds(self._locked(session, claim.run.id), claim):
                return False
            self._event(
                session,
                claim.run.id,
                "node_finished",
                self._clock(),
                node,
                attempt=claim.attempt,
                duration_ms=duration_ms,
                **detail,
            )
            return True

    def finish(self, claim: Claim, outcome: Outcome) -> bool:
        """Grava o resultado se o worker ainda detém o run; senão, descarta (cercado)."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, claim.run.id)
            if not self._holds(row, claim):
                return False
            for column, value in outcome.model_dump(mode="json", exclude={"kind"}).items():
                setattr(row, column, value)
            detail = {"error_code": row.error_code} if row.error_code else {}
            self._apply(session, row, FINISH_OF[outcome.kind], **detail)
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
