import time
from datetime import UTC, datetime, timedelta

import pytest
from atlassian import READ_WRITE, FakeAtlassian
from builders import as_user, mandate, user_id
from sqlalchemy import update
from test_api_jira import callback, oauth_client, start
from workers import CONFIG, worker_settings

from plataforma.config import ApprovalsConfig
from plataforma.db import make_engine
from plataforma.evaluation.ports import SnapshotOverlay
from plataforma.identity import UserRow
from plataforma.proposals.repository import Proposals
from plataforma.proposals.types import FieldBase, ProposalPayload
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput, ProposalInput, Waiting
from plataforma.runtime import open_worker

pytestmark = pytest.mark.postgres

ANA = as_user("ana")
BIA = as_user("bia")


def evaluate(api, work, key="k1") -> str:
    run_id = api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-431"}, "idempotency_key": key},
        headers=ANA,
    ).json()["run_id"]
    work()
    return run_id


def propose(api, run_id, mandate_id="ARQ-014", key="p1", headers=ANA):
    return api.post(
        f"/api/v1/runs/{run_id}/findings/{mandate_id}/proposals",
        json={"idempotency_key": key},
        headers=headers,
    )


def proposal_of(api, proposal_run_id, headers=ANA) -> dict:
    run = api.get(f"/api/v1/runs/{proposal_run_id}", headers=ANA).json()
    return api.get(f"/api/v1/proposals/{run['proposal_id']}", headers=headers).json()


def decide(api, proposal, action, body, headers=ANA):
    return api.post(f"/api/v1/proposals/{proposal['id']}/{action}", json=body, headers=headers)


def approve(api, proposal, headers=ANA, payload_hash=None):
    body = {"payload_hash": payload_hash or proposal["payload_hash"]}
    return decide(api, proposal, "approve", body, headers)


def test_propose_see_the_diff_approve_and_find_the_new_field_in_the_snapshot(
    api, work, overlay_dir
):
    source = evaluate(api, work)
    first = propose(api, source)
    again = propose(api, source)
    assert (first.status_code, first.json()["status"]) == (202, "queued")
    assert (again.status_code, again.json()) == (200, first.json())
    work()

    run_id = first.json()["run_id"]
    run = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    assert (run["status"], run["issue_key"], run["evaluation"]) == ("waiting", "PSR-431", None)
    proposal = proposal_of(api, run_id)
    value = proposal["payload"]["value"]
    assert proposal["status"] == "pending"
    assert proposal["payload"] | {"value": None} == {
        "issue_key": "PSR-431",
        "field_id": "description",
        "logical_field": "description",
        "value": None,
        "cloud_id": None,
    }
    assert proposal["base_text"] == "Precisamos migrar o banco."
    assert value.startswith("Precisamos migrar o banco.\n\nAjuste para ARQ-014")
    assert (proposal["field_name"], proposal["mandate"]["id"]) == ("description", "ARQ-014")
    assert [event["kind"] for event in proposal["events"]] == ["pending"]
    assert len(proposal["payload_hash"]) == 64

    approved = approve(api, proposal)
    assert (approved.status_code, approved.json()["status"]) == (200, "approved")
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "queued"
    work()

    applied = proposal_of(api, run_id)
    assert (applied["status"], applied["error_code"]) == ("applied", None)
    assert [event["kind"] for event in applied["events"]] == [
        "pending",
        "approved",
        "writing",
        "applied",
    ]
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "succeeded"
    assert SnapshotOverlay(overlay_dir).fields("PSR-431") == {"description": value}

    rerun = evaluate(api, work, key="k2")
    after = api.get(f"/api/v1/runs/{rerun}", headers=ANA).json()
    assert after["snapshot"]["fields"]["description"] == value
    verdicts = {f["mandate_id"]: f["status"] for f in after["evaluation"]["findings"]}
    assert verdicts == {"ARQ-014": "pass", "ARQ-021": "fail"}
    refused = propose(api, rerun, key="p2")
    assert (refused.status_code, refused.json()["code"]) == (409, "domain_rule")


