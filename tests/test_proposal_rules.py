from datetime import UTC, datetime, timedelta
from itertools import product
from typing import get_args
from uuid import uuid4

import pytest
from builders import mandate

from plataforma.domain import DomainError
from plataforma.evaluation.types import Evaluation, Finding
from plataforma.gabarito.service import NotFoundError
from plataforma.proposals.lifecycle import (
    FINAL,
    PROPOSAL_TRANSITIONS,
    InvalidTransitionError,
    transition_proposal,
)
from plataforma.proposals.rules import (
    DraftRefusedError,
    check_draft,
    failed_finding,
    next_write_step,
    raw_hash,
    same_text,
)
from plataforma.proposals.types import (
    Draft,
    FieldBase,
    FieldProposal,
    ProposalPayload,
    ProposalStatus,
    ProposalTransition,
)
from plataforma.runs.types import AgentRunInput, Run, SuiteEvalInput

EVERY_PAIR = list(product(get_args(ProposalStatus), get_args(ProposalTransition)))
NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
ARQ_014 = mandate("ARQ-014", fields=("description",))
BASE = {
    "description": FieldBase(
        field_id="description", name="Description", raw="Migrar o banco.", kind="plain_text"
    )
}


@pytest.mark.parametrize(("current", "event"), EVERY_PAIR)
def test_every_pair_of_the_table_is_either_a_transition_or_refused(current, event):
    if (current, event) in PROPOSAL_TRANSITIONS:
        assert transition_proposal(current, event) == PROPOSAL_TRANSITIONS[(current, event)]
    else:
        with pytest.raises(InvalidTransitionError, match=f"proposta em {current} não aceita"):
            transition_proposal(current, event)


def test_the_table_has_the_eleven_transitions_of_the_design_and_finals_are_dead_ends():
    assert len(PROPOSAL_TRANSITIONS) == 11
    assert PROPOSAL_TRANSITIONS[("pending", "fail")] == "failed"
    assert PROPOSAL_TRANSITIONS[("approved", "fail")] == "failed"
    assert {"applied", "rejected", "expired", "stale", "failed"} == FINAL
    assert not {current for current, _ in PROPOSAL_TRANSITIONS} & FINAL


def payload(**changes) -> ProposalPayload:
    values = {
        "issue_key": "PSR-431",
        "field_id": "description",
        "logical_field": "description",
        "value": "Migrar o banco porque o atual sai de suporte.",
    }
    return ProposalPayload(**{**values, **changes})


@pytest.mark.parametrize(
    "change",
    [
        {"issue_key": "PSR-432"},
        {"field_id": "customfield_1"},
        {"logical_field": "summary"},
        {"value": "outro texto"},
    ],
)
def test_payload_hash_covers_each_of_the_four_values(change):
    assert payload().payload_hash() != payload(**change).payload_hash()
    assert payload().payload_hash() == payload().model_copy().payload_hash()


def test_same_text_collapses_whitespace_but_keeps_case_and_accents():
    assert same_text("a  b\n\nc ", " a b c")
    assert same_text(None, "  ")
    assert not same_text("Ação", "acao")
    assert not same_text("Banco", "banco")


def draft(field="description", value="Migrar o banco porque sai de suporte.") -> Draft:
    return Draft(logical_field=field, value=value, rationale="explica a motivação")


def test_a_valid_draft_becomes_the_payload_with_the_jira_field_id():
    base = {"description": BASE["description"].model_copy(update={"field_id": "cf_9"})}

    result = check_draft("PSR-431", ARQ_014, base, draft())

    assert result == payload(field_id="cf_9", value="Migrar o banco porque sai de suporte.")


@pytest.mark.parametrize(
    ("proposed", "base", "reason"),
    [
        (draft(field="summary"), {**BASE, "summary": BASE["description"]}, "field_not_allowed"),
        (draft(), {}, "field_not_mapped"),
        (
            draft(),
            {"description": BASE["description"].model_copy(update={"kind": "unsupported"})},
            "field_not_writable",
        ),
        (draft(value="x" * 32_001), BASE, "value_too_long"),
        (draft(value=" Migrar  o\nbanco. "), BASE, "value_unchanged"),
    ],
)
def test_the_server_refuses_drafts_outside_the_rules(proposed, base, reason):
    with pytest.raises(DraftRefusedError) as refused:
        check_draft("PSR-431", ARQ_014, base, proposed)

    assert refused.value.reason == reason


