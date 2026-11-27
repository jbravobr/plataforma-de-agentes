from plataforma.domain import DomainError, InvalidTransitionError
from plataforma.evaluation.types import MandateStatus
from plataforma.mandates.types import MandateRecord, MandateTransition

MANDATE_TRANSITIONS: dict[tuple[MandateStatus, MandateTransition], MandateStatus] = {
    ("draft", "submit"): "review",
    ("review", "request_changes"): "draft",
    ("review", "approve"): "approved",
    ("approved", "retire"): "retired",
    ("draft", "discard"): "discarded",
}

OPEN: set[MandateStatus] = {"draft", "review"}
"""No máximo uma versão aberta por id."""
FINAL: set[MandateStatus] = {"retired", "discarded"}
OWNER_ONLY: set[MandateTransition] = {"approve", "request_changes", "retire"}


class NotOwnerError(DomainError):
    pass


class SameEditorError(DomainError):
    """Quem fez a última edição do rascunho não aprova: a regra vale para toda avaliação
    futura, então são duas pessoas."""


def transition_mandate(current: MandateStatus, event: MandateTransition) -> MandateStatus:
    try:
        return MANDATE_TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise InvalidTransitionError(f"Mandate em {current} não aceita {event}") from exc


def decide(record: MandateRecord, event: MandateTransition, actor: str) -> MandateStatus:
    """O status novo, se o evento vale neste status e para este ator."""
    status = transition_mandate(record.status, event)
    if event in OWNER_ONLY and actor not in record.owners:
        raise NotOwnerError(
            f"{actor} não é owner de {record.id} (owners: {', '.join(record.owners)})"
        )
    if event == "approve" and actor == record.edited_by:
        raise SameEditorError(f"{actor} fez a última edição de {record.id} v{record.version}")
    return status
