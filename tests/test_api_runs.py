from datetime import timedelta
from uuid import UUID

import pytest
from builders import as_user
from workers import ROOT

from plataforma.db import make_engine
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.gabarito.bundle import load_bundle
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.runs.queue import RunQueue
from plataforma.runtime import clock

pytestmark = pytest.mark.postgres

SUITE = "solution_architect-smoke"


def start(api, issue_key="PSR-431", key="k1", user="ana"):
    return api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": issue_key}, "idempotency_key": key},
        headers=as_user(user),
    )


@pytest.fixture
def seeded(db_url):
    engine = make_engine(db_url)
    service = GabaritoService(Store(engine), StaticCatalog.from_yaml(ROOT / "mandates"))
    service.import_bundle("arquitetura", load_bundle(ROOT / "eval/seed/solution_architect.yaml"))
    engine.dispose()


@pytest.fixture
def done_run(api, work):
    run_id = start(api).json()["run_id"]
    work()
    return run_id


def test_agents_list_the_input_schema(api):
    agents = api.get("/api/v1/agents", headers=as_user("ana")).json()
    by_id = {item["id"]: item for item in agents}
    agent = by_id["solution_architect"]

    assert {id_ for id_, item in by_id.items() if item["flow"] == "evaluation"} == {
        "definition_of_ready",
        "solution_architect",
    }
    assert by_id["definition_of_ready"]["suite"] == "definition_of_ready-smoke"
    assert agent["id"] == "solution_architect"
    assert agent["name"] == "Arquiteto de Soluções"
    assert (agent["proposals"], agent["suite"]) == (True, "solution_architect-smoke")
    assert agent["input_schema"]["required"] == ["issue_key"]


def test_the_diagrams_agent_lists_the_diagram_kinds_it_takes(api):
    agents = api.get("/api/v1/agents", headers=as_user("ana")).json()
    [diagrams] = [item for item in agents if item["id"] == "architecture_diagrams"]

    schema = diagrams["input_schema"]
    options = schema["$defs"]["DiagramOptions"]["properties"]["diagram_kinds"]
    assert diagrams["flow"] == "generation"
    assert options["items"]["enum"] == [
        "infra_cloud",
        "infra_onprem",
        "c4_context",
        "c4_container",
        "workflow",
        "sequence",
    ]
    assert options["default"] == ["c4_context", "c4_container"]


def test_each_generator_lists_the_sections_its_rules_cite(api):
    agents = api.get("/api/v1/agents", headers=as_user("ana")).json()
    sections = {item["id"]: item["sections"] for item in agents}

    assert sections["solution_architect"] == sections["definition_of_ready"] == []
    assert sections["architecture_diagrams"] == [
        "infra_cloud",
        "infra_onprem",
        "c4_context",
        "c4_container",
        "workflow",
        "sequence",
    ]
    assert {"contexto", "opcoes", "consequencias", "diagrama"} <= set(sections["adr_writer"])
    assert {"escopo", "servicos", "riscos", "testes"} <= set(sections["dr_planner"])


def diagrams_run(api, options, key="d1"):
    body = {"input": {"issue_key": "PSR-431", **options}, "idempotency_key": key}
    return api.post("/api/v1/agents/architecture_diagrams/runs", json=body, headers=as_user("ana"))


def test_a_diagrams_run_keeps_the_requested_kinds_or_the_default_in_the_job(api, db_url):
    asked = diagrams_run(api, {"options": {"diagram_kinds": ["sequence", "workflow"]}})
    default = diagrams_run(api, {}, key="d2")

    engine = make_engine(db_url)
    queue = RunQueue(engine, clock=clock, lease=timedelta(seconds=30), max_attempts=3)
    jobs = [queue.get(UUID(r.json()["run_id"])).job for r in (asked, default)]
    engine.dispose()
    assert [job.options for job in jobs] == [
        {"diagram_kinds": ["workflow", "sequence"]},
        {"diagram_kinds": ["c4_context", "c4_container"]},
    ]