def test_a_field_the_requester_cannot_edit_is_left_for_the_approver():
    base = {"description": BASE["description"].model_copy(update={"kind": None})}

    assert check_draft("PSR-431", ARQ_014, base, draft()).field_id == "description"


def proposal(base_raw="Migrar o banco.", expires_at=NOW + timedelta(hours=1)) -> FieldProposal:
    return FieldProposal(
        id=uuid4(),
        run_id=uuid4(),
        source_run_id=uuid4(),
        mandate_id="ARQ-014",
        mandate_version=3,
        payload=payload(),
        field_name="Description",
        payload_hash=payload().payload_hash(),
        base_hash=raw_hash(base_raw),
        base_text=base_raw,
        rationale="r",
        status="writing",
        error_code=None,
        requested_by=uuid4(),
        decided_by=uuid4(),
        decided_at=NOW,
        decision_note=None,
        approved_payload_hash=payload().payload_hash(),
        created_at=NOW,
        expires_at=expires_at,
        applied_at=None,
    )


ADF_PROPOSED = {
    "type": "doc",
    "version": 1,
    "content": [
        {
            "type": "paragraph",
            "content": [{"type": "text", "text": "Migrar o banco porque o atual sai de suporte."}],
        }
    ],
}


@pytest.mark.parametrize(
    ("current", "now", "step"),
    [
        ("Migrar o banco.", NOW, "put"),
        ("Migrar o banco porque o atual  sai de suporte.\n", NOW, "applied"),
        (ADF_PROPOSED, NOW, "applied"),
        ("Migrar o banco porque o atual sai de suporte.", NOW + timedelta(days=2), "applied"),
        ("Migrar o banco.", NOW + timedelta(hours=1), "expired"),
        ("Alguém mudou a issue.", NOW, "stale"),
        ("Migrar o banco. ", NOW, "stale"),
    ],
)
def test_reconciliation_decides_from_the_current_value(current, now, step):
    assert next_write_step(current, proposal(), now) == step


def source_run(status="succeeded", finding_status="fail", kind="agent_run", owner=None):
    job = (
        AgentRunInput(agent_id="solution_architect", issue_key="PSR-431")
        if kind == "agent_run"
        else SuiteEvalInput(agent_id="solution_architect", suite_id="s")
    )
    reason = "missing_finding" if finding_status == "inconclusive" else None
    finding = Finding(
        mandate_id="ARQ-014", mandate_version=3, status=finding_status, rationale="r", reason=reason
    )
    evaluation = Evaluation(
        issue_key="PSR-431",
        overall=finding_status,
        overall_reason=reason,
        findings=[finding],
        mandates_used=[("ARQ-014", 3)],
        model_alias="m",
        prompt_version="v",
        snapshot_hash="h",
    )
    return Run(
        id=uuid4(),
        thread_id=uuid4(),
        job=job,
        requested_by=owner or REQUESTER,
        idempotency_key="k",
        request_hash="h",
        status=status,
        attempts=1,
        lease_until=None,
        error_code=None,
        evaluation=evaluation if status == "succeeded" else None,
        snapshot=None,
        model_alias=None,
        prompt_version=None,
        usage=None,
        proposal_id=None,
        created_at=NOW,
        started_at=NOW,
        finished_at=NOW,
    )


REQUESTER = uuid4()


def test_the_failed_finding_of_my_finished_evaluation_is_the_one_to_fix():
    assert failed_finding(source_run(), REQUESTER, "ARQ-014").status == "fail"


@pytest.mark.parametrize(
    ("run", "mandate_id", "error"),
    [
        (None, "ARQ-014", NotFoundError),
        (source_run(owner=uuid4()), "ARQ-014", NotFoundError),
        (source_run(kind="suite_eval"), "ARQ-014", NotFoundError),
        (source_run(), "ARQ-999", NotFoundError),
        (source_run(status="running"), "ARQ-014", DomainError),
        (source_run(finding_status="pass"), "ARQ-014", DomainError),
        (source_run(finding_status="inconclusive"), "ARQ-014", DomainError),
    ],
)
def test_only_a_fail_finding_of_my_finished_evaluation_gets_a_proposal(run, mandate_id, error):
    with pytest.raises(error):
        failed_finding(run, REQUESTER, mandate_id)
