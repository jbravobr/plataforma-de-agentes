from pathlib import Path

import pytest
import yaml
from builders import as_user

pytestmark = pytest.mark.postgres

ROOT = Path(__file__).resolve().parents[1]
API = "/api/v1/mandates"
PROMPTS = yaml.safe_load((ROOT / "tests" / "fixtures" / "rovo" / "prompts.yaml").read_text("utf-8"))
STRUCTURE = {
    "severity": "mandatory",
    "scope": {"projects": ["PSR"], "issue_types": ["Story"]},
    "fields": ["description"],
    "agents": ["solution_architect"],
    "valid_from": "2026-01-01",
    "owner": "arquitetura",
}


def call(api, method, path, user="ana", **kwargs):
    return api.request(method, f"{API}{path}", headers=as_user(user), **kwargs)


def code(response):
    return response.status_code, response.json()["code"]


def approve(api, path, user, **body):
    """Aprova com o `updated_at` da versão como a tela a mostraria agora."""
    shown = call(api, "GET", path, user).json()["updated_at"]
    return call(api, "POST", f"{path}/approve", user, json={**body, "updated_at": shown})


def imported(api):
    response = api.post(
        f"{API}/import",
        json=[{**p, "captured_at": str(p["captured_at"])} for p in PROMPTS],
        headers=as_user("ana"),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_rovo_import_creates_drafts_only_and_is_idempotent(api):
    first = imported(api)
    again = imported(api)

    assert [(item["mandate_id"], item["result"]) for item in first] == [
        ("ROVO-1", "created"),
        ("ROVO-2", "created"),
    ]
    assert [item["result"] for item in again] == ["unchanged", "unchanged"]
    approved = [r["id"] for r in call(api, "GET", "?status=approved").json()]
    examples = [f"{prefix}-00{n}" for prefix in ("ADR", "DIA", "DOR", "DRP") for n in range(1, 5)]
    assert approved == sorted(["ARQ-014", "ARQ-021", *examples])
    detail = call(api, "GET", "/ROVO-1").json()
    [version] = detail["versions"]
    assert version["status"] == "draft"
    assert version["provenance"]["confluence_url"] == PROMPTS[0]["confluence_url"]
    assert version["provenance"]["prompt"] == PROMPTS[0]["prompt"]
    assert [(e["kind"], e["actor"]) for e in detail["events"]] == [("draft", "ana")]


def test_imported_prompt_is_structured_reviewed_by_another_person_and_evaluates(api, work):
    imported(api)
    edit = call(api, "PATCH", "/ROVO-1/versions/1", json={**STRUCTURE, "owners": ["ana", "bia"]})
    assert edit.status_code == 200, edit.text
    assert call(api, "POST", "/ROVO-1/versions/1/submit", json={}).status_code == 200

    assert code(approve(api, "/ROVO-1/versions/1", "ana")) == (409, "same_editor_cannot_approve")
    assert code(approve(api, "/ROVO-1/versions/1", "caio")) == (409, "not_owner")
    approved = approve(api, "/ROVO-1/versions/1", "bia", note="ok")
    assert (approved.status_code, approved.json()["status"]) == (200, "approved")

    run = api.post(
        "/api/v1/agents/solution_architect/runs",
        json={"input": {"issue_key": "PSR-431"}, "idempotency_key": "k1"},
        headers=as_user("ana"),
    ).json()
    work()
    evaluation = api.get(f"/api/v1/runs/{run['run_id']}", headers=as_user("ana")).json()
    assert ["ROVO-1", 1] in evaluation["evaluation"]["mandates_used"]


def test_new_version_of_an_approved_rule_retires_the_old_one(api):
    draft = call(api, "POST", "/ARQ-014/draft", "caio")
    assert (draft.status_code, draft.json()["version"]) == (201, 4)
    assert code(call(api, "POST", "/ARQ-014/draft", "caio")) == (409, "open_draft_exists")
    text = {"text": "A descrição diz o porquê da mudança."}
    assert call(api, "PATCH", "/ARQ-014/versions/4", "caio", json=text).status_code == 200
    assert call(api, "POST", "/ARQ-014/versions/4/submit", "caio", json={}).status_code == 200

    approved = approve(api, "/ARQ-014/versions/4", "arquitetura")

    assert approved.status_code == 200, approved.text
    versions = call(api, "GET", "/ARQ-014").json()["versions"]
    assert [(v["version"], v["status"], v["superseded_by"]) for v in versions] == [
        (3, "retired", 4),
        (4, "approved", None),
    ]
    changes = call(api, "GET", "/ARQ-014/diff?from=3&to=4").json()
    assert [(c["field"], c["after"]) for c in changes] == [("text", text["text"])]


def test_in_force_lists_the_approved_version_even_with_a_draft_open(api):
    assert call(api, "POST", "/ARQ-014/draft", "caio").status_code == 201
    expired = {"title": "Vencida", "text": "x", "source": "s", **STRUCTURE}
    expired |= {"valid_to": "2026-02-01", "owners": ["ana", "bia"]}
    assert call(api, "POST", "", json={"id": "ARQ-030", **expired}).status_code == 201
    assert call(api, "POST", "/ARQ-030/versions/1/submit", json={}).status_code == 200
    assert approve(api, "/ARQ-030/versions/1", "bia").status_code == 200

    sa = "&agent=solution_architect"
    latest = call(api, "GET", f"?status=approved{sa}").json()
    in_force = call(api, "GET", f"?in_force=true{sa}").json()

    assert [r["id"] for r in latest] == ["ARQ-021", "ARQ-030"]
    assert [(r["id"], r["version"], r["status"]) for r in in_force] == [
        ("ARQ-014", 3, "approved"),
        ("ARQ-021", 2, "approved"),
    ]
    assert [r["id"] for r in call(api, "GET", f"?in_force=true&q=crit{sa}").json()] == ["ARQ-021"]
    assert [r["id"] for r in call(api, "GET", "?in_force=true&q=crit").json()] == [
        "ARQ-021",
        "DOR-001",
    ]


def test_approve_is_bound_to_the_version_the_screen_showed(api):
    rule = {"id": "ARQ-030", "title": "Riscos", "text": "x", "source": "s", **STRUCTURE}
    assert call(api, "POST", "", json={**rule, "owners": ["bia"]}).status_code == 201
    shown = call(api, "POST", "/ARQ-030/versions/1/submit", json={}).json()["updated_at"]
    asked = {"note": "explique"}
    assert call(api, "POST", "/ARQ-030/versions/1/request-changes", "bia", json=asked).is_success
    assert call(api, "PATCH", "/ARQ-030/versions/1", json={"text": "outro"}).is_success
    assert call(api, "POST", "/ARQ-030/versions/1/submit", json={}).is_success

    stale = call(api, "POST", "/ARQ-030/versions/1/approve", "bia", json={"updated_at": shown})
    missing = call(api, "POST", "/ARQ-030/versions/1/approve", "bia", json={})
    current = call(api, "GET", "/ARQ-030/versions/1").json()["updated_at"]
    approved = call(api, "POST", "/ARQ-030/versions/1/approve", "bia", json={"updated_at": current})

    assert code(stale) == code(missing) == (409, "mandate_changed")
    assert (approved.status_code, approved.json()["body"]["text"]) == (200, "outro")


def test_logical_fields_come_from_the_toml_with_the_projects_that_map_them(api):
    response = api.get("/api/v1/jira/fields", headers=as_user("ana"))

    assert response.json() == [
        {"field": "acceptance_criteria", "projects": ["PSR"]},
        {"field": "description", "projects": None},
        {"field": "summary", "projects": None},
    ]


def test_editing_a_draft_is_an_edited_event_in_the_history(api):
    imported(api)

    edit = call(api, "PATCH", "/ROVO-1/versions/1", json={"title": "Outro título"})
    stranger = call(api, "PATCH", "/ROVO-1/versions/1", "bia", json={"title": "Da bia"})
    refused = call(api, "PATCH", "/ARQ-014/versions/3", json={"text": "outro"})

    assert edit.status_code == 200, edit.text
    assert code(stranger) == (409, "not_owner")
    assert code(refused) == (409, "invalid_transition")
    events = call(api, "GET", "/ROVO-1").json()["events"]
    assert [(e["version"], e["kind"], e["actor"]) for e in events] == [
        (1, "draft", "ana"),
        (1, "edited", "ana"),
    ]
    assert "edited" not in [e["kind"] for e in call(api, "GET", "/ARQ-014").json()["events"]]


def test_approved_version_is_immutable(api):
    response = call(api, "PATCH", "/ARQ-014/versions/3", "arquitetura", json={"text": "outro"})

    assert code(response) == (409, "invalid_transition")
    assert call(api, "GET", "/ARQ-014/versions/3").json()["body"]["text"] != "outro"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"title": "Só título", "text": "texto"}, "incomplete_mandate"),
        (
            {"title": "t", "text": "x", "source": "s", **STRUCTURE, "fields": ["riscos"]},
            "unknown_field",
        ),
        (
            {"title": "t", "text": "x", "source": "s", **STRUCTURE, "agents": []},
            "incomplete_mandate",
        ),
        (
            {"title": "t", "text": "x", "source": "s", **STRUCTURE, "agents": ["nada"]},
            "unknown_agent",
        ),
    ],
    ids=["incompleta", "campo-desconhecido", "sem-agente", "agente-desconhecido"],
)
def test_submit_refuses_incomplete_unknown_field_or_agent(api, body, expected):
    created = call(api, "POST", "", json={"id": "ARQ-030", **body})
    assert created.status_code == 201, created.text

    assert code(call(api, "POST", "/ARQ-030/versions/1/submit", json={})) == (409, expected)