@pytest.mark.parametrize(
    "options",
    [{"diagram_kinds": []}, {"diagram_kinds": ["c4_component"]}, {"tom": "curto"}],
)
def test_a_diagrams_run_with_options_the_agent_does_not_take_is_refused(api, options):
    response = diagrams_run(api, {"options": options})

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


def test_create_run_is_accepted_and_idempotent(api):
    first = start(api)
    again = start(api)
    other = start(api, issue_key="PSR-501")

    assert (first.status_code, first.json()["status"]) == (202, "queued")
    assert (again.status_code, again.json()) == (200, first.json())
    assert (other.status_code, other.json()["code"]) == (409, "idempotency_conflict")


AGENT = "/agents/solution_architect/runs"


@pytest.mark.parametrize(
    ("path", "body", "status", "code"),
    [
        (
            "/agents/nada/runs",
            {"input": {"issue_key": "PSR-1"}, "idempotency_key": "k"},
            404,
            "not_found",
        ),
        (AGENT, {"input": {"issue_key": "x"}, "idempotency_key": "k"}, 422, "validation_error"),
        (AGENT, {"input": {"issue_key": "PSR-1"}}, 422, "validation_error"),
    ],
)
def test_create_run_rejects_bad_requests(api, path, body, status, code):
    response = api.post(f"/api/v1{path}", json=body, headers=as_user("ana"))

    assert (response.status_code, response.json()["code"]) == (status, code)


def test_worker_result_is_readable_with_timeline(api, done_run):
    run = api.get(f"/api/v1/runs/{done_run}", headers=as_user("ana")).json()
    events = api.get(f"/api/v1/runs/{done_run}/events", headers=as_user("ana")).json()

    assert (run["status"], run["overall"], run["error"], run["attempts"]) == (
        "succeeded",
        "fail",
        None,
        1,
    )
    assert run["snapshot"]["issue_key"] == "PSR-431"
    assert [f["mandate_id"] for f in run["evaluation"]["findings"]] == ["ARQ-014", "ARQ-021"]
    assert [event["kind"] for event in events] == [
        "queued",
        "started",
        *["node_finished"] * 4,
        "succeeded",
    ]


def test_failed_run_shows_a_sanitized_error(api, work):
    run_id = start(api, issue_key="PSR-999").json()["run_id"]
    work()

    run = api.get(f"/api/v1/runs/{run_id}", headers=as_user("ana")).json()

    assert run["status"] == "failed"
    assert run["error"] == {
        "code": "issue_not_found",
        "message": "a issue não existe ou você não tem permissão para lê-la",
    }


def test_runs_are_visible_only_to_who_asked(api, done_run):
    bia = as_user("bia")
    feedback = {"agree": True}

    assert api.get("/api/v1/runs", headers=bia).json() == {"items": [], "next_cursor": None}
    for method, path, body in [
        ("GET", f"/api/v1/runs/{done_run}", None),
        ("GET", f"/api/v1/runs/{done_run}/events", None),
        ("POST", f"/api/v1/runs/{done_run}/cancel", None),
        ("POST", f"/api/v1/runs/{done_run}/findings/ARQ-014/feedback", feedback),
    ]:
        response = api.request(method, path, json=body, headers=bia)
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path
    assert api.get(f"/api/v1/runs/{done_run}", headers=as_user("ana")).status_code == 200


def test_runs_list_is_paginated_newest_first(api):
    ids = [start(api, key=f"k{n}").json()["run_id"] for n in range(3)]

    first = api.get("/api/v1/runs?limit=2", headers=as_user("ana")).json()
    rest = api.get(
        f"/api/v1/runs?limit=2&cursor={first['next_cursor']}", headers=as_user("ana")
    ).json()
    queued = api.get("/api/v1/runs?status=succeeded", headers=as_user("ana")).json()
    bad = api.get("/api/v1/runs?cursor=bad", headers=as_user("ana"))

    assert [item["id"] for item in first["items"] + rest["items"]] == ids[::-1]
    assert rest["next_cursor"] is None
    assert queued["items"] == []
    assert (bad.status_code, bad.json()["code"]) == (400, "invalid_cursor")


