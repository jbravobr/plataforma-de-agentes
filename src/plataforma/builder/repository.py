"""Os pedidos ao Builder no banco: a conversa, o rascunho, a aprovação presa ao hash e o PR ou
a issue. A aprovação enfileira o run `builder` na mesma transação: aprovado sem run, ou run sem
aprovação, não existe."""

from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from plataforma.builder.store import BuilderRequestRow
from plataforma.builder.types import (
    BuilderErrorCode,
    BuilderRequest,
    BuilderTransition,
    ConversationChangedError,
    DiffMismatchError,
    Draft,
    GitHubLink,
    Message,
    NotApprovableError,
    payload_hash,
    transition,
)
from plataforma.runs.lifecycle import FINAL as RUN_FINAL
from plataforma.runs.queue import RunQueue
from plataforma.runs.store import RunRow
from plataforma.runs.types import BuilderInput

COLUMNS = tuple(field for field in BuilderRequest.model_fields)


def request_from_row(row: BuilderRequestRow) -> BuilderRequest:
    return BuilderRequest.model_validate({column: getattr(row, column) for column in COLUMNS})


def _json(messages: list[Message]) -> list[dict[str, Any]]:
    return [message.model_dump(mode="json") for message in messages]


def _hash(draft: Draft) -> str | None:
    return None if draft.payload is None else payload_hash(draft.payload)


class BuilderRequests:
    def __init__(self, engine: Engine, queue: RunQueue, *, clock: Callable[[], datetime]):
        self._engine = engine
        self._queue = queue
        self._clock = clock

    @staticmethod
    def _locked(session: Session, request_id: UUID) -> BuilderRequestRow | None:
        return session.scalar(
            select(BuilderRequestRow).where(BuilderRequestRow.id == request_id).with_for_update()
        )

    def _apply(self, row: BuilderRequestRow, event: BuilderTransition) -> None:
        row.status = transition(row.status, event)
        row.updated_at = self._clock()

    # -- conversa ------------------------------------------------------------

    def find(self, user_id: UUID, idempotency_key: str) -> BuilderRequest | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(BuilderRequestRow).where(
                    BuilderRequestRow.requested_by == user_id,
                    BuilderRequestRow.idempotency_key == idempotency_key,
                )
            )
            return None if row is None else request_from_row(row)

    def create(
        self,
        request_id: UUID,
        user_id: UUID,
        idempotency_key: str,
        messages: list[Message],
        draft: Draft,
    ) -> tuple[BuilderRequest, bool]:
        """Mesma (pessoa, chave) devolve o pedido que já existe."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            inserted = session.scalar(
                insert(BuilderRequestRow)
                .values(
                    id=request_id,
                    requested_by=user_id,
                    idempotency_key=idempotency_key,
                    status="draft",
                    messages=_json(messages),
                    draft=draft.model_dump(mode="json"),
                    payload_hash=_hash(draft),
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=["requested_by", "idempotency_key"])
                .returning(BuilderRequestRow.id)
            )
            row = session.scalar(
                select(BuilderRequestRow).where(
                    BuilderRequestRow.requested_by == user_id,
                    BuilderRequestRow.idempotency_key == idempotency_key,
                )
            )
            return request_from_row(row), inserted is not None

    def revise(
        self, request_id: UUID, turns: int, messages: list[Message], draft: Draft
    ) -> BuilderRequest:
        """Acrescenta as mensagens e troca o rascunho. `turns`: quantas mensagens a conversa
        tinha quando o rascunho começou; outra mensagem no meio é ConversationChangedError."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, request_id)
            self._apply(row, "revise")
            if len(row.messages) != turns:
                raise ConversationChangedError(
                    "outra mensagem entrou na conversa enquanto o Builder respondia; recarregue"
                )
            row.messages = [*row.messages, *_json(messages)]
            row.draft = draft.model_dump(mode="json")
            row.payload_hash = _hash(draft)
            return request_from_row(row)

    # -- decidir -------------------------------------------------------------

    def approve(self, request_id: UUID, user_id: UUID, shown_hash: str) -> BuilderRequest:
        """Presa ao hash: o que a tela mostrou tem de ser o recalculado do payload gravado. O
        run que abre o PR ou a issue entra na fila na mesma transação."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, request_id)
            self._apply(row, "approve")
            draft = Draft.model_validate(row.draft)
            if draft.payload is None:
                raise NotApprovableError(
                    "o rascunho não é aprovável: tem recusa ou problema de validação, ou só "
                    "pergunta"
                )
            if shown_hash != payload_hash(draft.payload) or shown_hash != row.payload_hash:
                raise DiffMismatchError("o rascunho mudou desde que foi exibido")
            row.approved_by, row.approved_at = user_id, self._clock()
            row.approved_hash = shown_hash
            key = f"builder:{row.id}:{shown_hash}"
            self._queue.enqueue_in(session, user_id, BuilderInput(builder_request_id=row.id), key)
            return request_from_row(row)

    # -- worker --------------------------------------------------------------

    def begin_open(self, request_id: UUID) -> BuilderRequest:
        """`approved` vira `opening`; `opening` (worker anterior morreu no meio) fica."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, request_id)
            if row.status == "approved":
                self._apply(row, "open")
            return request_from_row(row)

    def finish(
        self,
        request_id: UUID,
        event: BuilderTransition,
        *,
        link: GitHubLink | None = None,
        error_code: BuilderErrorCode | None = None,
    ) -> BuilderRequest:
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, request_id)
            self._apply(row, event)
            row.link = None if link is None else link.model_dump(mode="json")
            row.error_code = error_code
            return request_from_row(row)

    def fail_abandoned(self) -> list[UUID]:
        """Pedido aprovado sem nenhum run vivo (o da aprovação terminou sem abrir nada:
        worker_lost, erro): `failed` com run_ended. A aprovação cria o run na mesma transação,
        e run final não volta, então basta travar o pedido."""
        live = select(RunRow.id).where(
            RunRow.builder_request_id == BuilderRequestRow.id, RunRow.status.not_in(RUN_FINAL)
        )
        with Session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(BuilderRequestRow)
                .where(
                    BuilderRequestRow.status.in_(("approved", "opening")),
                    ~live.exists(),
                )
                .with_for_update(skip_locked=True)
            ).all()
            for row in rows:
                self._apply(row, "fail")
                row.error_code = "run_ended"
            return [row.id for row in rows]

    # -- leitura -------------------------------------------------------------

    def get(self, request_id: UUID) -> BuilderRequest | None:
        with Session(self._engine) as session:
            row = session.get(BuilderRequestRow, request_id)
            return None if row is None else request_from_row(row)

    def mine(self, user_id: UUID, limit: int) -> list[BuilderRequest]:
        query = (
            select(BuilderRequestRow)
            .where(BuilderRequestRow.requested_by == user_id)
            .order_by(BuilderRequestRow.created_at.desc(), BuilderRequestRow.id.desc())
            .limit(limit)
        )
        with Session(self._engine) as session:
            return [request_from_row(row) for row in session.scalars(query)]

    def update_link(self, request_id: UUID, link: GitHubLink) -> BuilderRequest:
        """O estado do PR ou da issue lido agora do GitHub."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, request_id)
            row.link = link.model_dump(mode="json")
            return request_from_row(row)