def test_incomplete_submit_says_in_portuguese_what_each_field_lacks(api):
    created = call(api, "POST", "", json={"id": "ARQ-030", "title": "Só título", "text": "texto"})
    assert created.status_code == 201, created.text

    refused = call(api, "POST", "/ARQ-030/versions/1/submit", json={})

    assert code(refused) == (409, "incomplete_mandate")
    assert refused.json()["message"] == (
        "ARQ-030 v1 incompleto: falta a severidade (Obrigatória ou Orientação); falta o escopo; "
        "falta marcar ao menos um campo lógico; falta marcar ao menos um agente; "
        "falta a data de início da vigência (Válida desde); falta a fonte; "
        "falta a área responsável"
    )


@pytest.mark.parametrize(
    ("agents", "fields", "expected"),
    [
        (["dr_planner"], ["riscos"], 200),
        (["architecture_diagrams"], ["c4_container", "sequence"], 200),
        (["dr_planner"], ["description"], 409),
        (["dr_planner"], ["c4_container"], 409),
        (["dr_planner", "solution_architect"], ["riscos"], 409),
    ],
    ids=[
        "secao-do-plano",
        "tipos-de-diagrama",
        "campo-do-jira-no-gerador",
        "secao-de-outro-gerador",
        "secao-num-agente-de-avaliacao",
    ],
)
def test_a_generator_rule_cites_the_sections_of_the_artifact_of_its_agent(
    api, agents, fields, expected
):
    body = {"title": "t", "text": "x", "source": "s", **STRUCTURE, "agents": agents}
    created = call(api, "POST", "", json={"id": "GER-030", **body, "fields": fields})
    assert created.status_code == 201, created.text

    submitted = call(api, "POST", "/GER-030/versions/1/submit", json={})

    assert submitted.status_code == expected, submitted.text
    if expected == 409:
        assert submitted.json()["code"] == "unknown_field"


