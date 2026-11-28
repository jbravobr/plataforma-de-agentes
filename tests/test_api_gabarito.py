import pytest
from builders import as_user

pytestmark = pytest.mark.postgres

ANA, BIA = as_user("ana"), as_user("bia")
SUITE = {
    "id": "sa",
    "name": "Arquiteto",
    "agent_id": "solution_architect",
    "owners": ["ana"],
    "mandate_ids": ["ARQ-014", "ARQ-021"],
    "thresholds": {
        "max_false_fail_rate": 0.5,
        "max_false_pass_rate": 0.5,
        "max_inconclusive_rate": 0.5,
        "min_cases": 1,
    },
}
SNAPSHOT = {
    "issue_key": "PSR-501",
    "project": "PSR",
    "issue_type": "Story",
    "fields": {
        "description": "Migrar porque o suporte acaba.",
        "acceptance_criteria": "p95 < 300 ms",
    },
    "fetched_at": "2026-11-27T12:00:00Z",
}


@pytest.fixture
def suite(api):
    assert api.post("/api/v1/suites", json=SUITE, headers=ANA).status_code == 201
    return SUITE["id"]


def add_case(api, suite_id, headers=BIA, tags=("borda",)):
    body = {"snapshot": SNAPSHOT, "tags": list(tags)}
    response = api.post(f"/api/v1/suites/{suite_id}/cases", json=body, headers=headers)
    assert response.status_code == 201, response.json()
    return response.json()


def test_actor_comes_from_the_token_never_from_the_body(api, suite):
    case = add_case(api, suite)
    forged = api.post(
        f"/api/v1/cases/{case['id']}/labels",
        json={"mandate_id": "ARQ-014", "verdict": "pass", "rationale": "x", "author": "ana"},
        headers=BIA,
    )
    label = api.post(
        f"/api/v1/cases/{case['id']}/labels",
        json={"mandate_id": "ARQ-014", "verdict": "pass", "rationale": "tem motivo"},
        headers=BIA,
    )
    critique = {"target": "case", "target_id": case["id"], "kind": "other", "body": "b"}
    forged_critique = api.post("/api/v1/critiques", json={**critique, "author": "x"}, headers=BIA)

    assert case["created_by"] == "bia"
    assert (forged.status_code, forged.json()["code"]) == (422, "validation_error")
    assert "author" in forged.json()["message"]
    assert (label.status_code, label.json()["author"]) == (201, "bia")
    assert forged_critique.status_code == 422


def test_only_owners_configure_and_decide(api, suite):
    case = add_case(api, suite)
    not_owner = api.post("/api/v1/suites", json={**SUITE, "id": "outra"}, headers=BIA)
    patch_by_bia = api.patch(f"/api/v1/suites/{suite}", json={"name": "x"}, headers=BIA)
    accept_by_bia = api.post(f"/api/v1/cases/{case['id']}/accept", headers=BIA)
    accept_by_ana = api.post(f"/api/v1/cases/{case['id']}/accept", headers=ANA)

    assert (not_owner.status_code, not_owner.json()["code"]) == (403, "permission_denied")
    assert patch_by_bia.status_code == 403
    assert accept_by_bia.status_code == 403
    assert accept_by_ana.json()["status"] == "accepted"
    again = api.post(f"/api/v1/cases/{case['id']}/accept", headers=ANA)
    assert (again.status_code, again.json()["code"]) == (409, "domain_rule")


def test_patch_changes_only_what_was_sent(api, suite):
    response = api.patch(
        f"/api/v1/suites/{suite}",
        json={"status": "active", "thresholds": {"min_cases": 3}, "description": None},
        headers=ANA,
    )

    body = response.json()
    assert (body["status"], body["name"], body["thresholds"]["min_cases"]) == (
        "active",
        "Arquiteto",
        3,
    )
    assert body["thresholds"]["max_false_fail_rate"] == 0.5
    detail = api.get(f"/api/v1/suites/{suite}", headers=BIA).json()
    assert detail["suite"]["status"] == "active"
    archived = api.post(f"/api/v1/suites/{suite}/archive", headers=ANA).json()
    assert archived["status"] == "archived"


