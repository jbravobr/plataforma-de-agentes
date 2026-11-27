from typing import Protocol

from plataforma.config import Destination
from plataforma.domain import Frozen
from plataforma.generation.types import Attachment

ARTIFACT_PROPERTY = "plataforma.artifact"
"""Propriedade de conteúdo com o id lógico do artefato: é por ela que a página é achada."""
PAYLOAD_PROPERTY = "plataforma.payload_hash"
"""Propriedade com o hash da proposta publicada por último: a retomada sabe que já escreveu."""


class Page(Frozen):
    """Uma página como a plataforma a vê. `body` em storage format; `payload_hash` só vem
    preenchido de `find_artifact`."""

    id: str
    title: str
    version: int
    body: str
    url: str
    payload_hash: str | None = None


class ConfluenceError(Exception):
    """Falha do Confluence sem motivo melhor (5xx, rede, resposta inesperada)."""


class ConfluenceForbiddenError(ConfluenceError):
    """403: a pessoa não pode escrever ali."""


class ConfluenceRejectedError(ConfluenceError):
    """400: o Confluence recusou o conteúdo (corpo inválido, título repetido no espaço)."""


class PageConflictError(ConfluenceError):
    """409 na atualização: a versão da página não é mais a que a plataforma leu."""


class Confluence(Protocol):
    """O Confluence com o acesso de uma pessoa."""

    def page(self, page_id: str) -> Page | None:
        """A página com o corpo; None se não existe ou a pessoa não a lê."""
        ...

    def parent_id(self, destination: Destination) -> str:
        """O id da página-pai do destino; ConfigError se ela não existe."""
        ...

    def find_artifact(self, parent_id: str, artifact_id: str) -> Page | None:
        """A filha de `parent_id` cuja propriedade `plataforma.artifact` é `artifact_id`, com
        `payload_hash` preenchido; nunca pelo título."""
        ...

    def create(self, space_key: str, parent_id: str, title: str, body: str) -> Page: ...

    def update(self, page_id: str, title: str, body: str, version: int) -> Page:
        """Grava como `version` (a atual + 1); PageConflictError se a atual mudou."""
        ...

    def set_property(self, page_id: str, key: str, value: str) -> None: ...

    def attach(self, page_id: str, attachment: Attachment) -> None:
        """Cria o anexo, ou uma versão nova dele se o nome já existe na página."""
        ...