def test_a_base_changed_by_hand_in_the_overlay_makes_the_proposal_stale(api, work, overlay_dir):
    run_id = propose(api, evaluate(api, work), mandate_id="ARQ-021").json()["run_id"]
    work()
    proposal = proposal_of(api, run_id)
    assert (proposal["payload"]["logical_field"], proposal["base_text"]) == (
        "acceptance_criteria",
        None,
    )
    SnapshotOverlay(overlay_dir).write("PSR-431", "acceptance_criteria", "- escrito à mão")

    approve(api, proposal)
    work()

    assert proposal_of(api, run_id)["status"] == "stale"
    assert SnapshotOverlay(overlay_dir).fields("PSR-431") == {
        "acceptance_criteria": "- escrito à mão"
    }


def test_a_finding_keeps_one_live_proposal_and_the_evaluation_points_to_it(api, work):
    """Recarregar a avaliação e pedir de novo (chave nova) devolve a proposta em andamento;
    depois que ela termina, o achado aceita outra."""
    source = evaluate(api, work)
    first = propose(api, source, key="p1").json()
    reloaded = propose(api, source, key="p2")
    work()
    waiting = propose(api, source, key="p3")
    other = propose(api, source, mandate_id="ARQ-021", key="p4").json()

    assert (reloaded.status_code, reloaded.json()) == (200, first)
    assert (waiting.status_code, waiting.json()["run_id"]) == (200, first["run_id"])
    proposal = proposal_of(api, first["run_id"])
    assert api.get(f"/api/v1/runs/{source}", headers=ANA).json()["proposals"] == [
        {
            "run_id": first["run_id"],
            "mandate_id": "ARQ-014",
            "run_status": "waiting",
            "proposal_id": proposal["id"],
            "status": "pending",
        },
        {
            "run_id": other["run_id"],
            "mandate_id": "ARQ-021",
            "run_status": "queued",
            "proposal_id": None,
            "status": None,
        },
    ]

    decide(api, proposal, "reject", {"note": "não serve"})
    again = propose(api, source, key="p5")

    assert again.status_code == 202
    assert again.json()["run_id"] not in (first["run_id"], other["run_id"])
    listed = api.get(f"/api/v1/runs/{source}", headers=ANA).json()["proposals"]
    assert [(item["mandate_id"], item["status"]) for item in listed] == [
        ("ARQ-014", "rejected"),
        ("ARQ-021", None),
        ("ARQ-014", None),
    ]


def test_runs_say_their_kind_and_a_proposal_says_where_it_came_from(api, work):
    source = evaluate(api, work)
    run_id = propose(api, source).json()["run_id"]

    listed = api.get("/api/v1/runs", headers=ANA).json()["items"]
    proposal = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    evaluation = api.get(f"/api/v1/runs/{source}", headers=ANA).json()

    assert [(r["id"], r["kind"], r["source_run_id"], r["mandate_id"]) for r in listed] == [
        (run_id, "proposal", source, "ARQ-014"),
        (source, "agent_run", None, None),
    ]
    assert (proposal["kind"], proposal["source_run_id"], proposal["mandate_id"]) == (
        "proposal",
        source,
        "ARQ-014",
    )
    assert (evaluation["kind"], evaluation["source_run_id"]) == ("agent_run", None)


@pytest.fixture
def pending(api, work):
    run_id = propose(api, evaluate(api, work)).json()["run_id"]
    work()
    return run_id, proposal_of(api, run_id)


def test_approve_with_a_hash_other_than_the_shown_one_is_refused(api, pending):
    run_id, proposal = pending

    other = approve(api, proposal, payload_hash="0" * 64)
    malformed = approve(api, proposal, payload_hash="abc")

    assert (other.status_code, other.json()["code"]) == (409, "payload_mismatch")
    assert (malformed.status_code, malformed.json()["code"]) == (422, "validation_error")
    assert proposal_of(api, run_id)["status"] == "pending"
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "waiting"


def test_reject_needs_a_note_and_cancels_the_run(api, pending):
    run_id, proposal = pending

    blank = decide(api, proposal, "reject", {"note": "   "})
    rejected = decide(api, proposal, "reject", {"note": "inventa um prazo"}, BIA)
    late = approve(api, proposal)

    assert (blank.status_code, blank.json()["code"]) == (422, "validation_error")
    assert rejected.status_code == 200
    assert (rejected.json()["status"], rejected.json()["decision_note"]) == (
        "rejected",
        "inventa um prazo",
    )
    assert (late.status_code, late.json()["code"]) == (409, "invalid_transition")
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "cancelled"


