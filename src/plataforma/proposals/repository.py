import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from plataforma.audit import proposal_audit
from plataforma.domain import DomainError, InvalidTransitionError
from plataforma.evaluation.types import Finding, Mandate
from plataforma.generation.types import Attachment
from plataforma.jira.adf import jira_value_to_text
from plataforma.proposals.lifecycle import FINAL as PROPOSAL_FINAL
from plataforma.proposals.lifecycle import transition_proposal
from plataforma.proposals.rules import raw_hash
from plataforma.proposals.store import ProposalEventRow, ProposalRow
from plataforma.proposals.types import (
    CommentSlot,
    FieldBase,
    FieldProposal,
    FindingProposal,
    PagePayload,
    PageProposal,
    Proposal,
    ProposalErrorCode,
    ProposalEvent,
    ProposalKind,
    ProposalPayload,
    ProposalStatus,
    ProposalTransition,
)
from plataforma.runs.lifecycle import FINAL, RunTransition
from plataforma.runs.queue import RunQueue
from plataforma.runs.store import RunRow
from plataforma.runs.types import Run

PAYLOAD_COLUMNS = tuple(ProposalPayload.model_fields)
ABANDONED: dict[ProposalStatus, ProposalErrorCode] = {
    "pending": "run_ended",
    "approved": "run_ended",
    "writing": "write_unconfirmed",
}
"""Proposta viva cujo run já terminou: ninguém mais a leva adiante. Antes de `writing` nada
chegou ao Jira; em `writing` um PUT pode ter chegado."""
Position = tuple[datetime, UUID]


class PayloadMismatchError(DomainError):
    """O hash que a pessoa viu não é o das colunas gravadas."""


class ProposalExpiredError(DomainError):
    pass


def _field_payload(row: ProposalRow) -> ProposalPayload:
    values = {column: getattr(row, column) for column in PAYLOAD_COLUMNS}
    return ProposalPayload.model_validate(values)


def _page_payload(row: ProposalRow) -> PagePayload:
    return PagePayload.model_validate(row.page)


KINDS: dict[ProposalKind, tuple[type[Proposal], Callable[[ProposalRow], Any]]] = {
    "field_update": (FieldProposal, _field_payload),
    "page_publish": (PageProposal, _page_payload),
}
"""Por tipo: o modelo da proposta e como o payload sai das colunas."""


def _payload(row: ProposalRow) -> ProposalPayload | PagePayload:
    return KINDS[row.kind][1](row)


def proposal_from_row(row: ProposalRow) -> Proposal:
    model, payload = KINDS[row.kind]
    data: dict[str, Any] = {
        column: getattr(row, column) for column in model.model_fields if column != "payload"
    }
    return model.model_validate({**data, "payload": payload(row)})