def test_create_list_and_missing(api):
    created = call(api, "POST", "", json={"id": "ARQ-030", "title": "Riscos", "text": "x"})

    assert created.json()["owners"] == ["ana"]
    assert code(call(api, "POST", "", json={"id": "ARQ-030", "title": "t", "text": "x"})) == (
        409,
        "domain_rule",
    )
    assert [r["id"] for r in call(api, "GET", "?q=riscos").json()] == ["ARQ-030", "DRP-003"]
    assert code(call(api, "GET", "/NADA")) == (404, "not_found")
    assert code(call(api, "POST", "/ARQ-030/versions/1/publish", json={})) == (
        422,
        "validation_error",
    )


def test_rules_filter_by_agent_and_the_import_names_the_agent_of_new_rules(api):
    created = call(api, "POST", "", json={"id": "ARQ-030", "title": "t", "text": "x"})
    edited = call(api, "PATCH", "/ARQ-030/versions/1", json={"agents": ["outro"]})

    assert created.json()["body"]["agents"] is None
    assert edited.json()["body"]["agents"] == ["outro"]
    assert [r["id"] for r in call(api, "GET", "?agent=outro").json()] == ["ARQ-030"]
    assert [r["id"] for r in call(api, "GET", "?agent=solution_architect").json()] == [
        "ARQ-014",
        "ARQ-021",
    ]
    rovo = [{**p, "captured_at": str(p["captured_at"])} for p in PROMPTS]
    assert code(call(api, "POST", "/import?agent=nada", json=rovo)) == (404, "not_found")
    assert call(api, "GET", "?q=rovo").json() == []
