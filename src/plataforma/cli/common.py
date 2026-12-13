import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

import anthropic
import typer
from pydantic import ValidationError

from plataforma.config import ConfigError
from plataforma.domain import DomainError
from plataforma.jira.access import ApiTokenAccess, JiraClient, JiraError
from plataforma.modelo.provedor import ErroDoProvedor

EXIT_ERROR = 2

Author = Annotated[
    str | None,
    typer.Option("--author", envvar="PLATAFORMA_USER", help="Quem age; padrão: PLATAFORMA_USER."),
]


def actor_from(author: str | None) -> str:
    if not author or not author.strip():
        raise DomainError("informe --author ou a variável PLATAFORMA_USER")
    return author.strip()


@contextmanager
def boundary() -> Iterator[None]:
    """Erros esperados viram mensagem e exit code 2, sem traceback."""
    try:
        yield
    except (
        ConfigError,
        DomainError,
        JiraError,
        ValidationError,
        anthropic.APIError,
        ErroDoProvedor,
    ) as exc:
        typer.echo(f"erro: {exc}", err=True)
        raise typer.Exit(EXIT_ERROR) from exc


def jira_client() -> JiraClient:
    return JiraClient(ApiTokenAccess.from_env(os.environ))
