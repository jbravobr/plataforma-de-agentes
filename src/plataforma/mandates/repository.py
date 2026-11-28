from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date, datetime
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from plataforma.domain import DomainError, InvalidTransitionError
from plataforma.evaluation.mandates import active_mandates, for_agent
from plataforma.evaluation.types import Mandate, MandateStatus
from plataforma.gabarito.service import NotFoundError
from plataforma.jira.fields import FieldLayer
from plataforma.mandates.lifecycle import (
    OPEN,
    MandateChangedError,
    NotOwnerError,
    decide,
    require_keeper,
    transition_mandate,
)
from plataforma.mandates.rules import (
    as_mandate,
    check_agents,
    complete,
    draft_of,
    known_fields,
    next_rovo_id,
    prompt_hash,
)
from plataforma.mandates.store import MandateEventRow, MandateRow
from plataforma.mandates.types import (
    KnownField,
    Loaded,
    MandateDraft,
    MandateEvent,
    MandateEventKind,
    MandateRecord,
    MandateTransition,
    Provenance,
    RovoPrompt,
)

EVALUATED: set[MandateStatus] = {"approved", "retired"}
"""Versões que já passaram por aprovação e podem ter avaliado alguma issue."""


class OpenDraftExistsError(DomainError):
    pass


def record_from_row(row: MandateRow) -> MandateRecord:
    return MandateRecord.model_validate(row, from_attributes=True)


def _row(record: MandateRecord) -> MandateRow:
    values = record.model_dump()
    values.update(record.model_dump(mode="json", include={"body", "provenance"}))
    return MandateRow(**values)


def _owners(first: str, others: Iterable[str]) -> list[str]:
    return list(dict.fromkeys([first, *others]))


def _check_no_open(versions: list[MandateRecord], mandate_id: str) -> None:
    for record in versions:
        if record.status in OPEN:
            raise OpenDraftExistsError(
                f"{mandate_id} já tem a v{record.version} em {record.status}"
            )