def test_another_person_who_reads_the_issue_can_decide_and_sees_it_listed(api, pending):
    _, proposal = pending
    assert api.get("/api/v1/proposals", headers=BIA).json() == {"items": [], "next_cursor": None}

    approved = approve(api, proposal, BIA).json()

    bia = api.get("/api/v1/me", headers=BIA).json()
    assert approved["decided_by"]["id"] == bia["id"] != approved["requested_by"]["id"]
    for headers in (ANA, BIA):
        listed = api.get("/api/v1/proposals?status=approved", headers=headers).json()
        assert [item["id"] for item in listed["items"]] == [proposal["id"]]
    assert api.get("/api/v1/proposals?status=pending", headers=ANA).json()["items"] == []


def test_people_on_the_proposal_come_with_the_name_in_the_users_table(api, pending, db_url):
    _, proposal = pending
    approve(api, proposal, BIA)
    engine = make_engine(db_url)
    with engine.begin() as connection:
        connection.execute(
            update(UserRow).where(UserRow.subject == "bia").values(display_name="Bia Lima")
        )
    engine.dispose()

    detail = api.get(f"/api/v1/proposals/{proposal['id']}", headers=ANA).json()
    listed = api.get("/api/v1/proposals", headers=ANA).json()["items"][0]

    ana = api.get("/api/v1/me", headers=ANA).json()
    named = lambda person: person and (person["id"], person["display_name"])  # noqa: E731
    assert named(detail["requested_by"]) == named(listed["requested_by"]) == (ana["id"], "ana")
    assert named(detail["decided_by"]) == named(listed["decided_by"])
    assert detail["decided_by"]["display_name"] == "Bia Lima"
    assert [(e["kind"], named(e["actor"])) for e in detail["events"]] == [
        ("pending", (ana["id"], "ana")),
        ("approved", (detail["decided_by"]["id"], "Bia Lima")),
    ]


def test_a_waiting_run_is_ended_by_the_proposal_not_by_cancel_or_feedback(api, pending):
    run_id, _ = pending

    cancel = api.post(f"/api/v1/runs/{run_id}/cancel", headers=ANA)
    feedback = api.post(
        f"/api/v1/runs/{run_id}/findings/ARQ-014/feedback", json={"agree": True}, headers=ANA
    )
    nested = propose(api, run_id, key="p9")

    assert (cancel.status_code, cancel.json()["code"]) == (409, "domain_rule")
    assert (feedback.status_code, feedback.json()["code"]) == (404, "not_found")
    assert (nested.status_code, nested.json()["code"]) == (404, "not_found")


def test_an_approved_proposal_cannot_be_cancelled_through_its_run(api, work, pending):
    run_id, proposal = pending
    assert approve(api, proposal).status_code == 200
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "queued"

    cancel = api.post(f"/api/v1/runs/{run_id}/cancel", headers=ANA)
    work()

    assert (cancel.status_code, cancel.json()["code"]) == (409, "domain_rule")
    assert proposal_of(api, run_id)["status"] == "applied"


def test_only_the_requester_of_a_finished_evaluation_can_ask_for_a_proposal(api, work):
    source = evaluate(api, work)
    queued = api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-431"}, "idempotency_key": "k2"},
        headers=ANA,
    ).json()["run_id"]

    cases = [
        (propose(api, source, headers=BIA), 404, "not_found"),
        (propose(api, source, mandate_id="ARQ-999"), 404, "not_found"),
        (propose(api, queued), 409, "domain_rule"),
        (propose(api, source, key="p1", mandate_id="ARQ-021"), 202, None),
        (propose(api, source, key="p1"), 409, "idempotency_conflict"),
    ]
    for response, status, code in cases:
        assert response.status_code == status, response.text
        assert response.json().get("code") == code


def test_approval_after_expiry_is_refused_and_the_proposal_expires(api, db_url, overlay_dir):
    config = CONFIG.model_copy(update={"approvals": ApprovalsConfig(ttl_hours=0.5 / 3600)})
    settings = worker_settings(db_url, snapshot_write_dir=overlay_dir)

    def work() -> None:
        with open_worker(settings, config, {}) as worker:
            while worker.run_once():
                pass

    run_id = propose(api, evaluate(api, work)).json()["run_id"]
    work()
    proposal = proposal_of(api, run_id)
    time.sleep(
        max(
            0.0,
            (datetime.fromisoformat(proposal["expires_at"]) - datetime.now(UTC)).total_seconds(),
        )
        + 0.1
    )

    late = approve(api, proposal)

    assert (late.status_code, late.json()["code"]) == (409, "proposal_expired")
    assert proposal_of(api, run_id)["status"] == "expired"
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "cancelled"


