from dataclasses import dataclass
from typing import NamedTuple, Protocol

from pydantic import JsonValue

from plataforma.confluence.ports import Confluence
from plataforma.domain import Frozen
from plataforma.evaluation.ports import Usage
from plataforma.generation.types import Artifact, GenerationContext
from plataforma.jira.access import JiraError

Options = dict[str, JsonValue]


class GeneratorRefusedError(Exception):
    """O modelo recusou gerar."""


class GeneratorOutputError(Exception):
    """O modelo não devolveu o artefato no formato pedido, nem depois do reparo."""


class Generated(NamedTuple):
    artifact: Artifact
    usage: Usage | None = None


class Generator(Protocol):
    """Gera o artefato estruturado do agente. `artifact_type` reconstrói o artefato do JSON
    guardado no checkpoint."""

    model_alias: str
    prompt_version: str
    artifact_type: type[Artifact]

    def generate(self, context: GenerationContext, options: Options) -> Generated: ...


class IssueLinks(Protocol):
    def remote_links(self, issue_key: str) -> list[str]:
        """URL e globalId de cada remote link da issue, como o Jira devolve."""
        ...


class CommentGoneError(JiraError):
    """O comentário que a plataforma ia editar não existe mais."""


class PageLink(Frozen):
    """O comentário que leva o link da página publicada à issue. `marker` identifica o
    artefato e a escrita: com ele, a retomada acha o comentário que ela mesma já criou."""

    title: str
    url: str
    marker: str


def comment_lines(link: PageLink) -> list[str]:
    """As linhas do comentário; a versão do Jira (ADF) tem este mesmo texto plano."""
    return [
        f"Página publicada no Confluence depois de aprovação: {link.title}",
        link.url,
        link.marker,
    ]


class IssueComments(Protocol):
    def find(self, issue_key: str, marker: str) -> str | None:
        """O id do comentário mais antigo que tem `marker` numa linha só dele."""
        ...

    def create(self, issue_key: str, link: PageLink) -> str:
        """O id do comentário criado."""
        ...

    def update(self, issue_key: str, comment_id: str, link: PageLink) -> None:
        """`CommentGoneError` se o comentário não existe mais."""
        ...


@dataclass(frozen=True)
class Workspace:
    """O Jira e o Confluence que um agente gerador usa com o acesso de uma pessoa: antes da
    aprovação, o de quem pediu; na publicação, o de quem aprovou."""

    confluence: Confluence
    links: IssueLinks
    comments: IssueComments
