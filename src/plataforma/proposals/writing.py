import logging
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from plataforma.jira.adf import jira_value_to_text
from plataforma.proposals.ports import FieldWriter, WriteForbiddenError, WriteRejectedError
from plataforma.proposals.repository import Proposals
from plataforma.proposals.rules import WriteStep, next_write_step, same_text
from plataforma.proposals.types import (
    Proposal,
    ProposalErrorCode,
    ProposalPayload,
    ProposalTransition,
)

logger = logging.getLogger(__name__)

WriterFactory = Callable[[UUID], FieldWriter]
Ending = tuple[ProposalTransition, ProposalErrorCode | None]
ENDING_OF: dict[WriteStep, ProposalTransition] = {
    "applied": "applied",
    "expired": "expire",
    "stale": "stale",
}


def _warn(message: str, exc: Exception) -> None:
    logger.warning(message, extra={"error": type(exc).__name__})


def _put(writer: FieldWriter, payload: ProposalPayload) -> Ending:
    """PUT que falha sem dizer por quê é relido uma vez: o Jira pode ter gravado mesmo assim."""
    try:
        writer.write(payload.issue_key, payload.field_id, payload.value)
    except WriteForbiddenError:
        return "fail", "jira_forbidden"
    except WriteRejectedError:
        return "fail", "jira_rejected"
    except Exception as exc:
        _warn("PUT falhou; relendo o campo", exc)
        try:
            again = writer.read(payload.issue_key, payload.field_id)
        except Exception as reread:
            _warn("releitura depois do PUT falhou", reread)
            return "fail", "write_unconfirmed"
        if same_text(jira_value_to_text(again), payload.value):
            return "applied", None
        return "fail", "jira_error"
    return "applied", None


def write_approved(
    proposals: Proposals,
    writers: WriterFactory,
    proposal_id: UUID,
    clock: Callable[[], datetime],
) -> Proposal:
    """Escreve a proposta aprovada com o acesso de quem aprovou, nunca o de quem pediu.

    Só passa do hash e da reconciliação com o valor atual do campo para o PUT. Retomada depois
    de worker morto (proposta já em `writing`) segue o mesmo caminho: se o PUT anterior chegou
    ao Jira, a releitura acha o valor proposto e a proposta termina `applied` sem novo PUT.
    """
    proposal, resumed = proposals.begin_write(proposal_id)
    if proposal.status != "writing":
        return proposal
    payload = proposal.payload
    if payload.payload_hash() != proposal.approved_payload_hash:
        return proposals.finish(proposal_id, "fail", "payload_mismatch")
    writer = writers(proposal.decided_by)
    try:
        current = writer.read(payload.issue_key, payload.field_id)
    except Exception as exc:
        _warn("leitura antes da escrita falhou", exc)
        return proposals.finish(
            proposal_id, "fail", "write_unconfirmed" if resumed else "jira_error"
        )
    step = next_write_step(current, proposal, clock())
    ending = _put(writer, payload) if step == "put" else (ENDING_OF[step], None)
    return proposals.finish(proposal_id, *ending)
