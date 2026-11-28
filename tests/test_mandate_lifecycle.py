from datetime import UTC, datetime
from itertools import product
from typing import get_args

import pytest

from plataforma.domain import InvalidTransitionError
from plataforma.evaluation.types import MandateStatus
from plataforma.mandates.lifecycle import (
    NotOwnerError,
    SameEditorError,
    decide,
    transition_mandate,
)
from plataforma.mandates.types import MandateDraft, MandateRecord, MandateTransition, Provenance

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
VALID = {
    ("draft", "submit"): "review",
    ("review", "request_changes"): "draft",
    ("review", "approve"): "approved",
    ("approved", "retire"): "retired",
    ("draft", "discard"): "discarded",
}
EVERY_PAIR = list(product(get_args(MandateStatus), get_args(MandateTransition)))


def record(status: MandateStatus = "review", owners=("ana", "bia"), edited_by="ana"):
    return MandateRecord(
        id="ARQ-030",
        version=1,
        status=status,
        body=MandateDraft(title="t", text="x"),
        owners=list(owners),
        created_by="ana",
        edited_by=edited_by,
        provenance=Provenance(kind="manual", imported_by="ana", imported_at=NOW),
        created_at=NOW,
        updated_at=NOW,
    )


def test_the_table_covers_every_status_and_transition():
    assert len(EVERY_PAIR) == 25


@pytest.mark.parametrize(("current", "event"), EVERY_PAIR)
def test_every_pair_of_the_table(current, event):
    if (current, event) in VALID:
        assert transition_mandate(current, event) == VALID[(current, event)]
    else:
        with pytest.raises(InvalidTransitionError):
            transition_mandate(current, event)


@pytest.mark.parametrize("final", ["retired", "discarded"])
def test_final_statuses_accept_nothing(final):
    for event in get_args(MandateTransition):
        with pytest.raises(InvalidTransitionError):
            transition_mandate(final, event)


def test_owner_who_did_not_edit_approves():
    assert decide(record(), "approve", "bia") == "approved"


def test_last_editor_does_not_approve_even_as_owner():
    with pytest.raises(SameEditorError):
        decide(record(), "approve", "ana")


@pytest.mark.parametrize(
    ("status", "event"),
    [("review", "approve"), ("review", "request_changes"), ("approved", "retire")],
)
def test_non_owner_does_not_decide(status, event):
    with pytest.raises(NotOwnerError):
        decide(record(status), event, "caio")


def test_anyone_submits_a_draft():
    assert decide(record("draft"), "submit", "caio") == "review"


def test_only_owners_and_the_creator_discard_a_draft():
    with pytest.raises(NotOwnerError):
        decide(record("draft", owners=("bia",)), "discard", "caio")
    assert decide(record("draft", owners=("bia",)), "discard", "ana") == "discarded"
    assert decide(record("draft", owners=("bia",)), "discard", "bia") == "discarded"


def test_neither_the_creator_nor_an_editor_approves():
    with pytest.raises(SameEditorError):
        decide(record(edited_by="bia"), "approve", "ana")
    with pytest.raises(SameEditorError):
        decide(record(owners=("ana", "bia", "caio")), "approve", "caio", editors={"caio"})
    assert decide(record(owners=("ana", "bia", "caio")), "approve", "bia", {"caio"}) == "approved"


def test_invalid_transition_comes_before_permission():
    with pytest.raises(InvalidTransitionError):
        decide(record("draft"), "approve", "caio")