class DbCatalog:
    """O catálogo lido do banco a cada chamada: uma aprovação vale na próxima leitura."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def active(self, today: date, agent_id: str) -> list[Mandate]:
        query = select(MandateRow).where(MandateRow.status == "approved")
        with Session(self._engine) as session:
            approved = [as_mandate(record_from_row(row)) for row in session.scalars(query)]
        return for_agent(active_mandates(approved, today), agent_id)

    def get(self, mandate_id: str, version: int) -> Mandate | None:
        query = select(MandateRow).where(
            MandateRow.id == mandate_id,
            MandateRow.version == version,
            MandateRow.status.in_(EVALUATED),
        )
        with Session(self._engine) as session:
            row = session.scalar(query)
            return None if row is None else as_mandate(record_from_row(row))


class Mandates:
    """Os Mandates no banco, fonte de verdade do catálogo.

    Cada escrita trava as versões do id na transação. Toda mudança de status e toda edição de
    rascunho gravam um evento na mesma transação, e aprovar a versão N aposenta a aprovada
    anterior junto. `agents` são os ids do registry: o submit e a carga do YAML recusam regra
    de agente que não existe.
    """

    def __init__(
        self,
        engine: Engine,
        *,
        clock: Callable[[], datetime],
        fields: list[FieldLayer],
        agents: Collection[str],
        sections: Mapping[str, Collection[str]] | None = None,
    ):
        """`sections`: as seções do artefato de cada agente gerador, pelo id."""
        self._engine = engine
        self._clock = clock
        self._fields = fields
        self._agents = agents
        self._sections = sections or {}

    # -- apoio -------------------------------------------------------------

    @staticmethod
    def _locked(session: Session, mandate_id: str) -> list[MandateRow]:
        query = (
            select(MandateRow)
            .where(MandateRow.id == mandate_id)
            .order_by(MandateRow.version)
            .with_for_update()
        )
        return list(session.scalars(query))

    @staticmethod
    def _one(rows: list[MandateRow], mandate_id: str, version: int) -> MandateRow:
        row = next((row for row in rows if row.version == version), None)
        if row is None:
            raise NotFoundError(f"Mandate {mandate_id} v{version} não encontrado")
        return row

    @staticmethod
    def _event(
        session: Session,
        row: MandateRow,
        at: datetime,
        actor: str,
        note: str | None = None,
        kind: MandateEventKind | None = None,
    ) -> None:
        """`kind`: sem ele, o status atual da versão."""
        session.add(
            MandateEventRow(
                mandate_id=row.id,
                version=row.version,
                at=at,
                kind=kind or row.status,
                actor=actor,
                note=note,
            )
        )

    def _insert(self, session: Session, record: MandateRecord, note: str | None = None) -> None:
        row = _row(record)
        session.add(row)
        session.flush()
        self._event(session, row, record.created_at, record.created_by, note)

    def _supersede(
        self, session: Session, rows: list[MandateRow], version: int, actor: str, now: datetime
    ) -> None:
        """A aprovada atual vira retired, substituída pela `version`. Grava antes de a nova
        virar aprovada, por causa do índice de uma aprovada por id."""
        for row in rows:
            if row.status == "approved":
                row.status = transition_mandate(row.status, "retire")
                row.superseded_by = version
                row.updated_at = now
                self._event(session, row, now, actor, f"substituída pela v{version}")
        session.flush()

    # -- pessoas: criar, editar e decidir -----------------------------------

    def create(
        self, actor: str, mandate_id: str, body: MandateDraft, owners: Iterable[str] = ()
    ) -> MandateRecord:
        """Regra nova: rascunho v1, com quem criou como primeiro owner."""
        now = self._clock()
        record = MandateRecord(
            id=mandate_id,
            version=1,
            status="draft",
            body=body,
            owners=_owners(actor, owners),
            created_by=actor,
            edited_by=actor,
            provenance=Provenance(kind="manual", imported_by=actor, imported_at=now),
            created_at=now,
            updated_at=now,
        )
        with Session(self._engine) as session, session.begin():
            if self._locked(session, mandate_id):
                raise DomainError(f"Mandate {mandate_id} já existe; edite com um novo rascunho")
            self._insert(session, record)
        return record

    def new_draft(self, actor: str, mandate_id: str) -> MandateRecord:
        """Rascunho `última + 1` copiado da maior versão aprovada ou aposentada, com os mesmos
        owners e a mesma proveniência."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            versions = [record_from_row(row) for row in self._locked(session, mandate_id)]
            if not versions:
                raise NotFoundError(f"Mandate {mandate_id} não encontrado")
            _check_no_open(versions, mandate_id)
            bases = [record for record in versions if record.status in EVALUATED]
            if not bases:
                raise DomainError(f"{mandate_id} não tem versão aprovada ou aposentada")
            record = bases[-1].model_copy(
                update={
                    "version": versions[-1].version + 1,
                    "status": "draft",
                    "created_by": actor,
                    "edited_by": actor,
                    "approved_by": None,
                    "approved_at": None,
                    "superseded_by": None,
                    "review_note": None,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            self._insert(session, record)
        return record

    def edit(
        self,
        actor: str,
        mandate_id: str,
        version: int,
        changes: dict[str, Any],
        owners: list[str] | None = None,
    ) -> MandateRecord:
        """Só rascunho muda, só por owners e quem criou a versão, e cada edição grava o evento
        `edited`. `changes` vem em JSON e cobre só os campos enviados. Trocar os owners exige
        ser owner."""
        with Session(self._engine) as session, session.begin():
            row = self._one(self._locked(session, mandate_id), mandate_id, version)
            if row.status != "draft":
                raise InvalidTransitionError(
                    f"{mandate_id} v{version} está {row.status}; só rascunho aceita edição"
                )
            require_keeper(record_from_row(row), actor)
            if owners is not None:
                if actor not in row.owners:
                    raise NotOwnerError(f"{actor} não é owner de {mandate_id}")
                row.owners = owners
            row.body = MandateDraft.model_validate({**row.body, **changes}).model_dump(mode="json")
            row.edited_by = actor
            row.updated_at = self._clock()
            self._event(session, row, row.updated_at, actor, kind="edited")
            return record_from_row(row)

    @staticmethod
    def _editors(session: Session, mandate_id: str, version: int) -> set[str]:
        query = select(MandateEventRow.actor).where(
            MandateEventRow.mandate_id == mandate_id,
            MandateEventRow.version == version,
            MandateEventRow.kind == "edited",
        )
        return set(session.scalars(query))

    def transition(
        self,
        actor: str,
        mandate_id: str,
        version: int,
        event: MandateTransition,
        note: str | None = None,
        shown_updated_at: datetime | None = None,
    ) -> MandateRecord:
        """`shown_updated_at`: o `updated_at` da versão que a tela de quem aprova mostrou. A
        aprovação vale só para essa versão; sem ele, ou com outro, MandateChangedError."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            rows = self._locked(session, mandate_id)
            row = self._one(rows, mandate_id, version)
            record = record_from_row(row)
            status = decide(record, event, actor, self._editors(session, mandate_id, version))
            if event == "approve" and shown_updated_at != record.updated_at:
                raise MandateChangedError(
                    f"{mandate_id} v{version} mudou desde que foi exibida; veja a versão atual "
                    "antes de aprovar"
                )
            if event == "submit":
                complete(record, self._fields, self._agents, self._sections)
            if event == "approve":
                self._supersede(session, rows, version, actor, now)
                row.approved_by, row.approved_at = actor, now
            if event in ("approve", "request_changes"):
                row.review_note = note
            row.status = status
            row.updated_at = now
            self._event(session, row, now, actor, note)
            return record_from_row(row)

    # -- importação Rovo -------------------------------------------------

    def import_rovo(self, actor: str, prompts: list[RovoPrompt], agent_id: str) -> list[Loaded]:
        """Cada prompt vira rascunho, nunca aprovado. Idempotente pelo hash do prompt: a mesma
        URL com o mesmo prompt não cria nada; com prompt novo, cria a próxima versão do mesmo
        id. Regra nova vale para `agent_id`; versão nova de uma regra mantém os agentes dela.
        Tudo ou nada."""
        now = self._clock()
        with Session(self._engine) as session, session.begin():
            query = select(MandateRow).order_by(MandateRow.id, MandateRow.version).with_for_update()
            records = [record_from_row(row) for row in session.scalars(query)]
            return [
                self._import_prompt(session, records, actor, prompt, agent_id, now)
                for prompt in prompts
            ]

    def _import_prompt(
        self,
        session: Session,
        records: list[MandateRecord],
        actor: str,
        prompt: RovoPrompt,
        agent_id: str,
        now: datetime,
    ) -> Loaded:
        digest = prompt_hash(prompt.prompt)
        same_page = [
            record
            for record in records
            if record.provenance.kind == "rovo"
            and record.provenance.confluence_url == prompt.confluence_url
        ]
        seen = [record for record in same_page if record.provenance.prompt_hash == digest]
        if seen:
            return Loaded(mandate_id=seen[-1].id, version=seen[-1].version, result="unchanged")
        mandate_id = prompt.id or (
            same_page[-1].id if same_page else next_rovo_id(record.id for record in records)
        )
        versions = [record for record in records if record.id == mandate_id]
        _check_no_open(versions, mandate_id)
        latest = versions[-1] if versions else None
        text = {"title": prompt.page_title, "text": prompt.prompt, "source": prompt.confluence_url}
        record = MandateRecord(
            id=mandate_id,
            version=latest.version + 1 if latest else 1,
            status="draft",
            body=latest.body.model_copy(update=text)
            if latest
            else MandateDraft(**text, agents=[agent_id]),
            owners=latest.owners if latest else [actor],
            created_by=actor,
            edited_by=actor,
            provenance=Provenance(
                kind="rovo",
                confluence_url=prompt.confluence_url,
                page_title=prompt.page_title,
                prompt=prompt.prompt,
                prompt_hash=digest,
                captured_at=prompt.captured_at,
                imported_by=actor,
                imported_at=now,
            ),
            created_at=now,
            updated_at=now,
        )
        self._insert(session, record, "importado do Rovo")
        records.append(record)
        return Loaded(mandate_id=mandate_id, version=record.version, result="created")

    # -- carga do YAML ---------------------------------------------------

    def load_yaml(self, actor: str, mandates: list[Mandate]) -> list[Loaded]:
        """Carga do catálogo curado em git: cada arquivo vira a versão dele, com o status do
        arquivo. A revisão aconteceu no git, então a separação de quem edita e quem aprova
        não se aplica aqui. Versão já carregada com o mesmo conteúdo não muda; com outro
        conteúdo, é erro."""
        now = self._clock()
        loaded: list[Loaded] = []
        with Session(self._engine) as session, session.begin():
            for mandate in mandates:
                loaded.append(self._load_one(session, actor, mandate, now))
        return loaded

    def _load_one(self, session: Session, actor: str, mandate: Mandate, now: datetime) -> Loaded:
        check_agents(mandate, self._agents)
        rows = self._locked(session, mandate.id)
        versions = [record_from_row(row) for row in rows]
        body = draft_of(mandate)
        same = next((record for record in versions if record.version == mandate.version), None)
        if same is not None:
            if same.body != body:
                raise DomainError(
                    f"{mandate.id} v{mandate.version} já está no banco com outro conteúdo; "
                    "suba a versão no arquivo"
                )
            return Loaded(mandate_id=mandate.id, version=mandate.version, result="unchanged")
        if mandate.status in OPEN:
            _check_no_open(versions, mandate.id)
        if mandate.status == "approved":
            newer = [r for r in versions if r.status == "approved" and r.version > mandate.version]
            if newer:
                raise DomainError(
                    f"{mandate.id} já tem a v{newer[0].version} aprovada, mais nova que o arquivo"
                )
            self._supersede(session, rows, mandate.version, actor, now)
        reviewed = mandate.status in EVALUATED
        record = MandateRecord(
            id=mandate.id,
            version=mandate.version,
            status=mandate.status,
            body=body,
            owners=versions[-1].owners if versions else [actor],
            created_by=actor,
            edited_by=actor,
            approved_by=actor if reviewed else None,
            approved_at=now if reviewed else None,
            provenance=Provenance(kind="yaml", imported_by=actor, imported_at=now),
            created_at=now,
            updated_at=now,
        )
        self._insert(session, record, "carga do YAML")
        return Loaded(mandate_id=mandate.id, version=mandate.version, result="created")

    # -- leitura -----------------------------------------------------------

    def known_fields(self) -> list[KnownField]:
        """Os campos lógicos que o submit aceita, com os projetos que os mapeiam."""
        return known_fields(self._fields)

    def latest(
        self,
        status: MandateStatus | None = None,
        q: str | None = None,
        in_force: bool = False,
        agent: str | None = None,
    ) -> list[MandateRecord]:
        """A última versão de cada id, filtrada pelo status dela, por trecho do id ou do
        título e pelo agente que ela lista. Com `in_force`, no lugar da última vem a versão que
        a avaliação usa hoje (aprovada e na vigência), mesmo com um rascunho aberto depois
        dela."""
        query = select(MandateRow).order_by(MandateRow.id, MandateRow.version)
        if in_force:
            query = query.where(MandateRow.status == "approved")
        with Session(self._engine) as session:
            records = [record_from_row(row) for row in session.scalars(query)]
        if in_force:
            today = self._clock().date()
            active = active_mandates([as_mandate(record) for record in records], today)
            keep = {(mandate.id, mandate.version) for mandate in active}
            records = [record for record in records if (record.id, record.version) in keep]
        last = {record.id: record for record in records}
        needle = (q or "").casefold()
        return [
            record
            for record in last.values()
            if (status is None or record.status == status)
            and (agent is None or agent in (record.body.agents or []))
            and needle in f"{record.id} {record.body.title}".casefold()
        ]

    def versions(self, mandate_id: str) -> list[MandateRecord]:
        query = select(MandateRow).where(MandateRow.id == mandate_id).order_by(MandateRow.version)
        with Session(self._engine) as session:
            found = [record_from_row(row) for row in session.scalars(query)]
        if not found:
            raise NotFoundError(f"Mandate {mandate_id} não encontrado")
        return found

    def version(self, mandate_id: str, version: int) -> MandateRecord:
        with Session(self._engine) as session:
            row = session.get(MandateRow, (mandate_id, version))
            if row is None:
                raise NotFoundError(f"Mandate {mandate_id} v{version} não encontrado")
            return record_from_row(row)

    def events(self, mandate_id: str) -> list[MandateEvent]:
        query = (
            select(MandateEventRow)
            .where(MandateEventRow.mandate_id == mandate_id)
            .order_by(MandateEventRow.id)
        )
        with Session(self._engine) as session:
            return [
                MandateEvent.model_validate(row, from_attributes=True)
                for row in session.scalars(query)
            ]
