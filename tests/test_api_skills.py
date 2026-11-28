"""GET /skills: o catálogo para a web e o Builder; GET /agents: o workflow de cada agente."""

import pytest
from builders import as_user
from workers import CONFIG

from plataforma.api.routes.skills import workflow_view
from plataforma.runtime import agent_registry
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import Workflow


@pytest.mark.postgres
def test_skills_lists_every_skill_and_router_of_the_registry_with_its_contract(api):
    catalog = api.get("/api/v1/skills", headers=as_user("ana")).json()
    skills = {skill["id"]: skill for skill in catalog["skills"]}

    assert list(skills) == sorted(SKILLS)
    assert [router["id"] for router in catalog["routers"]] == sorted(ROUTERS)
    assert skills["jira.issue.read@1"] | {"purpose": "-"} == {
        "id": "jira.issue.read@1",
        "purpose": "-",
        "owner": "plataforma",
        "effect": "read",
        "scopes": ["read:jira-work"],
        "requires_approval": False,
        "input": [{"name": "issue_key", "type": "str", "required": True}],
        "output": [{"name": "snapshot", "type": "IssueSnapshot", "required": True}],
    }
    assert {"name": "options", "type": "dict[str, JsonValue]", "required": False} in skills[
        "artifact.generate.adr@1"
    ]["input"]
    assert {key for key, skill in skills.items() if skill["effect"] == "write"} == {
        key for key, skill in skills.items() if skill["requires_approval"]
    }
    assert catalog["routers"][0]["outcomes"] == ["pass", "fail", "inconclusive"]


@pytest.mark.postgres
def test_agents_expose_the_workflow_of_their_toml(api):
    agents = api.get("/api/v1/agents", headers=as_user("ana")).json()
    listed = {item["id"]: item for item in agents}

    for agent in agent_registry(CONFIG):
        item = listed[agent.id]
        assert (item["version"], item["skills"]) == ("1.0.0", agent.permissions.skills)
        assert item["workflow"]["entrypoint"] == agent.workflow.entrypoint
        assert [(n["name"], n["skill"]) for n in item["workflow"]["nodes"]] == list(
            agent.workflow.nodes.items()
        )
        assert {e["source"]: e["target"] for e in item["workflow"]["edges"]} == (
            agent.workflow.edges
        )
    assert listed["adr_writer"]["workflow"]["nodes"][1] == {
        "name": "draft",
        "skill": "artifact.generate.adr@1",
    }


@pytest.mark.postgres
@pytest.mark.parametrize("path", ["/api/v1/skills", "/api/v1/agents"])
def test_the_catalog_and_the_agents_need_a_signed_in_user(api, path):
    response = api.get(path)

    assert response.status_code == 401
    assert api.get(path, headers=as_user("ana")).status_code == 200


def test_a_conditional_edge_becomes_one_edge_per_outcome():
    workflow = Workflow(
        entrypoint="a",
        nodes={"a": "jira.issue.read@1", "b": "mandates.select@1"},
        edges={
            "a": {
                "conditional": "mandates.route_overall@1",
                "paths": {"pass": "END", "fail": "b", "inconclusive": "END"},
            },
            "b": "END",
        },
    )

    edges = [edge.model_dump() for edge in workflow_view(workflow).edges]

    assert edges == [
        {"source": "a", "target": "END", "router": "mandates.route_overall@1", "outcome": "pass"},
        {"source": "a", "target": "b", "router": "mandates.route_overall@1", "outcome": "fail"},
        {
            "source": "a",
            "target": "END",
            "router": "mandates.route_overall@1",
            "outcome": "inconclusive",
        },
        {"source": "b", "target": "END", "router": None, "outcome": None},
    ]
