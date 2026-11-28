"""O que `workflows check` e o registry recusam num TOML de workflow, sem executar nada, e que o
workflow de exemplo e o de teste passam."""

import pytest
from typer.testing import CliRunner
from workers import CONFIG, GEN_CONFIG, worker_settings

from plataforma.api.app import create_app
from plataforma.cli import app
from plataforma.config import ConfigError
from plataforma.runtime import agent_registry, open_worker, workflow_registry
from plataforma.workflows.definition import WorkflowRegistry

AGENTS = agent_registry(CONFIG)
HEAD = """[workflow]
id = "w"
version = "1.0.0"
name = "Workflow"
description = "Faz algo."
"""


def step(step_id: str, agent: str, **fields: str) -> str:
    lines = ["", "[[steps]]", f'id = "{step_id}"', f'agent = "{agent}"']
    return "\n".join([*lines, *(f"{key} = {value}" for key, value in fields.items())]) + "\n"


DOR = step("dor", "definition_of_ready")
ADR = step("adr", "adr_writer")


def check(*args: str):
    return CliRunner().invoke(app, ["workflows", "check", *args])


def test_the_example_and_the_test_workflow_pass():
    result = check()

    assert result.exit_code == 0, result.output
    assert "issue_completa: ok (dor -> arquitetura -> adr -> diagramas -> dr)" in result.output
    [example] = workflow_registry(CONFIG, AGENTS)
    assert [s.agent for s in example.steps] == [
        "definition_of_ready",
        "solution_architect",
        "adr_writer",
        "architecture_diagrams",
        "dr_planner",
    ]
    assert str(example.steps[1].when) == "step.dor.overall in [pass]"
    [notes] = workflow_registry(GEN_CONFIG, agent_registry(GEN_CONFIG))
    assert notes.steps[1].inputs == ["primeira"]


INVALID = {
    "agente-inexistente": (
        HEAD + step("x", "nao_existe"),
        "w.toml: steps[0].agent: 'nao_existe' não é um agente de agents/",
    ),
    "id-de-passo-repetido": (HEAD + DOR + DOR, "w.toml: steps: Value error, id de passo repetido"),
    "when-fora-da-linguagem": (
        HEAD + DOR + step("adr", "adr_writer", when='"step.dor.overall == pass"'),
        "w.toml: steps.1.when: Value error, use `always` ou `step.<id>.<campo> in [valor, ...]`",
    ),
    "when-com-codigo": (
        HEAD + DOR + step("adr", "adr_writer", when="\"__import__('os').system('x')\""),
        "w.toml: steps.1.when: Value error, use `always`",
    ),
    "when-campo-desconhecido": (
        HEAD + DOR + step("adr", "adr_writer", when='"step.dor.verdict in [pass]"'),
        "w.toml: steps.1.when.field: Input should be 'overall' or 'status'",
    ),
    "when-passo-posterior": (
        HEAD + step("adr", "adr_writer", when='"step.dor.overall in [pass]"') + DOR,
        "w.toml: steps[0].when: 'dor' não é um passo anterior",
    ),
    "when-campo-que-o-passo-nao-produz": (
        HEAD + DOR + step("adr", "adr_writer", when='"step.dor.status in [applied]"'),
        "w.toml: steps[1].when: o passo 'dor' (evaluation) produz overall, não status",
    ),
    "when-valor-fora": (
        HEAD + ADR + step("dr", "dr_planner", when='"step.adr.status in [aplicada]"'),
        "w.toml: steps[1].when: aplicada fora de status (applied, expired, failed, rejected, "
        "stale)",
    ),
    "inputs-de-passo-que-nao-gera": (
        HEAD + DOR + step("adr", "adr_writer", inputs='["dor"]'),
        "w.toml: steps[1].inputs: o passo 'dor' não gera artefato",
    ),
    "inputs-de-passo-posterior": (
        HEAD + step("dr", "dr_planner", inputs='["adr"]') + ADR,
        "w.toml: steps[0].inputs: 'adr' não é um passo anterior",
    ),
    "inputs-para-agente-sem-contexto": (
        HEAD + ADR + step("sa", "solution_architect", inputs='["adr"]'),
        "w.toml: steps[1].inputs: o agente solution_architect não recebe páginas no contexto",
    ),
    "opcao-que-o-agente-nao-aceita": (
        HEAD + step("adr", "adr_writer", options="{ formato = 'curto' }"),
        "w.toml: steps[0].options.formato: Extra inputs are not permitted",
    ),
    "opcao-com-valor-invalido": (
        HEAD + step("d", "architecture_diagrams", options="{ diagram_kinds = ['pizza'] }"),
        "w.toml: steps[0].options.diagram_kinds.0: Input should be 'infra_cloud'",
    ),
    "chave-desconhecida": (
        HEAD + step("dor", "definition_of_ready", retry="3"),
        "w.toml: steps.0.retry: Extra inputs are not permitted",
    ),
    "on-fail-desconhecido": (
        HEAD + step("dor", "definition_of_ready", on_fail='"retry"'),
        "w.toml: steps.0.on_fail: Input should be 'stop' or 'continue'",
    ),
    "sem-passos": (HEAD, "w.toml: steps: Field required"),
}


@pytest.mark.parametrize(("text", "problem"), INVALID.values(), ids=INVALID.keys())
def test_the_check_and_the_registry_refuse_an_invalid_workflow(tmp_path, text, problem):
    (tmp_path / "w.toml").write_text(text, encoding="utf-8")

    result = check(str(tmp_path))

    assert result.exit_code == 2
    assert problem in result.output
    with pytest.raises(ConfigError, match="workflows inválidos"):
        WorkflowRegistry.load(tmp_path, AGENTS)


def test_the_id_must_be_the_file_name(tmp_path):
    (tmp_path / "outro.toml").write_text(HEAD + DOR, encoding="utf-8")

    result = check(str(tmp_path))

    assert result.exit_code == 2
    assert "outro.toml: workflow.id: 'w' difere do nome do arquivo (outro)" in result.output


def test_the_api_and_the_worker_do_not_start_with_an_invalid_workflow(tmp_path):
    (tmp_path / "w.toml").write_text(HEAD + step("x", "nao_existe"), encoding="utf-8")
    paths = CONFIG.paths.model_copy(update={"workflows_dir": tmp_path})
    config = CONFIG.model_copy(update={"paths": paths})
    settings = worker_settings("postgresql+psycopg://ninguem@127.0.0.1:1/nada")

    with pytest.raises(ConfigError, match="'nao_existe' não é um agente"):
        create_app(settings, config=config)
    with (
        pytest.raises(ConfigError, match="'nao_existe' não é um agente"),
        open_worker(settings, config, {}),
    ):
        pass


def test_a_missing_directory_is_refused(tmp_path):
    result = check(str(tmp_path / "nada"))

    assert result.exit_code == 2
    assert "diretório de workflows não encontrado" in result.output
