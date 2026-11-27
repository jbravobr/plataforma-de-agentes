"""Artefatos que um agente gera e o contexto de onde ele os gera."""

import hashlib
from typing import ClassVar, Literal

from pydantic import Field

from plataforma.confluence.storage import heading, paragraphs
from plataforma.domain import Frozen
from plataforma.evaluation.types import IssueSnapshot, LogicalField

SkipReason = Literal["unreadable", "unresolved", "context_full"]
"""Por que uma página ligada ficou fora do contexto: quem pediu não a lê (ou ela não existe),
a referência não diz o id da página (link curto), ou o limite total de texto acabou."""


class AttachmentDigest(Frozen):
    """O que do anexo entra no payload aprovado: o nome, o tipo e o sha256 do conteúdo."""

    name: str
    media_type: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Attachment(Frozen):
    """Um arquivo derivado do artefato (`.mmd`, `.drawio`, `.svg`), sempre texto."""

    name: str = Field(pattern=r"^[\w][\w.-]*$", max_length=200)
    media_type: str = Field(min_length=1)
    content: str

    def digest(self) -> AttachmentDigest:
        sha256 = hashlib.sha256(self.content.encode("utf-8")).hexdigest()
        return AttachmentDigest(name=self.name, media_type=self.media_type, sha256=sha256)


class Artifact(Frozen):
    """Base dos artefatos estruturados. O modelo gera só a estrutura; texto para as regras,
    corpo da página e anexos são derivados por código.

    A subclasse define `KIND` (parte do id lógico do artefato), `LABEL` (no título da
    página), os campos e `sections()`. As seções são os campos lógicos que as regras do agente
    citam."""

    KIND: ClassVar[str]
    LABEL: ClassVar[str]

    def sections(self) -> dict[LogicalField, str]:
        raise NotImplementedError

    def render_text(self) -> str:
        return "\n\n".join(f"{name}\n{text}" for name, text in self.sections().items())

    def page_body(self) -> str:
        """Corpo da página em storage format: um título por seção e o texto em parágrafos."""
        return "".join(heading(name) + paragraphs(text) for name, text in self.sections().items())

    def attachments(self) -> list[Attachment]:
        return []

    def problems(self) -> list[str]:
        """Validação determinística além do schema (referências, numeração, obrigatórios).
        Algum problema: o run falha com domain_rule e nada vira proposta."""
        return []


class ContextPage(Frozen):
    page_id: str
    title: str
    url: str
    text: str
    truncated: bool = Field(description="O texto foi cortado pelo limite da página ou do total.")


class SkippedPage(Frozen):
    ref: str = Field(description="O id da página, ou a URL quando ela não diz o id.")
    reason: SkipReason


class GenerationContext(Frozen):
    """A issue e as páginas do Confluence ligadas a ela, lidas com o acesso de quem pediu."""

    issue: IssueSnapshot
    pages: list[ContextPage]
    skipped: list[SkippedPage]

    def summary(self) -> dict[str, str | int]:
        """O que entrou e o que ficou fora, para o evento do run: ids e motivos, sem texto."""
        return {
            "pages": ",".join(page.page_id for page in self.pages),
            "truncated": ",".join(page.page_id for page in self.pages if page.truncated),
            "skipped": ",".join(f"{item.ref}:{item.reason}" for item in self.skipped),
            "chars": sum(len(page.text) for page in self.pages),
        }
