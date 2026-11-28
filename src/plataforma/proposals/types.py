from collections.abc import Collection
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue

from plataforma.domain import Frozen, canonical_hash
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.types import Finding, LogicalField
from plataforma.generation.types import Attachment, AttachmentDigest, SourcePage
from plataforma.runs.types import RunStatus

ProposalStatus = Literal[
    "pending", "approved", "writing", "applied", "rejected", "expired", "stale", "failed"
]
ProposalTransition = Literal[
    "approve", "reject", "expire", "start_write", "applied", "stale", "fail"
]
ProposalErrorCode = Literal[
    "payload_mismatch",
    "jira_write_scope_missing",
    "jira_forbidden",
    "jira_rejected",
    "jira_error",
    "write_unconfirmed",
    "run_ended",
    "confluence_forbidden",
    "confluence_rejected",
    "confluence_error",
]
ProposalKind = Literal["field_update", "page_publish"]
"""field_update: o texto inteiro de um campo da issue (fase 3); page_publish: uma página do
Confluence gerada por um agente, com o link comentado na issue."""
FieldKind = Literal["rich_text", "plain_text", "unsupported"]
"""Como o campo aceita escrita, pelo editmeta: ADF, string, ou um tipo que a plataforma não
escreve."""

MAX_VALUE_LENGTH = 32_000


class ProposalPayload(Frozen):
    """O que vai para o Jira. A aprovação fica presa ao hash destes valores. `cloud_id`: o site
    do Jira de quem pediu (None nos modos locais); quem está conectado a outro site não vê nem
    decide a proposta. Campo com default fica fora do hash enquanto vale o default: o hash de
    uma proposta aberta antes de o campo existir não muda."""

    issue_key: str
    field_id: str
    logical_field: LogicalField
    value: str
    cloud_id: str | None = None

    def payload_hash(self) -> str:
        return canonical_hash(self.model_dump(mode="json", exclude_defaults=True))


class FieldBase(Frozen):
    """O campo no momento da proposta: o valor bruto, como veio do Jira, e como ele aceita
    escrita (None: quem leu não pode editá-lo)."""

    field_id: str
    name: str
    raw: JsonValue
    kind: FieldKind | None


class Draft(Frozen):
    """O que o proponente sugere, antes de o servidor conferir."""

    logical_field: LogicalField
    value: str
    rationale: str
    usage: Usage | None = None


class PagePayload(Frozen):
    """O que vai para o Confluence. A aprovação fica presa ao hash destes valores; cada anexo
    entra pelo sha256 do conteúdo. `base_version` é a versão da página quando a proposta foi
    aberta, ou None se ela ainda não existia: a publicação só escreve se continua igual.
    `sources`: as páginas do Confluence que entraram no texto; quem vê e decide a proposta
    precisa ler cada uma. `cloud_id`: o site do Jira de quem pediu, como na proposta de campo.

    Campo com default fica fora do hash enquanto vale o default: o hash de uma proposta aberta
    antes de o campo existir não muda."""

    issue_key: str
    artifact_id: str
    space_key: str
    parent_id: str
    title: str
    body: str
    attachments: list[AttachmentDigest]
    base_version: int | None
    sources: list[SourcePage] = Field(default_factory=list)
    cloud_id: str | None = None
    orphan_attachments: list[str] = Field(
        default_factory=list,
        description="Anexos que publicações anteriores da plataforma deixaram na página e que "
        "esta versão não sobe nem mostra. Ficam na página: apagar anexo pede o escopo "
        "delete:attachment:confluence, que a plataforma não pede.",
    )

    def payload_hash(self) -> str:
        return canonical_hash(self.model_dump(mode="json", exclude_defaults=True))

    def orphans_after(self, names: Collection[str]) -> list[str]:
        """O que esta publicação subiu ou já deixava na página e uma versão com os anexos
        `names` não sobe."""
        left = [attachment.name for attachment in self.attachments] + self.orphan_attachments
        return [name for name in dict.fromkeys(left) if name not in names]


class ProposalBase(Frozen):
    """O que toda proposta tem: o ciclo de vida, a decisão e a aprovação presa ao hash.
    `base_text` é o texto do destino quando a proposta foi aberta (campo ou página).
    `payload_purged_at`: quando a retenção apagou o texto-base e, na página, os anexos."""

    id: UUID
    run_id: UUID
    payload_hash: str
    base_text: str | None
    rationale: str
    status: ProposalStatus
    error_code: ProposalErrorCode | None
    requested_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    decision_note: str | None
    approved_payload_hash: str | None
    created_at: datetime
    expires_at: datetime
    applied_at: datetime | None
    payload_purged_at: datetime | None = None


class FieldProposal(ProposalBase):
    """Novo texto de um campo, a partir do achado `fail` de uma avaliação."""

    kind: Literal["field_update"] = "field_update"
    source_run_id: UUID
    mandate_id: str
    mandate_version: int
    payload: ProposalPayload
    field_name: str
    base_hash: str


class PageProposal(ProposalBase):
    """Página gerada por um agente. `attachments` guarda o conteúdo que a publicação sobe;
    `findings`, o que as regras do agente acharam do artefato; `page_url`, a página que já
    existia quando a proposta foi aberta e, depois da publicação, a publicada."""

    kind: Literal["page_publish"] = "page_publish"
    payload: PagePayload
    attachments: list[Attachment]
    findings: list[Finding]
    page_url: str | None


Proposal = FieldProposal | PageProposal


class CommentSlot(Frozen):
    """O comentário com o link da página na issue, para a publicação de uma proposta.
    `nonce` entra na marca do comentário e, até o POST, só existe no banco. `previous_id`: o
    comentário que a plataforma criou numa publicação anterior do mesmo artefato e site."""

    nonce: str
    previous_id: str | None


class ProposalEvent(Frozen):
    """Uma mudança de status. `kind` é o status em que a proposta entrou; o detalhe nunca leva
    texto da issue."""

    id: int
    proposal_id: UUID
    at: datetime
    kind: ProposalStatus
    actor: UUID | None
    detail: dict[str, str | int | None]


class FindingProposal(Frozen):
    """Um pedido de proposta feito a partir de um achado: o run que prepara a proposta e, depois
    que ele a abre, a proposta. Enquanto o run não termina, o achado não aceita outro pedido."""

    run_id: UUID
    mandate_id: str
    run_status: RunStatus
    proposal_id: UUID | None
    status: ProposalStatus | None
