from plataforma.domain import DomainError
from plataforma.proposals.types import ProposalStatus, ProposalTransition

PROPOSAL_TRANSITIONS: dict[tuple[ProposalStatus, ProposalTransition], ProposalStatus] = {
    ("pending", "approve"): "approved",
    ("pending", "reject"): "rejected",
    ("pending", "expire"): "expired",
    ("pending", "fail"): "failed",
    ("approved", "start_write"): "writing",
    ("approved", "expire"): "expired",
    ("approved", "fail"): "failed",
    ("writing", "applied"): "applied",
    ("writing", "stale"): "stale",
    ("writing", "fail"): "failed",
    ("writing", "expire"): "expired",
}

FINAL: set[ProposalStatus] = {"applied", "rejected", "expired", "stale", "failed"}


class InvalidTransitionError(DomainError):
    pass


def transition_proposal(current: ProposalStatus, event: ProposalTransition) -> ProposalStatus:
    try:
        return PROPOSAL_TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise InvalidTransitionError(f"proposta em {current} não aceita {event}") from exc
