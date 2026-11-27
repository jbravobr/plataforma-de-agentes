from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.identity import UserRow


class JiraConnectionRow(Base):
    """Conexão OAuth 3LO de uma pessoa com o Jira; o refresh token fica só cifrado."""

    __tablename__ = "jira_connections"
    user_id: Mapped[UUID] = mapped_column(ForeignKey(UserRow.id), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(128))
    cloud_id: Mapped[str] = mapped_column(String(64))
    refresh_token_cipher: Mapped[str] = mapped_column(Text)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    status: Mapped[str] = mapped_column(String(20))
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime())
