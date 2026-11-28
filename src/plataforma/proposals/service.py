from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID

from plataforma.agents import AgentRegistry
from plataforma.domain import DomainError
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.types import Mandate
from plataforma.gabarito.service import NotFoundError
from plataforma.identity import User
from plataforma.proposals.repository import Position, Proposals
from plataforma.proposals.rules import failed_finding
from plataforma.proposals.types import (
    FindingProposal,
    Proposal,
    ProposalEvent,
    ProposalKind,
    ProposalStatus,
)
from plataforma.runs.service import RunService
from plataforma.runs.types import ProposalInput, Run


class WriteScopeMissingError(DomainError):
    """A conexão com o Jira não tem o escopo write:jira-work."""


class PublishScopeMissingError(DomainError):
    """A conexão não tem os escopos de publicar no Confluence e comentar na issue."""


class IssueGate(Protocol):
    """O que o Jira deixa cada pessoa fazer, com o acesso dela."""

    def can_read(self, user_id: UUID, issue_key: str) -> bool: ...

    def can_read_page(self, user_id: UUID, page_id: str) -> bool: ...

    def site(self, user_id: UUID) -> str | None:
        """O site do Jira da conexão da pessoa; None nos modos locais ou sem conexão."""
        ...

    def can_write(self, user_id: UUID) -> bool: ...

    def can_publish(self, user_id: UUID) -> bool: ...


ScopeCheck = tuple[Callable[[IssueGate, UUID], bool], type[DomainError], str]
SCOPE_OF: dict[ProposalKind, ScopeCheck] = {
    "field_update": (
        lambda gate, user_id: gate.can_write(user_id),
        WriteScopeMissingError,
        "reconecte o Jira para permitir escrita",
    ),
    "page_publish": (
        lambda gate, user_id: gate.can_publish(user_id),
        PublishScopeMissingError,
        "reconecte a Atlassian para permitir publicar no Confluence",
    ),
}
"""O que a conexão de quem aprova precisa ter, pelo tipo da proposta."""
PAGES_OF: dict[ProposalKind, Callable[[Any], list[str]]] = {
    "field_update": lambda _proposal: [],
    "page_publish": lambda proposal: [source.page_id for source in proposal.payload.sources],
}
"""As páginas do Confluence que entraram no conteúdo da proposta."""
MANDATES_OF: dict[ProposalKind, Callable[[Any], list[tuple[str, int]]]] = {
    "field_update": lambda proposal: [(proposal.mandate_id, proposal.mandate_version)],
    "page_publish": lambda proposal: [(f.mandate_id, f.mandate_version) for f in proposal.findings],
}


class ProposalService:
    """Propostas em nome de uma pessoa.

    Pedir: só quem pediu a avaliação de origem. Ver e decidir: qualquer pessoa conectada ao
    site do Jira da proposta que lê a issue e cada página do Confluence que entrou no conteúdo,
    com o próprio acesso; as outras recebem 404. Aprovar exige também conexão com escopo de
    escrita, inclusive para o próprio solicitante.
    """

    def __init__(
        self,
        proposals: Proposals,
        runs: RunService,
        gate: IssueGate,
        catalog: MandateCatalog,
        agents: AgentRegistry,
    ):
        self._proposals = proposals
        self._runs = runs
        self._gate = gate
        self._catalog = catalog
        self._agents = agents

    def request(
        self,
        user: User,
        source_run_id: UUID,
        mandate_id: str,
        idempotency_key: str,
        before_create: Callable[[], None] = lambda: None,
    ) -> tuple[Run, bool]:
        source = self._runs.visible(user, source_run_id)
        if not self._agents.get(source.job.agent_id).proposals:
            raise DomainError(f"o agente {source.job.agent_id} não propõe correção")
        failed_finding(source, user.id, mandate_id)
        job = ProposalInput(
            agent_id=source.job.agent_id,
            issue_key=source.job.issue_key,
            source_run_id=source.id,
            mandate_id=mandate_id,
        )
        return self._runs.request(user, job, idempotency_key, before_create)

    def of_source(self, source: Run) -> list[FindingProposal]:
        """Os pedidos de proposta da avaliação `source`, que a pessoa já vê."""
        return self._proposals.of_source(source.id)

    def list_mine(
        self, user: User, status: ProposalStatus | None, after: Position | None, limit: int
    ) -> tuple[list[Proposal], Position | None]:
        return self._proposals.list_for(user.id, status, after, limit)

    def visible(self, user: User, proposal_id: UUID) -> Proposal:
        proposal = self._proposals.get(proposal_id)
        if (
            proposal is None
            or proposal.payload.cloud_id not in (None, self._gate.site(user.id))
            or not self._gate.can_read(user.id, proposal.payload.issue_key)
            or not all(
                self._gate.can_read_page(user.id, page)
                for page in PAGES_OF[proposal.kind](proposal)
            )
        ):
            raise NotFoundError(f"proposta {proposal_id} não encontrada")
        return proposal

    def detail(
        self, user: User, proposal_id: UUID
    ) -> tuple[Proposal, list[Mandate], list[ProposalEvent]]:
        """A proposta, as regras que ela cita (a do achado, ou as dos achados do artefato)
        e os eventos."""
        proposal = self.visible(user, proposal_id)
        found = (self._catalog.get(*ref) for ref in MANDATES_OF[proposal.kind](proposal))
        mandates = [mandate for mandate in found if mandate is not None]
        return proposal, mandates, self._proposals.events(proposal_id)

    def approve(self, user: User, proposal_id: UUID, payload_hash: str) -> Proposal:
        proposal = self.visible(user, proposal_id)
        allowed, error, message = SCOPE_OF[proposal.kind]
        if not allowed(self._gate, user.id):
            raise error(message)
        return self._proposals.approve(proposal_id, user.id, payload_hash)

    def reject(self, user: User, proposal_id: UUID, note: str) -> Proposal:
        self.visible(user, proposal_id)
        return self._proposals.reject(proposal_id, user.id, note)
