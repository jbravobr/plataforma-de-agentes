from collections.abc import Collection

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
KEEPER_ONLY: set[MandateTransition] = {"discard"}
"""Só owners e quem criou a versão; o mesmo vale para editar o rascunho."""


class NotOwnerError(DomainError):
    pass


class SameEditorError(DomainError):
    """Quem escreveu qualquer parte da versão (criou o rascunho ou o editou) não a aprova: a
    regra vale para toda avaliação futura, então são duas pessoas."""


class MandateChangedError(DomainError):
    """A versão mudou depois que a tela de quem aprova a mostrou."""


def require_keeper(record: MandateRecord, actor: str) -> None:
    """Editar e descartar o rascunho: só owners e quem criou a versão."""
    if actor not in record.owners and actor != record.created_by:
        raise NotOwnerError(
            f"{actor} não é owner de {record.id} nem criou a v{record.version} "
            f"(owners: {', '.join(record.owners)})"
        )


def transition_mandate(current: MandateStatus, event: MandateTransition) -> MandateStatus:
    try:
        return MANDATE_TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise InvalidTransitionError(f"Mandate em {current} não aceita {event}") from exc


def decide(
    record: MandateRecord, event: MandateTransition, actor: str, editors: Collection[str] = ()
) -> MandateStatus:
    """O status novo, se o evento vale neste status e para este ator. `editors`: quem tem
    evento `edited` na versão; com quem a criou, ninguém deles aprova."""
    status = transition_mandate(record.status, event)
    if event in OWNER_ONLY and actor not in record.owners:
        raise NotOwnerError(
            f"{actor} não é owner de {record.id} (owners: {', '.join(record.owners)})"
        )
    if event in KEEPER_ONLY:
        require_keeper(record, actor)
    if event == "approve" and actor in {record.created_by, record.edited_by, *editors}:
        raise SameEditorError(f"{actor} escreveu parte de {record.id} v{record.version}")
    return status