def test_cases_filter_and_paginate(api, suite):
    ids = [add_case(api, suite, tags=[tag])["id"] for tag in ("a", "b", "a")]
    api.post(f"/api/v1/cases/{ids[0]}/accept", headers=ANA)

    first = api.get(f"/api/v1/suites/{suite}/cases?limit=2", headers=BIA).json()
    rest = api.get(
        f"/api/v1/suites/{suite}/cases?limit=2&cursor={first['next_cursor']}", headers=BIA
    ).json()
    tagged = api.get(f"/api/v1/suites/{suite}/cases?tag=a&status=proposed", headers=BIA).json()

    assert [item["id"] for item in first["items"] + rest["items"]] == sorted(ids)
    assert rest["next_cursor"] is None
    assert [item["id"] for item in tagged["items"]] == [ids[2]]
    assert tagged["items"][0]["issue_key"] == "PSR-501"
    counts = api.get(f"/api/v1/suites/{suite}", headers=BIA).json()["case_counts"]
    assert counts == {"accepted": 1, "proposed": 2}


def test_labels_history_and_consensus(api, suite):
    case_id = add_case(api, suite)["id"]
    for user, verdict in ((BIA, "fail"), (BIA, "pass"), (ANA, "fail")):
        api.post(
            f"/api/v1/cases/{case_id}/labels",
            json={"mandate_id": "ARQ-014", "verdict": verdict, "rationale": "r"},
            headers=user,
        )

    detail = api.get(f"/api/v1/cases/{case_id}", headers=BIA).json()
    consensus = api.get(f"/api/v1/cases/{case_id}/consensus", headers=BIA).json()

    assert [label["verdict"] for label in detail["labels"]] == ["fail", "pass", "fail"]
    assert consensus == {
        "case_id": case_id,
        "mandates": {
            "ARQ-014": {"kind": "disputed", "votes": {"bia": "pass", "ana": "fail"}},
            "ARQ-021": {"kind": "unlabeled"},
        },
    }


def test_critique_lifecycle(api, suite):
    case_id = add_case(api, suite)["id"]
    critique = api.post(
        "/api/v1/critiques",
        json={"target": "case", "target_id": case_id, "kind": "case_irrelevant", "body": "fora"},
        headers=BIA,
    ).json()

    by_bia = api.post(
        f"/api/v1/critiques/{critique['id']}/resolve",
        json={"accept": False, "note": "n"},
        headers=BIA,
    )
    by_ana = api.post(
        f"/api/v1/critiques/{critique['id']}/resolve",
        json={"accept": False, "note": "é relevante"},
        headers=ANA,
    ).json()
    open_ones = api.get(f"/api/v1/suites/{suite}/critiques?status=open", headers=BIA).json()

    assert (critique["author"], critique["status"]) == ("bia", "open")
    assert by_bia.status_code == 403
    assert (by_ana["status"], by_ana["resolved_by"]) == ("rejected", "ana")
    assert open_ones == []