# -- OAuth: cada pessoa com o próprio acesso ao Jira -----------------------------------


@pytest.fixture
def atlassian():
    return FakeAtlassian()


@pytest.fixture
def oauth_api(db_url, atlassian):
    with oauth_client(db_url, atlassian) as client:
        yield client


def opened(db_url, issue_key: str) -> str:
    """Proposta pending com o run em waiting, gravada direto no banco, sem worker. A proposta
    aberta pelo worker no modo OAuth está em test_jira_writing."""
    engine = make_engine(db_url)
    now = lambda: datetime.now(UTC)  # noqa: E731
    queue = RunQueue(engine, clock=now, lease=timedelta(seconds=30), max_attempts=3)
    book = Proposals(engine, queue, clock=now, ttl=timedelta(hours=24))
    ana = user_id(engine, "ana")
    source, _ = queue.enqueue(
        ana, AgentRunInput(agent_id="solution_architect", issue_key=issue_key), f"o-{issue_key}"
    )
    queue.cancel(source.id)
    job = ProposalInput(
        agent_id="solution_architect",
        issue_key=issue_key,
        source_run_id=source.id,
        mandate_id="ARQ-014",
    )
    queue.enqueue(ana, job, f"p-{issue_key}")
    claim = queue.claim()
    payload = ProposalPayload(
        issue_key=issue_key, field_id="description", logical_field="description", value="novo"
    )
    base = FieldBase(field_id="description", name="Description", raw=None, kind="rich_text")
    proposal_id = book.open(claim.run, mandate("ARQ-014"), payload, base, "r")
    queue.finish(claim, Waiting(proposal_id=proposal_id, model_alias="m", prompt_version="v"))
    engine.dispose()
    return str(proposal_id)


def connect(api, atlassian, user: str) -> None:
    response = callback(api, start(api, user), user=user, code=atlassian.authorize())
    assert response.status_code == 200, response.text


def grant_write(api, atlassian, user: str) -> None:
    """A pessoa reconecta e, desta vez, concede escrita no site."""
    atlassian.consent(READ_WRITE)
    connect(api, atlassian, user)


def test_who_cannot_read_the_issue_gets_404_on_detail_and_approve(oauth_api, atlassian, db_url):
    hidden = opened(db_url, "PSR-432")
    grant_write(oauth_api, atlassian, "bia")
    body = {"payload_hash": "0" * 64}

    detail = oauth_api.get(f"/api/v1/proposals/{hidden}", headers=BIA)
    approval = oauth_api.post(f"/api/v1/proposals/{hidden}/approve", json=body, headers=BIA)
    rejection = oauth_api.post(
        f"/api/v1/proposals/{hidden}/reject", json={"note": "x"}, headers=BIA
    )

    for response in (detail, approval, rejection):
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_a_connection_without_write_scope_cannot_approve(oauth_api, atlassian, db_url):
    proposal_id = opened(db_url, "PSR-431")
    connect(oauth_api, atlassian, "bia")
    detail = oauth_api.get(f"/api/v1/proposals/{proposal_id}", headers=BIA).json()
    body = {"payload_hash": detail["payload_hash"]}

    refused = oauth_api.post(f"/api/v1/proposals/{proposal_id}/approve", json=body, headers=BIA)
    status = oauth_api.get("/api/v1/jira/connection", headers=BIA).json()
    stranger = oauth_api.get(f"/api/v1/proposals/{proposal_id}", headers=as_user("carla"))

    assert (refused.status_code, refused.json()["code"]) == (409, "jira_write_scope_missing")
    assert (status["status"], status["can_write"]) == ("connected", False)
    assert (stranger.status_code, stranger.json()["code"]) == (409, "jira_not_connected")
    assert oauth_api.get(f"/api/v1/proposals/{proposal_id}", headers=BIA).json()["status"] == (
        "pending"
    )

    grant_write(oauth_api, atlassian, "bia")
    approved = oauth_api.post(f"/api/v1/proposals/{proposal_id}/approve", json=body, headers=BIA)

    assert oauth_api.get("/api/v1/jira/connection", headers=BIA).json()["can_write"] is True
    assert (approved.status_code, approved.json()["status"]) == (200, "approved")
