from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, DateTime, Engine, MetaData, create_engine, event, make_url
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from plataforma.config import PlatformConfig

MIGRATIONS = Path(__file__).parent / "migrations"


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


def metadata() -> MetaData:
    """Todas as tabelas da plataforma, para o Alembic e para os testes."""
    import plataforma.audit  # noqa: F401
    import plataforma.budget  # noqa: F401
    import plataforma.builder.store  # noqa: F401
    import plataforma.gabarito.store  # noqa: F401
    import plataforma.identity  # noqa: F401
    import plataforma.jira.connection  # noqa: F401
    import plataforma.mandates.store  # noqa: F401
    import plataforma.proposals.store  # noqa: F401
    import plataforma.retention  # noqa: F401
    import plataforma.runs.store  # noqa: F401

    return Base.metadata


def database_url(config: PlatformConfig, env: Mapping[str, str]) -> str:
    """DATABASE_URL; sem ela, o SQLite local de config/platform.toml (só CLI)."""
    url = env.get("DATABASE_URL", "").strip()
    return url or f"sqlite:///{config.paths.database.as_posix()}"


def _sqlite_foreign_keys(connection: Any, _record: Any) -> None:
    connection.execute("PRAGMA foreign_keys=ON")


def sqlalchemy_url(url: str) -> URL:
    """Aceita postgresql:// (formato comum) e usa o driver psycopg 3."""
    parsed = make_url(url)
    if parsed.drivername in ("postgresql", "postgres"):
        return parsed.set(drivername="postgresql+psycopg")
    return parsed


def make_engine(url: str) -> Engine:
    parsed = sqlalchemy_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database:
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(parsed, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _sqlite_foreign_keys)
    return engine


def alembic_config(url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", MIGRATIONS.as_posix())
    config.attributes["url"] = url
    return config


def upgrade(url: str) -> None:
    """Leva o banco ao schema atual. Único caminho que cria tabelas fora dos testes."""
    command.upgrade(alembic_config(url), "head")


def open_database(url: str) -> Engine:
    upgrade(url)
    return make_engine(url)
