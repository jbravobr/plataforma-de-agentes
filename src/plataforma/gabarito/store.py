from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy import (
    JSON,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    select,
)
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.types import TypeDecorator

from plataforma.gabarito.types import (
    Case,
    CaseStatus,
    Critique,
    CritiqueStatus,
    EvalRun,
    Label,
    Suite,
)

M = TypeVar("M", bound=BaseModel)


class UtcDateTime(TypeDecorator[datetime]):
    """Grava sempre em UTC; o SQLite devolve sem fuso e aqui o fuso volta."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("datetime sem fuso horário")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None or value.tzinfo is not None:
            return value
        return value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class SuiteRow(Base):
    __tablename__ = "suites"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    agent_id: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    owners: Mapped[list] = mapped_column(JSON)
    mandate_ids: Mapped[list] = mapped_column(JSON)
    thresholds: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))


class CaseRow(Base):
    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("suites.id"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    source: Mapped[dict] = mapped_column(JSON)
    tags: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), index=True)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())


class LabelRow(Base):
    __tablename__ = "labels"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id"), index=True)
    mandate_id: Mapped[str] = mapped_column(String(50))
    mandate_version: Mapped[int] = mapped_column(Integer)
    verdict: Mapped[str] = mapped_column(String(20))
    rationale: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
    supersedes: Mapped[str | None] = mapped_column(ForeignKey("labels.id"))


class CritiqueRow(Base):
    __tablename__ = "critiques"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("suites.id"), index=True)
    target: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(40))
    body: Mapped[str] = mapped_column(Text)
    proposed_verdict: Mapped[str | None] = mapped_column(String(20))
    author: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), index=True)
    resolution_note: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class EvalRunRow(Base):
    __tablename__ = "eval_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("suites.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime(), index=True)
    model_alias: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(50))
    mandate_versions: Mapped[dict] = mapped_column(JSON)
    git_sha: Mapped[str | None] = mapped_column(String(64))
    results: Mapped[list] = mapped_column(JSON)
    metrics: Mapped[dict] = mapped_column(JSON)


ROWS: dict[type[BaseModel], tuple[type[Base], set[str]]] = {
    Suite: (SuiteRow, {"owners", "mandate_ids", "thresholds"}),
    Case: (CaseRow, {"snapshot", "source", "tags"}),
    Label: (LabelRow, set()),
    Critique: (CritiqueRow, set()),
    EvalRun: (EvalRunRow, {"mandate_versions", "results", "metrics"}),
}


def _row(model: BaseModel) -> Base:
    row_type, json_fields = ROWS[type(model)]
    values = model.model_dump()
    values.update(model.model_dump(mode="json", include=json_fields))
    return row_type(**values)


def _model(model_type: type[M], row: Any) -> M:
    return model_type.model_validate(row, from_attributes=True)


def init_db(path: Path) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection: Any, _record: Any) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return engine


class Repository:
    def __init__(self, session: Session):
        self._session = session

    def save(self, model: BaseModel) -> None:
        self._session.merge(_row(model))
        self._session.flush()

    def _get(self, model_type: type[M], key: str) -> M | None:
        row = self._session.get(ROWS[model_type][0], key)
        return None if row is None else _model(model_type, row)

    def get_suite(self, suite_id: str) -> Suite | None:
        return self._get(Suite, suite_id)

    def get_case(self, case_id: str) -> Case | None:
        return self._get(Case, case_id)

    def get_label(self, label_id: str) -> Label | None:
        return self._get(Label, label_id)

    def get_critique(self, critique_id: str) -> Critique | None:
        return self._get(Critique, critique_id)

    def get_run(self, run_id: str) -> EvalRun | None:
        return self._get(EvalRun, run_id)

    def list_suites(self) -> list[Suite]:
        rows = self._session.scalars(select(SuiteRow).order_by(SuiteRow.id))
        return [_model(Suite, row) for row in rows]

    def list_cases(self, suite_id: str, status: CaseStatus | None = None) -> list[Case]:
        query = select(CaseRow).where(CaseRow.suite_id == suite_id).order_by(CaseRow.id)
        if status:
            query = query.where(CaseRow.status == status)
        return [_model(Case, row) for row in self._session.scalars(query)]

    def labels_for(self, case_ids: list[str]) -> list[Label]:
        query = (
            select(LabelRow)
            .where(LabelRow.case_id.in_(case_ids))
            .order_by(LabelRow.created_at, LabelRow.id)
        )
        return [_model(Label, row) for row in self._session.scalars(query)]

    def list_critiques(
        self, suite_id: str | None = None, status: CritiqueStatus | None = None
    ) -> list[Critique]:
        query = select(CritiqueRow).order_by(CritiqueRow.created_at, CritiqueRow.id)
        if suite_id:
            query = query.where(CritiqueRow.suite_id == suite_id)
        if status:
            query = query.where(CritiqueRow.status == status)
        return [_model(Critique, row) for row in self._session.scalars(query)]

    def last_run(self, suite_id: str) -> EvalRun | None:
        query = (
            select(EvalRunRow)
            .where(EvalRunRow.suite_id == suite_id)
            .order_by(EvalRunRow.started_at.desc(), EvalRunRow.id.desc())
            .limit(1)
        )
        row = self._session.scalars(query).first()
        return None if row is None else _model(EvalRun, row)


class Store:
    def __init__(self, engine: Engine):
        self._engine = engine

    @contextmanager
    def transaction(self) -> Iterator[Repository]:
        with Session(self._engine) as session, session.begin():
            yield Repository(session)