def test_only_queued_runs_can_be_cancelled(api, work):
    run_id = start(api).json()["run_id"]

    cancelled = api.post(f"/api/v1/runs/{run_id}/cancel", headers=as_user("ana"))
    again = api.post(f"/api/v1/runs/{run_id}/cancel", headers=as_user("ana"))

    assert cancelled.json()["status"] == "cancelled"
    assert (again.status_code, again.json()["code"]) == (409, "domain_rule")


def test_agree_records_feedback_once(api, done_run):
    url = f"/api/v1/runs/{done_run}/findings/ARQ-014/feedback"

    first = api.post(url, json={"agree": True, "comment": "certo"}, headers=as_user("ana"))
    again = api.post(url, json={"agree": True}, headers=as_user("ana"))

    assert first.status_code == 201
    assert (first.json()["agree"], first.json()["case_id"]) == (True, None)
    assert (again.status_code, again.json()["code"]) == (409, "feedback_exists")
    run = api.get(f"/api/v1/runs/{done_run}", headers=as_user("ana")).json()
    assert [item["mandate_id"] for item in run["feedback"]] == ["ARQ-014"]


def test_disagree_with_suite_proposes_a_case_authored_by_the_token(api, done_run, seeded):
    response = api.post(
        f"/api/v1/runs/{done_run}/findings/ARQ-014/feedback",
        json={
            "agree": False,
            "verdict": "pass",
            "comment": "a motivação está no título",
            "suite_id": SUITE,
        },
        headers=as_user("ana"),
    )

    assert response.status_code == 201
    case_id = response.json()["case_id"]
    detail = api.get(f"/api/v1/cases/{case_id}", headers=as_user("bia")).json()
    assert detail["case"]["status"] == "proposed"
    assert detail["case"]["created_by"] == "ana"
    assert detail["case"]["source"] == {"kind": "run_feedback", "ref": done_run}
    assert detail["case"]["snapshot"]["issue_key"] == "PSR-431"
    assert [(label["author"], label["verdict"]) for label in detail["labels"]] == [("ana", "pass")]
    proposed = api.get(
        f"/api/v1/suites/{SUITE}/cases?status=proposed", headers=as_user("arquitetura")
    ).json()
    assert [item["id"] for item in proposed["items"]] == [case_id]


@pytest.mark.parametrize(
    "body",
    [
        {"agree": True, "suite_id": SUITE},
        {"agree": True, "verdict": "pass"},
        {"agree": False, "suite_id": SUITE, "comment": "sem veredito"},
        {"agree": False, "suite_id": SUITE, "verdict": "pass"},
        {"agree": False, "author": "mallory"},
    ],
)
def test_feedback_body_is_validated(api, done_run, body):
    response = api.post(
        f"/api/v1/runs/{done_run}/findings/ARQ-014/feedback", json=body, headers=as_user("ana")
    )

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


def test_feedback_needs_a_finished_run_and_a_known_finding(api, done_run):
    queued = start(api, key="k2").json()["run_id"]

    not_done = api.post(
        f"/api/v1/runs/{queued}/findings/ARQ-014/feedback",
        json={"agree": True},
        headers=as_user("ana"),
    )
    unknown = api.post(
        f"/api/v1/runs/{done_run}/findings/ARQ-999/feedback",
        json={"agree": True},
        headers=as_user("ana"),
    )

    assert (not_done.status_code, not_done.json()["code"]) == (409, "domain_rule")
    assert (unknown.status_code, unknown.json()["code"]) == (404, "not_found")