class Proposals:
    """As propostas no banco, fonte de verdade do payload e do status.

    Uma decisão sobre proposta `pending` muda, na mesma transação, a proposta e o run que
    espera por ela em `waiting`: aprovar retoma o run, rejeitar ou vencer o cancela. As
    transações travam a proposta antes do run, sempre nessa ordem.
    """

    def __init__(
        self,
        engine: Engine,
        queue: RunQueue,
        *,
        clock: Callable[[], datetime],
        ttl: timedelta,
        new_id: Callable[[], UUID] = uuid4,
    ):
        self._engine = engine
        self._queue = queue
        self._clock = clock
        self._ttl = ttl
        self._new_id = new_id

    # -- apoio -------------------------------------------------------------

    @staticmethod
    def _locked(session: Session, proposal_id: UUID) -> ProposalRow | None:
        return session.scalar(
            select(ProposalRow).where(ProposalRow.id == proposal_id).with_for_update()
        )

    @staticmethod
    def _event(
        session: Session, row: ProposalRow, at: datetime, actor: UUID | None, **detail: Any
    ) -> None:
        session.add(
            ProposalEventRow(proposal_id=row.id, at=at, kind=row.status, actor=actor, detail=detail)
        )

    def _apply(
        self,
        session: Session,
        row: ProposalRow,
        event: ProposalTransition,
        now: datetime,
        actor: UUID | None = None,
        error_code: ProposalErrorCode | None = None,
    ) -> None:
        row.status = transition_proposal(row.status, event)
        row.error_code = error_code
        if row.status == "applied":
            row.applied_at = now
        detail = {"error_code": error_code} if error_code else {}
        self._event(session, row, now, actor, **detail)
        if row.status in PROPOSAL_FINAL:
            session.add(proposal_audit(row, now))

    def _decide(
        self,
        session: Session,
        row: ProposalRow,
        event: ProposalTransition,
        run_event: RunTransition,
        now: datetime,
        actor: UUID | None = None,
    ) -> None:
        transition_proposal(row.status, event)
        if not self._queue.settle_waiting(session, row.run_id, run_event):
            raise InvalidTransitionError("a execução da proposta ainda não aguarda a decisão")
        self._apply(session, row, event, now, actor)

    @staticmethod
    def _overdue(row: ProposalRow, now: datetime) -> bool:
        return now >= row.expires_at

    # -- worker: abrir e escrever -------------------------------------------

    def open(
        self, run: Run, mandate: Mandate, payload: ProposalPayload, base: FieldBase, rationale: str
    ) -> UUID:
        """Idempotente por run: reexecutar o nó depois de worker morto devolve a mesma proposta."""
        return self._insert(
            run,
            {
                "source_run_id": run.job.source_run_id,
                "mandate_id": mandate.id,
                "mandate_version": mandate.version,
                **payload.model_dump(),
                "field_name": base.name,
                "payload_hash": payload.payload_hash(),
                "base_hash": raw_hash(base.raw),
                "base_text": jira_value_to_text(base.raw),
                "rationale": rationale,
            },
        )

    def open_page(
        self,
        run: Run,
        payload: PagePayload,
        attachments: list[Attachment],
        findings: list[Finding],
        base_text: str | None,
        rationale: str,
        page_url: str | None = None,
    ) -> UUID:
        """Proposta de publicação de página; idempotente por run como `open`. O conteúdo dos
        anexos tem de bater com os hashes do payload. `page_url`: a página que já existe."""
        if [attachment.digest() for attachment in attachments] != payload.attachments:
            raise DomainError("os anexos não batem com os hashes do payload")
        return self._insert(
            run,
            {
                "kind": "page_publish",
                "issue_key": payload.issue_key,
                "page": payload.model_dump(mode="json"),
                "attachments": [attachment.model_dump(mode="json") for attachment in attachments],
                "findings": [finding.model_dump(mode="json") for finding in findings],
                "payload_hash": payload.payload_hash(),
                "base_text": base_text,
                "rationale": rationale,
                "page_url": page_url,
            },
        )

    def published_page(self, artifact_id: str, payload_hash: str) -> PagePayload | None:
        """O payload que a plataforma publicou com este hash, o da propriedade
        `plataforma.payload_hash` da página: diz que anexos ela subiu ali."""
        with Session(self._engine) as session:
            page = session.scalar(
                select(ProposalRow.page)
                .where(
                    ProposalRow.kind == "page_publish",
                    ProposalRow.payload_hash == payload_hash,
                    ProposalRow.page["artifact_id"].as_string() == artifact_id,
                )
                .limit(1)
            )
            return None if page is None else PagePayload.model_validate(page)

    def _insert(self, run: Run, columns: dict[str, Any]) -> UUID:
        now = self._clock()
        values = {
            "id": self._new_id(),
            "run_id": run.id,
            **columns,
            "status": "pending",
            "requested_by": run.requested_by,
            "created_at": now,
            "expires_at": now + self._ttl,
        }
        with Session(self._engine) as session, session.begin():
            inserted = session.scalar(
                insert(ProposalRow)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["run_id"])
                .returning(ProposalRow.id)
            )
            if inserted is None:
                return session.scalar(select(ProposalRow.id).where(ProposalRow.run_id == run.id))
            self._event(session, session.get(ProposalRow, inserted), now, run.requested_by)
            return inserted

    def begin_write(self, proposal_id: UUID) -> tuple[Proposal, bool]:
        """`approved` vira `writing`, ou `expired` se venceu. Devolve a proposta e se ela já
        estava em `writing` (worker anterior morreu no meio da escrita)."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, proposal_id)
            resumed = row.status == "writing"
            if row.status == "approved":
                event = "expire" if self._overdue(row, now) else "start_write"
                self._apply(session, row, event, now)
            return proposal_from_row(row), resumed

    def comment_slot(self, proposal_id: UUID) -> CommentSlot:
        """O nonce da marca, gerado na primeira chamada e o mesmo na retomada, e o comentário
        que a última publicação aplicada do mesmo artefato, na mesma issue e site, gravou."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, proposal_id)
            row.comment_nonce = row.comment_nonce or secrets.token_hex(16)
            page = ProposalRow.page
            previous_id = session.scalar(
                select(ProposalRow.comment_id)
                .where(
                    ProposalRow.kind == "page_publish",
                    ProposalRow.issue_key == row.issue_key,
                    ProposalRow.comment_id.is_not(None),
                    page["artifact_id"].as_string() == row.page["artifact_id"],
                    page["cloud_id"].as_string().is_not_distinct_from(row.page.get("cloud_id")),
                )
                .order_by(ProposalRow.applied_at.desc())
                .limit(1)
            )
            return CommentSlot(nonce=row.comment_nonce, previous_id=previous_id)

    def finish(
        self,
        proposal_id: UUID,
        event: ProposalTransition,
        error_code: ProposalErrorCode | None = None,
        page_url: str | None = None,
        comment_id: str | None = None,
    ) -> Proposal:
        """`page_url`: a página que a publicação escreveu ou achou já escrita; `comment_id`, o
        comentário com o link dela na issue."""
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, proposal_id)
            row.page_url = page_url or row.page_url
            row.comment_id = comment_id or row.comment_id
            self._apply(session, row, event, self._clock(), error_code=error_code)
            return proposal_from_row(row)

    def expire_overdue(self) -> list[UUID]:
        """Varredura do worker: `pending` vencida cancela o run em waiting; `approved` vencida
        deixa o run na fila, e o nó de escrita termina sem escrever."""
        now = self._clock()
        expired: list[UUID] = []
        with Session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(ProposalRow)
                .where(
                    ProposalRow.status.in_(("pending", "approved")),
                    ProposalRow.expires_at <= now,
                )
                .with_for_update(skip_locked=True)
            ).all()
            for row in rows:
                pending = row.status == "pending"
                if pending and not self._queue.settle_waiting(session, row.run_id, "cancel"):
                    continue
                self._apply(session, row, "expire", now)
                expired.append(row.id)
        return expired

    def fail_abandoned(self) -> list[UUID]:
        """Proposta viva cujo run já terminou (worker_lost, falha ou cancelamento) não tem mais
        quem a decida, escreva ou reconcilie: `failed`, com o código de ABANDONED. Decidir e
        vencer uma `pending` exigem o run em waiting, então sem isto ela ficaria `pending` para
        sempre. Run final não volta, então basta travar a proposta."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(ProposalRow)
                .join(RunRow, RunRow.id == ProposalRow.run_id)
                .where(ProposalRow.status.in_(ABANDONED), RunRow.status.in_(FINAL))
                .with_for_update(of=ProposalRow, skip_locked=True)
            ).all()
            for row in rows:
                self._apply(session, row, "fail", now, error_code=ABANDONED[row.status])
            return [row.id for row in rows]

    def sweep(self) -> list[UUID]:
        """Varredura do worker, no ciclo do reaper: vence o que passou do prazo e encerra a
        proposta que perdeu o run."""
        return self.expire_overdue() + self.fail_abandoned()

    # -- pessoas: decidir --------------------------------------------------

    def approve(self, proposal_id: UUID, user_id: UUID, shown_hash: str) -> Proposal:
        """Presa ao hash: o `payload_hash` que a tela mostrou tem de ser o recalculado das
        colunas gravadas. Proposta vencida vira `expired` e a aprovação é recusada."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, proposal_id)
            overdue = row.status == "pending" and self._overdue(row, now)
            if overdue:
                self._decide(session, row, "expire", "cancel", now)
            else:
                self._approve(session, row, user_id, shown_hash, now)
            proposal = proposal_from_row(row)
        if overdue:
            raise ProposalExpiredError(f"a proposta venceu em {proposal.expires_at.isoformat()}")
        return proposal

    def _approve(
        self, session: Session, row: ProposalRow, user_id: UUID, shown_hash: str, now: datetime
    ) -> None:
        if row.status == "expired":
            raise ProposalExpiredError(f"a proposta venceu em {row.expires_at.isoformat()}")
        transition_proposal(row.status, "approve")
        if shown_hash != _payload(row).payload_hash():
            raise PayloadMismatchError("o payload mudou desde que a proposta foi exibida")
        self._decide(session, row, "approve", "resume", now, actor=user_id)
        row.decided_by, row.decided_at, row.approved_payload_hash = user_id, now, shown_hash

    def reject(self, proposal_id: UUID, user_id: UUID, note: str) -> Proposal:
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            row = self._locked(session, proposal_id)
            row.decided_by, row.decided_at, row.decision_note = user_id, now, note
            self._decide(session, row, "reject", "cancel", now, actor=user_id)
            return proposal_from_row(row)

    # -- leitura -----------------------------------------------------------

    def get(self, proposal_id: UUID) -> Proposal | None:
        with Session(self._engine) as session:
            row = session.get(ProposalRow, proposal_id)
            return None if row is None else proposal_from_row(row)

    def events(self, proposal_id: UUID) -> list[ProposalEvent]:
        query = (
            select(ProposalEventRow)
            .where(ProposalEventRow.proposal_id == proposal_id)
            .order_by(ProposalEventRow.id)
        )
        with Session(self._engine) as session:
            return [
                ProposalEvent.model_validate(row, from_attributes=True)
                for row in session.scalars(query)
            ]

    def of_source(self, source_run_id: UUID) -> list[FindingProposal]:
        """Os pedidos de proposta feitos a partir dos achados de uma avaliação, do mais antigo
        ao mais novo."""
        query = (
            select(
                RunRow.id.label("run_id"),
                RunRow.mandate_id,
                RunRow.status.label("run_status"),
                ProposalRow.id.label("proposal_id"),
                ProposalRow.status,
            )
            .outerjoin(ProposalRow, ProposalRow.run_id == RunRow.id)
            .where(RunRow.source_run_id == source_run_id)
            .order_by(RunRow.created_at, RunRow.id)
        )
        with Session(self._engine) as session:
            return [FindingProposal.model_validate(row._mapping) for row in session.execute(query)]

    def list_for(
        self, user_id: UUID, status: ProposalStatus | None, after: Position | None, limit: int
    ) -> tuple[list[Proposal], Position | None]:
        """As que a pessoa pediu ou decidiu, mais recentes primeiro."""
        query = (
            select(ProposalRow)
            .where(or_(ProposalRow.requested_by == user_id, ProposalRow.decided_by == user_id))
            .order_by(ProposalRow.created_at.desc(), ProposalRow.id.desc())
            .limit(limit + 1)
        )
        if status:
            query = query.where(ProposalRow.status == status)
        if after:
            query = query.where(tuple_(ProposalRow.created_at, ProposalRow.id) < tuple_(*after))
        with Session(self._engine) as session:
            found = [proposal_from_row(row) for row in session.scalars(query)]
        page = found[:limit]
        more = len(found) > limit
        return page, (page[-1].created_at, page[-1].id) if more else None
