from collections.abc import Iterable
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import Field
from sqlalchemy import String, Uuid, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.domain import Frozen


class Principal(Frozen):
    """Quem o token (ou o header do modo dev) diz que a pessoa é.

    `subject` é o ator dos gabaritos: estável e fora do controle de quem envia o corpo.
    """

    subject: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)


class User(Frozen):
    id: UUID
    subject: str
    display_name: str
    email: str | None
    created_at: datetime


class UserRow(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    subject: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime())


class Person(Frozen):
    """Uma pessoa como as telas a mostram: o id e o nome exibido, lido de `users` a cada
    leitura (o nome segue o do token no último acesso)."""

    id: UUID
    display_name: str


def people(session: Session, ids: Iterable[UUID]) -> dict[UUID, Person]:
    query = select(UserRow.id, UserRow.display_name).where(UserRow.id.in_(set(ids)))
    return {row.id: Person.model_validate(row._mapping) for row in session.execute(query)}


def ensure_user(session: Session, principal: Principal, now: datetime) -> User:
    """Cria o usuário no primeiro acesso; depois mantém nome e e-mail iguais aos do token."""
    by_subject = select(UserRow).where(UserRow.subject == principal.subject)
    row = session.scalar(by_subject)
    if row is None:
        session.execute(
            insert(UserRow)
            .values(id=uuid4(), created_at=now, **principal.model_dump())
            .on_conflict_do_nothing(index_elements=["subject"])
        )
        row = session.scalar(by_subject)
    elif (row.display_name, row.email) != (principal.display_name, principal.email):
        row.display_name, row.email = principal.display_name, principal.email
    return User.model_validate(row, from_attributes=True)
