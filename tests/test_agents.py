from pathlib import Path
from typing import get_args

import pytest
import yaml
from typer.testing import CliRunner

from plataforma.agents import INPUTS, JOBS, AgentInput, AgentNotFoundError, AgentRegistry, Flow
from plataforma.cli import app
from plataforma.config import ConfigError, ModelsConfig
from plataforma.factory import FLOWS

ROOT = Path(__file__).resolve().parents[1]
MODELS = ModelsConfig(evaluation="avaliacao-padrao", direct={"avaliacao-padrao": "claude-x"})
TOML = """\
id = "{id}"
name = "Agente"
description = "Faz algo."
flow = "{flow}"
input = "issue"
proposals = true
{extra}
[prompt]
role = "Você revisa."
"""


def write(directory: Path, name: str, *, agent_id: str = "", flow: str = "evaluation", extra=""):
    text = TOML.format(id=agent_id or name, flow=flow, extra=extra)
    (directory / f"{name}.toml").write_text(text, encoding="utf-8")


def check(*args: str):
    return CliRunner().invoke(app, ["agents", "check", *args])


def test_repo_agents_pass_the_check():
    result = check(str(ROOT / "agents"))

    assert result.exit_code == 0, result.output
    assert "solution_architect: ok (evaluation, suite solution_architect-smoke)" in result.output


def test_registry_loads_solution_architect_with_the_same_name_and_description_as_before():
    registry = AgentRegistry.load(ROOT / "agents", MODELS)

    agent = registry.get("solution_architect")
    assert (agent.name, agent.flow, agent.input, agent.proposals) == (
        "Arquiteto de Soluções",
        "evaluation",
        "issue",
        True,
    )
    assert agent.description == (
        "Avalia uma issue do Jira contra os Mandates aplicáveis, sem escrever no Jira."
    )
    with pytest.raises(AgentNotFoundError):
        registry.get("nada")


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ([("a", {"extra": "temperatura = 0.2"})], "a.toml: temperatura: Extra inputs"),
        ([("a", {"flow": "chat"})], "a.toml: flow: Input should be 'evaluation'"),
        ([("a", {"agent_id": "b"})], "a.toml: id: 'b' difere do nome do arquivo (a)"),
        ([("a", {}), ("b", {"agent_id": "a"})], "b.toml: id: 'a' duplicado; já definido em"),
        ([("a", {"extra": '[model]\nalias = "nenhum"'})], "a.toml: model.alias: 'nenhum' não é"),
    ],
    ids=["campo-desconhecido", "flow-desconhecido", "id-diferente", "id-duplicado", "alias"],
)
def test_check_refuses_invalid_toml_naming_file_and_field(tmp_path, files, message):
    for name, fields in files:
        write(tmp_path, name, **fields)

    result = check(str(tmp_path))

    assert result.exit_code == 2
    assert message in result.output
    with pytest.raises(ConfigError, match="agentes inválidos"):
        AgentRegistry.load(tmp_path, MODELS)


def test_check_only_warns_about_a_suite_missing_from_the_seed(tmp_path):
    write(tmp_path, "a", extra='suite = "a-smoke"')

    result = check(str(tmp_path), "--seed-dir", str(ROOT / "eval" / "seed"))

    assert result.exit_code == 0, result.output
    assert "aviso: a: suite: 'a-smoke' não está em" in result.output


def test_check_refuses_an_empty_directory(tmp_path):
    result = check(str(tmp_path))

    assert result.exit_code == 2
    assert "nenhum agente" in result.output


def test_factory_has_a_builder_for_every_flow_the_toml_accepts():
    assert set(FLOWS) == set(get_args(Flow))
    assert set(JOBS) == set(get_args(Flow))
    assert set(INPUTS) == set(get_args(AgentInput))


def test_a_generation_agent_loads_but_the_check_wants_its_destination():
    directory = ROOT / "tests" / "fixtures" / "agentes_geracao"
    agent = AgentRegistry.load(directory, MODELS).get("gerador_teste")

    result = check(str(directory))

    assert (agent.flow, agent.input) == ("generation", "issue_with_options")
    assert result.exit_code == 2
    assert "gerador_teste: flow generation sem destino em [generation.destinations." in (
        result.output
    )


def test_ci_runs_the_agents_check_before_lint_and_tests():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))

    backend = [step.get("run") for step in workflow["jobs"]["backend"]["steps"]]
    web = [step.get("run") for step in workflow["jobs"]["web"]["steps"]]
    assert backend[-3:] == ["uv run plataforma agents check", "uv run ruff check", "uv run pytest"]
    assert workflow["jobs"]["backend"]["services"]["postgres"]["image"] == "postgres:17"
    assert web[-5:] == [
        "npm run check:api",
        "npm run typecheck",
        "npm run lint",
        "npm test",
        "npm run build",
    ]
