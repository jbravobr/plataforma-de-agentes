"""A API dos workflows de agentes: listar, pedir um run e acompanhar os passos no run pai."""

import time

import pytest
from builders import as_user
from workers import worker_settings

from plataforma.db import make_engine
from plataforma.runtime import run_queue

pytestmark = pytest.mark.postgres

ANA, BIA = as_user("ana"), as_user("bia")
NOT_READY = "PSR-711"
"""Issue do snapshot de eval/seed que não passa na DoR."""


def request(api, workflow="issue_completa", key="k1", headers=ANA, **given):
    body = {"input": {"issue_key": NOT_READY, **given}, "idempotency_key": key}
    return api.post(f"/api/v1/workflows/{workflow}/runs", json=body, headers=headers)


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/api/v1/workflows"), ("post", "/api/v1/workflows/issue_completa/runs")],
)
def test_the_workflow_routes_need_a_signed_in_user(api, method, path):
    body = {"input": {"issue_key": NOT_READY}, "idempotency_key": "k"}
    response = getattr(api, method)(path, **({"json": body} if method == "post" else {}))

    assert response.status_code == 401


def test_the_list_shows_each_step_with_its_condition(api):
    [workflow] = api.get("/api/v1/workflows", headers=ANA).json()

    assert (workflow["id"], workflow["version"], workflow["input"]) == (
        "issue_completa",
        "1.0.0",
        "issue",
    )
    assert [(s["id"], s["agent_id"], s["when"], s["on_fail"]) for s in workflow["steps"]] == [
        ("dor", "definition_of_ready", "always", "stop"),
        ("arquitetura", "solution_architect", "step.dor.overall in [pass]", "stop"),
        ("adr", "adr_writer", "always", "stop"),
        ("diagramas", "architecture_diagrams", "always", "continue"),
        ("dr", "dr_planner", "always", "stop"),
    ]
    assert workflow["steps"][3]["options"] == {"diagram_kinds": ["c4_context", "c4_container"]}
    assert workflow["steps"][4]["inputs"] == ["adr", "diagramas"]


def test_the_parent_run_shows_every_step_and_why_it_did_not_run(api, work):
    created = request(api)
    assert created.status_code == 202, created.text
    run_id = created.json()["run_id"]
    queued = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    assert {step["status"] for step in queued["steps"]} == {"pending"}

    work()

    run = api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()
    assert (run["kind"], run["status"], run["workflow_id"], run["agent_id"]) == (
        "workflow",
        "succeeded",
        "issue_completa",
        None,
    )
    steps = {step["id"]: step for step in run["steps"]}
    assert [(s["id"], s["status"]) for s in run["steps"]] == [
        ("dor", "succeeded"),
        ("arquitetura", "skipped"),
        ("adr", "not_run"),
        ("diagramas", "not_run"),
        ("dr", "not_run"),
    ]
    assert steps["dor"]["overall"] == "fail"
    assert steps["arquitetura"]["reason"] == "step.dor.overall in [pass]: overall de dor é fail"
    assert steps["adr"]["reason"] == "o workflow parou no passo arquitetura"
    child = api.get(f"/api/v1/runs/{steps['dor']['run_id']}", headers=ANA).json()
    assert (child["kind"], child["agent_id"], child["parent_run_id"], child["step_id"]) == (
        "agent_run",
        "definition_of_ready",
        run_id,
        "dor",
    )
    assert child["evaluation"]["overall"] == "fail"
    listed = api.get("/api/v1/runs", headers=ANA).json()["items"]
    assert {item["id"] for item in listed} == {run_id, child["id"]}
    assert api.get(f"/api/v1/runs/{run_id}", headers=BIA).status_code == 404


def test_a_repeated_request_is_the_same_run_and_a_different_one_conflicts(api):
    first = request(api)
    again = request(api)
    other = request(api, options_by_step={"diagramas": {"diagram_kinds": ["workflow"]}})

    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["run_id"] == first.json()["run_id"]
    assert other.status_code == 409
    assert other.json()["code"] == "idempotency_conflict"


@pytest.mark.parametrize(
    ("workflow", "given", "status", "message"),
    [
        ("nao_existe", {}, 404, "workflow nao_existe não encontrado"),
        ("issue_completa", {"options_by_step": {"xpto": {}}}, 422, "não tem o passo xpto"),
        (
            "issue_completa",
            {"options_by_step": {"adr": {"formato": "curto"}}},
            422,
            "Extra inputs are not permitted",
        ),
        (
            "issue_completa",
            {"options_by_step": {"diagramas": {"diagram_kinds": ["pizza"]}}},
            422,
            "Input should be",
        ),
    ],
)
def test_the_request_is_refused_before_it_reaches_the_queue(api, workflow, given, status, message):
    response = request(api, workflow=workflow, **given)

    assert response.status_code == status, response.text
    assert message in response.json()["message"]
    assert api.get("/api/v1/runs", headers=ANA).json()["items"] == []


def test_a_workflow_that_already_started_cannot_be_cancelled(api, db_url):
    run_id = request(api).json()["run_id"]
    engine = make_engine(db_url)
    queue = run_queue(worker_settings(db_url), engine)
    queue.claim()
    time.sleep(1.1)
    queue.reap_expired()
    engine.dispose()

    response = api.post(f"/api/v1/runs/{run_id}/cancel", headers=ANA)

    assert response.status_code == 409
    assert response.json()["message"] == "o workflow já começou e termina pelos passos"
    assert api.get(f"/api/v1/runs/{run_id}", headers=ANA).json()["status"] == "queued"


def test_a_workflow_still_queued_can_be_cancelled(api):
    run_id = request(api).json()["run_id"]

    response = api.post(f"/api/v1/runs/{run_id}/cancel", headers=ANA)

    assert (response.status_code, response.json()["status"]) == (200, "cancelled")
