"""O run fixa a definição que roda: um deploy que muda ou remove o TOML do agente ou do workflow
entre a pausa e a retomada não roda o grafo novo sobre o checkpoint antigo. A retomada falha com
definition_changed, nada é publicado, e o run de um workflow removido continua visível com os
passos da definição gravada."""

import shutil

import pytest
from builders import as_user
from fastapi.testclient import TestClient
from test_workflow_run import ADR_THEN_DIAGRAMS, READY, lab  # noqa: F401
from workers import ROOT

from plataforma.agents import AgentNotFoundError
from plataforma.api.app import create_app
from plataforma.pinning import DefinitionChangedError, PinnedDefinition, hold, of_agent
from plataforma.runs.types import GenerationInput
from plataforma.runtime import agent_registry

pytestmark = pytest.mark.postgres


def _moved_agents(made, tmp_path):
    """Os agentes de agents/ copiados para um diretório do teste, que o worker passa a ler."""
    directory = tmp_path / "agents"
    shutil.copytree(ROOT / "agents", directory)
    paths = made.config.paths.model_copy(update={"agents_dir": directory})
    made.config = made.config.model_copy(update={"paths": paths})
    return directory


def _rewrite(path, old: str, new: str) -> None:
    text = path.read_text("utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), "utf-8")


def test_a_generation_run_refuses_to_resume_after_its_agent_toml_changed(lab, tmp_path):  # noqa: F811
    made = lab({})
    agents = _moved_agents(made, tmp_path)
    job = GenerationInput(agent_id="adr_writer", issue_key=READY)
    run, _ = made.queue.enqueue(made.ana, job, "adr")
    made.drain()
    paused = made.queue.get(run.id)
    assert paused.status == "waiting"
    assert PinnedDefinition.model_validate(paused.definition).agents["adr_writer"].version == (
        "1.0.0"
    )

    _rewrite(agents / "adr_writer.toml", 'version = "1.0.0"', 'version = "1.1.0"')
    made.approve(paused.proposal_id)

    ended = made.queue.get(run.id)
    assert (ended.status, ended.error_code) == ("failed", "definition_changed")
    proposal = made.book.get(paused.proposal_id)
    assert (proposal.status, proposal.error_code) == ("failed", "run_ended")
    page = proposal.payload
    assert made.confluence.find_artifact(page.parent_id, page.artifact_id, page.title) is None


def test_a_workflow_run_refuses_to_resume_after_the_workflow_toml_changed(lab):  # noqa: F811
    made = lab({"adr_diagramas": ADR_THEN_DIAGRAMS})
    run_id = made.start("adr_diagramas")
    adr = made.steps(run_id)[1]["adr"]
    assert made.queue.get(run_id).status == "waiting"

    _rewrite(
        made.config.paths.workflows_dir / "adr_diagramas.toml",
        'inputs = ["adr"]',
        'inputs = ["adr"]\non_fail = "continue"',
    )
    made.approve(adr.proposal_id)

    parent = made.queue.get(run_id)
    records, children = made.steps(run_id)
    assert (parent.status, parent.error_code) == ("failed", "definition_changed")
    assert (children["adr"].status, children["adr"].error_code) == (
        "failed",
        "definition_changed",
    )
    assert "diagramas" not in children
    assert records == {}
    assert made.book.get(adr.proposal_id).status == "failed"


def test_a_workflow_run_refuses_to_resume_after_a_step_agent_toml_changed(lab, tmp_path):  # noqa: F811
    made = lab({"adr_diagramas": ADR_THEN_DIAGRAMS})
    agents = _moved_agents(made, tmp_path)
    run_id = made.start("adr_diagramas")
    adr = made.steps(run_id)[1]["adr"]

    _rewrite(agents / "architecture_diagrams.toml", 'effort = "medium"', 'effort = "high"')
    made.approve(adr.proposal_id)

    parent = made.queue.get(run_id)
    assert (parent.status, parent.error_code) == ("failed", "definition_changed")


def test_a_removed_workflow_still_shows_its_run_with_the_pinned_steps(lab):  # noqa: F811
    made = lab({"adr_diagramas": ADR_THEN_DIAGRAMS})
    run_id = made.start("adr_diagramas")
    adr = made.steps(run_id)[1]["adr"]

    (made.config.paths.workflows_dir / "adr_diagramas.toml").unlink()
    made.approve(adr.proposal_id)

    with TestClient(create_app(made.settings, config=made.config)) as api:
        response = api.get(f"/api/v1/runs/{run_id}", headers=as_user("ana"))
        listed = api.get("/api/v1/workflows", headers=as_user("ana")).json()
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["error"]["code"]) == ("failed", "definition_changed")
    assert [(step["id"], step["status"], step["error_code"]) for step in body["steps"]] == [
        ("adr", "failed", "definition_changed"),
        ("diagramas", "not_run", None),
    ]
    assert "adr_diagramas" not in {workflow["id"] for workflow in listed}


def test_hold_pins_on_the_first_run_and_compares_the_definition_not_the_file(lab, tmp_path):  # noqa: F811
    made = lab({})
    agents = _moved_agents(made, tmp_path)
    job = GenerationInput(agent_id="adr_writer", issue_key=READY)
    run, _ = made.queue.enqueue(made.ana, job, "adr")

    def claimed():
        """Cada execução lê o run como ele está na fila e o registry como o boot o leria."""
        current = lambda: of_agent(agent_registry(made.config), "adr_writer")  # noqa: E731
        return hold(made.queue, made.queue.get(run.id), current)

    first = claimed()
    assert made.queue.get(run.id).definition == first.model_dump(mode="json")
    path = agents / "adr_writer.toml"
    comment = "# comentário e linhas em branco não mudam a definição\n\n"
    path.write_text(comment + path.read_text("utf-8"), "utf-8")
    assert claimed() == first

    _rewrite(path, 'name = "Redator de ADR"', 'name = "Redator de ADRs"')
    with pytest.raises(DefinitionChangedError):
        claimed()
    path.unlink()
    with pytest.raises(DefinitionChangedError):
        claimed()


def test_a_run_that_never_ran_of_a_removed_agent_still_fails_as_not_found(lab, tmp_path):  # noqa: F811
    made = lab({})
    agents = _moved_agents(made, tmp_path)
    (agents / "adr_writer.toml").unlink()
    job = GenerationInput(agent_id="adr_writer", issue_key=READY)
    run, _ = made.queue.enqueue(made.ana, job, "adr")

    with pytest.raises(AgentNotFoundError):
        hold(made.queue, run, lambda: of_agent(agent_registry(made.config), "adr_writer"))
    assert made.queue.get(run.id).definition is None
