from datetime import UTC, datetime

import pytest
from builders import snapshot

from plataforma.domain import DomainError
from plataforma.gabarito.lifecycle import (
    accept_effect,
    check_critique_target,
    imported_case_status,
    transition_case,
    transition_critique,
    transition_suite,
)
from plataforma.gabarito.types import Case, CaseSource, Critique, Label

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("current", "target"),
    [("draft", "active"), ("active", "archived"), ("draft", "archived"), ("active", "active")],
)
def test_suite_valid_transitions(current, target):
    assert transition_suite(current, target) == target


@pytest.mark.parametrize(("current", "target"), [("archived", "active"), ("active", "draft")])
def test_suite_invalid_transitions(current, target):
    with pytest.raises(DomainError):
        transition_suite(current, target)


@pytest.mark.parametrize(
    ("current", "event", "expected"),
    [
        ("proposed", "accept", "accepted"),
        ("proposed", "reject", "rejected"),
        ("accepted", "retire", "retired"),
        ("accepted", "reopen", "proposed"),
    ],
)
def test_case_valid_transitions(current, event, expected):
    assert transition_case(current, event) == expected


@pytest.mark.parametrize(
    ("current", "event"),
    [
        ("proposed", "retire"),
        ("accepted", "accept"),
        ("accepted", "reject"),
        ("rejected", "accept"),
        ("retired", "reopen"),
        ("retired", "accept"),
    ],
)
def test_case_invalid_transitions(current, event):
    with pytest.raises(DomainError):
        transition_case(current, event)


def test_critique_transitions():
    assert transition_critique("open", True) == "accepted"
    assert transition_critique("open", False) == "rejected"
    with pytest.raises(DomainError, match="já resolvida"):
        transition_critique("accepted", False)


@pytest.mark.parametrize(
    ("kind", "target", "proposed"),
    [
        ("label_wrong", "label", "fail"),
        ("label_wrong", "case", None),
        ("case_irrelevant", "case", None),
        ("snapshot_insufficient", "label", None),
        ("mandate_ambiguous", "mandate", None),
        ("threshold_wrong", "suite", None),
    ],
)
def test_critique_targets_allowed(kind, target, proposed):
    check_critique_target(kind, target, proposed)


@pytest.mark.parametrize(
    ("kind", "target", "proposed"),
    [
        ("label_wrong", "case", "fail"),
        ("case_irrelevant", "suite", None),
        ("snapshot_insufficient", "mandate", None),
        ("other", "case", "pass"),
    ],
)
def test_critique_targets_refused(kind, target, proposed):
    with pytest.raises(DomainError):
        check_critique_target(kind, target, proposed)


def critique(kind, target="label", proposed=None):
    return Critique(
        id="cr1",
        suite_id="s",
        target=target,
        target_id="l1",
        kind=kind,
        body="b",
        proposed_verdict=proposed,
        author="bia",
        created_at=NOW,
    )


LABEL = Label(
    id="l1",
    case_id="c1",
    mandate_id="ARQ-014",
    mandate_version=3,
    verdict="fail",
    rationale="r",
    author="seed",
    created_at=NOW,
)


def case(status):
    return Case(
        id="c1",
        suite_id="s",
        snapshot=snapshot(description="x"),
        source=CaseSource(kind="manual"),
        status=status,
        created_by="ana",
        created_at=NOW,
    )


def effect(item, case_status="accepted"):
    return accept_effect(
        item,
        label=LABEL,
        case=case(case_status),
        resolver="ana",
        note="ok",
        now=NOW,
        new_label_id="l2",
    )


def test_label_wrong_with_verdict_creates_superseding_label_by_resolver():
    result = effect(critique("label_wrong", proposed="pass"))

    assert result.case is None
    assert result.new_label.model_dump(include={"id", "verdict", "author", "supersedes"}) == {
        "id": "l2",
        "verdict": "pass",
        "author": "ana",
        "supersedes": "l1",
    }
    assert (result.new_label.case_id, result.new_label.mandate_id) == ("c1", "ARQ-014")


def test_case_irrelevant_retires_and_snapshot_insufficient_reopens():
    assert effect(critique("case_irrelevant")).case.status == "retired"
    assert effect(critique("snapshot_insufficient")).case.status == "proposed"


@pytest.mark.parametrize("kind", ["mandate_ambiguous", "threshold_wrong", "other", "label_wrong"])
def test_record_only_effects(kind):
    assert effect(critique(kind)).model_dump() == {"new_label": None, "case": None}


def test_effect_on_case_in_wrong_state_is_domain_error():
    with pytest.raises(DomainError):
        effect(critique("case_irrelevant"), case_status="proposed")


def test_open_critique_cannot_carry_resolution():
    with pytest.raises(ValueError):
        Critique(**{**critique("other").model_dump(), "resolution_note": "x"})


@pytest.mark.parametrize("status", ["proposed", "accepted", "retired", "rejected"])
def test_imported_case_keeps_file_status_only_for_owner(status):
    assert imported_case_status(status, by_owner=True) == status
    assert imported_case_status(status, by_owner=False) == "proposed"
