from datetime import datetime
from typing import Literal

from plataforma.domain import DomainError, Frozen
from plataforma.gabarito.types import (
    Case,
    CaseEvent,
    CaseStatus,
    Critique,
    CritiqueKind,
    CritiqueStatus,
    CritiqueTarget,
    Label,
    SuiteStatus,
)

SUITE_TRANSITIONS: set[tuple[SuiteStatus, SuiteStatus]] = {
    ("draft", "active"),
    ("active", "archived"),
    ("draft", "archived"),
}

CASE_TRANSITIONS: dict[tuple[CaseStatus, CaseEvent], CaseStatus] = {
    ("proposed", "accept"): "accepted",
    ("proposed", "reject"): "rejected",
    ("accepted", "retire"): "retired",
    ("accepted", "reopen"): "proposed",
}

CRITIQUE_TRANSITIONS: dict[tuple[CritiqueStatus, bool], CritiqueStatus] = {
    ("open", True): "accepted",
    ("open", False): "rejected",
}

EffectKind = Literal["relabel", "retire_case", "reopen_case", "record"]

CRITIQUE_EFFECTS: dict[CritiqueKind, EffectKind] = {
    "label_wrong": "relabel",
    "case_irrelevant": "retire_case",
    "snapshot_insufficient": "reopen_case",
    "mandate_ambiguous": "record",
    "threshold_wrong": "record",
    "other": "record",
}

EFFECT_TARGETS: dict[EffectKind, set[CritiqueTarget]] = {
    "relabel": {"label"},
    "retire_case": {"case", "label"},
    "reopen_case": {"case", "label"},
    "record": {"suite", "case", "label", "mandate"},
}

CASE_EVENT_OF: dict[EffectKind, CaseEvent] = {"retire_case": "retire", "reopen_case": "reopen"}


def transition_suite(current: SuiteStatus, target: SuiteStatus) -> SuiteStatus:
    if current != target and (current, target) not in SUITE_TRANSITIONS:
        raise DomainError(f"suite não pode passar de {current} para {target}")
    return target


def transition_case(current: CaseStatus, event: CaseEvent) -> CaseStatus:
    try:
        return CASE_TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise DomainError(f"caso em {current} não aceita {event}") from exc


def imported_case_status(status: CaseStatus, by_owner: bool) -> CaseStatus:
    """Só owner traz o status curado do arquivo; o caso de qualquer outro entra para curadoria."""
    return status if by_owner else "proposed"


def transition_critique(current: CritiqueStatus, accept: bool) -> CritiqueStatus:
    try:
        return CRITIQUE_TRANSITIONS[(current, accept)]
    except KeyError as exc:
        raise DomainError(f"crítica já resolvida ({current})") from exc


def effect_of(kind: CritiqueKind, proposed: str | None) -> EffectKind:
    effect = CRITIQUE_EFFECTS[kind]
    return "record" if effect == "relabel" and proposed is None else effect


def check_critique_target(
    kind: CritiqueKind, target: CritiqueTarget, proposed: str | None
) -> None:
    if proposed is not None and kind != "label_wrong":
        raise DomainError("veredito proposto só cabe em crítica label_wrong")
    effect = effect_of(kind, proposed)
    if target not in EFFECT_TARGETS[effect]:
        allowed = ", ".join(sorted(EFFECT_TARGETS[effect]))
        raise DomainError(f"crítica {kind} precisa de alvo {allowed}, não {target}")


class CritiqueEffect(Frozen):
    new_label: Label | None = None
    case: Case | None = None


def accept_effect(
    critique: Critique,
    *,
    label: Label | None,
    case: Case | None,
    resolver: str,
    note: str,
    now: datetime,
    new_label_id: str,
) -> CritiqueEffect:
    """O que aceitar a crítica muda: um rótulo novo, um caso com novo status, ou nada."""
    effect = effect_of(critique.kind, critique.proposed_verdict)
    match effect:
        case "record":
            return CritiqueEffect()
        case "relabel":
            assert label is not None and critique.proposed_verdict is not None
            relabel = Label(
                id=new_label_id,
                case_id=label.case_id,
                mandate_id=label.mandate_id,
                mandate_version=label.mandate_version,
                verdict=critique.proposed_verdict,
                rationale=f"crítica {critique.id} aceita: {note}",
                author=resolver,
                created_at=now,
                supersedes=label.id,
            )
            return CritiqueEffect(new_label=relabel)
        case "retire_case" | "reopen_case":
            assert case is not None
            status = transition_case(case.status, CASE_EVENT_OF[effect])
            return CritiqueEffect(case=case.model_copy(update={"status": status}))
