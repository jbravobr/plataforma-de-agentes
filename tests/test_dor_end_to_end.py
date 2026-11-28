"""O segundo agente de ponta a ponta: API, worker, avaliação e proposta, definido só pelo TOML
dele e pelas regras ligadas a ele."""

from pathlib import Path

import pytest
from builders import as_user

from plataforma.evaluation.ports import SnapshotOverlay

ROOT = Path(__file__).resolve().parents[1]
ANA = as_user("ana")
DOR = "definition_of_ready"
SA = "solution_architect"


def evaluate(api, work, agent: str, issue_key: str, key: str) -> dict:
    accepted = api.post(
        f"/api/v1/agents/{agent}/runs",
        json={"input": {"issue_key": issue_key}, "idempotency_key": key},
        headers=ANA,
    )
    assert accepted.status_code == 202, accepted.text
    work()
    return api.get(f"/api/v1/runs/{accepted.json()['run_id']}", headers=ANA).json()


def verdicts(run: dict) -> dict[str, str]:
    return {finding["mandate_id"]: finding["status"] for finding in run["evaluation"]["findings"]}


def test_no_platform_code_names_the_second_agent():
    sources = (ROOT / "src" / "plataforma").rglob("*.py")

    assert [str(path) for path in sources if DOR in path.read_text("utf-8")] == []


@pytest.mark.postgres
def test_definition_of_ready_evaluates_proposes_and_writes_with_its_own_rules(
    api, work, overlay_dir
):
    run = evaluate(api, work, DOR, "PSR-602", "dor-1")

    assert (run["status"], run["agent_id"], run["kind"]) == ("succeeded", DOR, "agent_run")
    assert run["evaluation"]["mandates_used"] == [[f"DOR-00{n}", 1] for n in range(1, 5)]
    assert verdicts(run) == {
        "DOR-001": "pass",
        "DOR-002": "pass",
        "DOR-003": "fail",
        "DOR-004": "pass",
    }

    requested = api.post(
        f"/api/v1/runs/{run['id']}/findings/DOR-003/proposals",
        json={"idempotency_key": "p1"},
        headers=ANA,
    )
    assert requested.status_code == 202, requested.text
    work()
    proposal_run = api.get(f"/api/v1/runs/{requested.json()['run_id']}", headers=ANA).json()
    assert (proposal_run["status"], proposal_run["agent_id"]) == ("waiting", DOR)
    proposal = api.get(f"/api/v1/proposals/{proposal_run['proposal_id']}", headers=ANA).json()
    assert (proposal["mandate"]["id"], proposal["payload"]["logical_field"]) == (
        "DOR-003",
        "description",
    )

    approved = api.post(
        f"/api/v1/proposals/{proposal['id']}/approve",
        json={"payload_hash": proposal["payload_hash"]},
        headers=ANA,
    )
    assert approved.status_code == 200, approved.text
    work()

    applied = api.get(f"/api/v1/proposals/{proposal['id']}", headers=ANA).json()
    assert applied["status"] == "applied"
    written = SnapshotOverlay(overlay_dir).fields("PSR-602")["description"]
    assert "Ajuste para DOR-003" in written
    again = evaluate(api, work, DOR, "PSR-602", "dor-2")
    assert verdicts(again)["DOR-003"] == "pass"
    architect = evaluate(api, work, SA, "PSR-602", "sa-1")
    assert sorted(verdicts(architect)) == ["ARQ-014", "ARQ-021"]


@pytest.mark.postgres
def test_a_new_rule_for_the_dor_enters_only_the_dor_evaluation(api, work):
    rule = {
        "id": "DOR-005",
        "title": "Estimativa feita",
        "text": "O título não pode estar vazio antes da estimativa.",
        "severity": "guidance",
        "scope": {"projects": ["PSR"], "issue_types": ["Story"]},
        "fields": ["summary"],
        "agents": [DOR],
        "valid_from": "2026-01-01",
        "source": "teste",
        "owner": "arquitetura",
        "owners": ["bia"],
    }
    assert api.post("/api/v1/mandates", json=rule, headers=ANA).status_code == 201
    submitted = api.post("/api/v1/mandates/DOR-005/versions/1/submit", json={}, headers=ANA)
    assert submitted.status_code == 200, submitted.text
    approved = api.post(
        "/api/v1/mandates/DOR-005/versions/1/approve",
        json={"updated_at": submitted.json()["updated_at"]},
        headers=as_user("bia"),
    )
    assert approved.status_code == 200, approved.text

    dor = evaluate(api, work, DOR, "PSR-601", "dor-1")
    architect = evaluate(api, work, SA, "PSR-601", "sa-1")

    assert ["DOR-005", 1] in dor["evaluation"]["mandates_used"]
    assert [pair[0] for pair in architect["evaluation"]["mandates_used"]] == ["ARQ-014", "ARQ-021"]
