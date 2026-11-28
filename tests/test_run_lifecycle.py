import pytest

from plataforma.domain import DomainError
from plataforma.runs.lifecycle import RUN_TRANSITIONS, on_lease_expired, transition_run
from plataforma.runs.types import AgentRunInput, SuiteEvalInput, request_hash


@pytest.mark.parametrize(("current", "event"), list(RUN_TRANSITIONS))
def test_valid_transitions(current, event):
    assert transition_run(current, event) == RUN_TRANSITIONS[(current, event)]


@pytest.mark.parametrize(
    ("current", "event"),
    [
        ("queued", "succeed"),
        ("running", "claim"),
        ("running", "cancel"),
        ("succeeded", "requeue"),
        ("failed", "claim"),
        ("cancelled", "claim"),
        ("queued", "wait"),
        ("queued", "resume"),
        ("waiting", "claim"),
        ("waiting", "succeed"),
        ("waiting", "requeue"),
    ],
)
def test_invalid_transitions_are_domain_errors(current, event):
    with pytest.raises(DomainError, match=f"execução em {current} não aceita {event}"):
        transition_run(current, event)


def test_expired_lease_requeues_until_the_last_attempt():
    assert on_lease_expired(attempts=1, max_attempts=3) == "requeue"
    assert on_lease_expired(attempts=2, max_attempts=3) == "requeue"
    assert on_lease_expired(attempts=3, max_attempts=3) == "give_up"


def test_request_hash_depends_only_on_the_request():
    job = AgentRunInput(agent_id="solution_architect", issue_key="PSR-431")

    assert request_hash(job) == request_hash(job.model_copy())
    assert request_hash(job) != request_hash(job.model_copy(update={"issue_key": "PSR-432"}))
    assert request_hash(job) != request_hash(
        SuiteEvalInput(agent_id="solution_architect", suite_id="PSR-431")
    )


@pytest.mark.parametrize("key", ["psr-431", "PSR-0", "PSR431", "PSR-1 OR 1=1", "-1"])
def test_issue_key_is_validated(key):
    with pytest.raises(ValueError):
        AgentRunInput(agent_id="solution_architect", issue_key=key)
