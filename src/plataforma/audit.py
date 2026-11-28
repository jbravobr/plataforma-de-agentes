"""Auditoria só de acréscimo: o que cada avaliação concluiu e como cada proposta terminou.

As linhas não têm chave estrangeira: valem pelo prazo de `audit_days`, mais que o snapshot e
a avaliação guardados no run, e não dependem de nada que a retenção apaga antes.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from plataforma.db import Base, UtcDateTime
from plataforma.evaluation.types import Evaluation
from plataforma.proposals.store import ProposalRow
from plataforma.runs.store import RunRow


class FindingAuditRow(Base):
    """Um achado de uma avaliação concluída, gravado na transação que marca o run succeeded."""

    __tablename__ = "finding_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    agent_id: Mapped[str] = mapped_column(String(100))
    issue_key: Mapped[str] = mapped_column(String(50))
    requested_by: Mapped[UUID] = mapped_column(Uuid)
    mandate_id: Mapped[str] = mapped_column(String(50))
    mandate_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(50))
    rationale: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON)
    model_alias: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(50))
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), index=True)


class ProposalAuditRow(Base):
    """Uma proposta que chegou a um status final, gravada na transação dessa mudança. O alvo
    depende do tipo: `field_id` e `base_hash` na field_update; `artifact_id`, `base_version` e
    `page_url` na page_publish."""

    __tablename__ = "proposal_audit"
    proposal_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    issue_key: Mapped[str] = mapped_column(String(50))
    field_id: Mapped[str | None] = mapped_column(String(100))
    artifact_id: Mapped[str | None] = mapped_column(String(200))
    payload_hash: Mapped[str] = mapped_column(String(64))
    base_hash: Mapped[str | None] = mapped_column(String(64))
    base_version: Mapped[int | None] = mapped_column(Integer)
    page_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    requested_by: Mapped[UUID] = mapped_column(Uuid)
    decided_by: Mapped[UUID | None] = mapped_column(Uuid)
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    applied_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), index=True)


def finding_audit(run: RunRow, evaluation: Evaluation, at: datetime) -> list[FindingAuditRow]:
    """As linhas de auditoria dos achados: o veredito e os trechos citados, sem o snapshot."""
    return [
        FindingAuditRow(
            run_id=run.id,
            agent_id=run.agent_id,
            issue_key=evaluation.issue_key,
            requested_by=run.requested_by,
            mandate_id=finding.mandate_id,
            mandate_version=finding.mandate_version,
            status=finding.status,
            reason=finding.reason,
            rationale=finding.rationale,
            evidence=[item.model_dump(mode="json") for item in finding.evidence],
            model_alias=evaluation.model_alias,
            prompt_version=evaluation.prompt_version,
            snapshot_hash=evaluation.snapshot_hash,
            created_at=at,
        )
        for finding in evaluation.findings
    ]


def proposal_audit(proposal: ProposalRow, at: datetime) -> ProposalAuditRow:
    page = proposal.page or {}
    return ProposalAuditRow(
        proposal_id=proposal.id,
        kind=proposal.kind,
        issue_key=proposal.issue_key,
        field_id=proposal.field_id,
        artifact_id=page.get("artifact_id"),
        payload_hash=proposal.payload_hash,
        base_hash=proposal.base_hash,
        base_version=page.get("base_version"),
        page_url=proposal.page_url,
        status=proposal.status,
        requested_by=proposal.requested_by,
        decided_by=proposal.decided_by,
        decided_at=proposal.decided_at,
        applied_at=proposal.applied_at,
        created_at=at,
    )
