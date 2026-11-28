"""A proposta é do site do Jira de quem pediu: quem está conectado a outro site não a vê nem
a decide, mesmo que lá exista uma issue com a mesma chave."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from plataforma.gabarito.service import NotFoundError
from plataforma.identity import User
from plataforma.proposals.service import ProposalService
from plataforma.proposals.types import FieldProposal, ProposalPayload

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
ANA, BIA = uuid4(), uuid4()


class Sites:
    """Todo mundo lê a issue e as páginas; cada pessoa está conectada a um site."""

    def __init__(self, sites: dict[UUID, str | None]):
        self._sites = sites

    def site(self, user_id: UUID) -> str | None:
        return self._sites[user_id]

    def can_read(self, user_id: UUID, issue_key: str) -> bool:
        return True

    def can_read_page(self, user_id: UUID, page_id: str) -> bool:
        return True

    def can_write(self, user_id: UUID) -> bool:
        return True

    def can_publish(self, user_id: UUID) -> bool:
        return True


class Book:
    def __init__(self, proposal: FieldProposal):
        self._proposal = proposal

    def get(self, proposal_id: UUID) -> FieldProposal:
        return self._proposal


def proposal(cloud_id: str | None) -> FieldProposal:
    payload = {"issue_key": "PSR-1", "field_id": "description", "logical_field": "description"}
    return FieldProposal(
        id=uuid4(),
        run_id=uuid4(),
        payload_hash="0" * 64,
        base_text="antes",
        rationale="r",
        status="pending",
        error_code=None,
        requested_by=ANA,
        decided_by=None,
        decided_at=None,
        decision_note=None,
        approved_payload_hash=None,
        created_at=NOW,
        expires_at=NOW,
        applied_at=None,
        source_run_id=uuid4(),
        mandate_id="ARQ-014",
        mandate_version=1,
        payload=ProposalPayload(**payload, value="depois", cloud_id=cloud_id),
        field_name="Descrição",
        base_hash="0" * 64,
    )


def user(user_id: UUID) -> User:
    return User(id=user_id, subject=str(user_id), display_name="x", email=None, created_at=NOW)


@pytest.mark.xfail(strict=True, reason="a proposta não guarda o site nem o confere")
def test_someone_connected_to_another_site_neither_sees_nor_decides_the_proposal():
    found = proposal("site-a")
    service = ProposalService(Book(found), None, Sites({ANA: "site-a", BIA: "site-b"}), None, None)

    assert service.visible(user(ANA), found.id) is found
    with pytest.raises(NotFoundError):
        service.visible(user(BIA), found.id)
    with pytest.raises(NotFoundError):
        service.approve(user(BIA), found.id, found.payload_hash)