def test_critique_shows_the_case_of_its_target(api, suite):
    case_id = add_case(api, suite)["id"]
    label = api.post(
        f"/api/v1/cases/{case_id}/labels",
        json={"mandate_id": "ARQ-014", "verdict": "pass", "rationale": "r"},
        headers=BIA,
    ).json()
    targets = {
        "label": (label["id"], "label_wrong", case_id),
        "case": (case_id, "case_irrelevant", case_id),
        "suite": (suite, "threshold_wrong", None),
        "mandate": ("ARQ-014", "mandate_ambiguous", None),
    }
    opened = {
        target: api.post(
            "/api/v1/critiques",
            json={
                "target": target,
                "target_id": target_id,
                "kind": kind,
                "body": "b",
                "suite_id": suite,
            },
            headers=BIA,
        ).json()
        for target, (target_id, kind, _) in targets.items()
    }

    listed = api.get(f"/api/v1/suites/{suite}/critiques", headers=ANA).json()
    one = api.get(f"/api/v1/critiques/{opened['label']['id']}", headers=ANA)
    resolved = api.post(
        f"/api/v1/critiques/{opened['label']['id']}/resolve",
        json={"accept": False, "note": "n"},
        headers=ANA,
    ).json()
    missing = api.get("/api/v1/critiques/nao-existe", headers=ANA)

    expected = {target: case for target, (_, _, case) in targets.items()}
    assert {target: critique["case_id"] for target, critique in opened.items()} == expected
    assert {critique["target"]: critique["case_id"] for critique in listed} == expected
    assert (one.status_code, one.json()) == (200, opened["label"])
    assert resolved["case_id"] == case_id
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")


def test_eval_run_goes_through_the_queue(api, work, suite):
    case_id = add_case(api, suite)["id"]
    api.post(f"/api/v1/cases/{case_id}/accept", headers=ANA)
    for mandate, verdict in (("ARQ-014", "pass"), ("ARQ-021", "pass")):
        api.post(
            f"/api/v1/cases/{case_id}/labels",
            json={"mandate_id": mandate, "verdict": verdict, "rationale": "r"},
            headers=ANA,
        )
    draft = api.post(f"/api/v1/suites/{suite}/eval-runs", json={}, headers=BIA)
    api.patch(f"/api/v1/suites/{suite}", json={"status": "active"}, headers=ANA)

    queued = api.post(f"/api/v1/suites/{suite}/eval-runs", json={}, headers=BIA)
    work()
    run_id = queued.json()["run_id"]
    detail = api.get(f"/api/v1/eval-runs/{run_id}", headers=ANA).json()
    listed = api.get(f"/api/v1/suites/{suite}/eval-runs", headers=ANA).json()

    assert (draft.status_code, draft.json()["code"]) == (409, "domain_rule")
    assert queued.status_code == 202
    assert (detail["status"], detail["gate_passed"], detail["cases_scored"]) == (
        "succeeded",
        True,
        1,
    )
    assert detail["report"]["id"] == run_id
    assert (detail["pending"], detail["errors"]) == ([], [])
    assert [(item["id"], item["gate_passed"]) for item in listed] == [(run_id, True)]
    hidden = api.get(f"/api/v1/runs/{run_id}", headers=BIA)
    assert hidden.status_code == 404


def test_agreement_and_mandates(api, suite):
    agreement = api.get(f"/api/v1/suites/{suite}/agreement", headers=BIA).json()
    mandates = api.get("/api/v1/mandates?agent=solution_architect", headers=BIA).json()

    assert agreement["suite_id"] == suite
    assert [item["id"] for item in mandates] == ["ARQ-014", "ARQ-021"]


def test_health_needs_no_login_and_reports_integrations(api):
    assert api.get("/api/v1/health/live").json() == {"status": "ok"}
    assert api.get("/api/v1/health/ready").json() == {
        "status": "ready",
        "database": "ok",
        "integrations": {
            "evaluator": "fake",
            "llm": "not_configured",
            "jira_access": "snapshot",
            "jira": "configured",
            "budget": "provisional",
        },
    }


def test_unknown_route_and_missing_login_use_the_error_envelope(api):
    missing = api.get("/api/v1/nada", headers=ANA)
    anonymous = api.get("/api/v1/suites")

    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert missing.json()["request_id"] == missing.headers["X-Request-ID"]
    assert (anonymous.status_code, anonymous.json()["code"]) == (401, "unauthenticated")


def test_body_that_is_not_utf8_is_a_bad_request(api, suite):
    response = api.post(
        "/api/v1/critiques",
        content='{"body": "motivação"}'.encode("cp1252"),
        headers={**BIA, "Content-Type": "application/json"},
    )

    assert (response.status_code, response.json()["code"]) == (400, "bad_request")
