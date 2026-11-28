"""O que `agents check` e o registry recusam no workflow de um TOML de agente, sem executar nada,
e que nenhum TOML aponta para código fora do registro de Skills e roteadores."""

from pathlib import Path

import pytest
from test_agents import MODELS, check

from plataforma.agents import AgentRegistry
from plataforma.config import ConfigError

EVALUATE = {
    "load_issue": "jira.issue.read@1",
    "select_mandates": "mandates.select@1",
    "evaluate": "mandates.evaluate@1",
    "validate": "mandates.consolidate@1",
}
CHAIN = {
    "load_issue": "select_mandates",
    "select_mandates": "evaluate",
    "evaluate": "validate",
    "validate": "END",
}
GENERATE = {
    "load_context": "confluence.context.read@1",
    "draft": "artifact.generate.adr@1",
    "check_artifact": "artifact.check@1",
    "review_rules": "mandates.review_artifact@1",
    "open_proposal": "confluence.page.propose_publish@1",
    "await_approval": "core.approval@1",
    "publish": "confluence.page.publish@1",
}
PUBLISH = {
    "load_context": "draft",
    "draft": "check_artifact",
    "check_artifact": "review_rules",
    "review_rules": "open_proposal",
    "open_proposal": "await_approval",
    "await_approval": "publish",
    "publish": "END",
}
ROUTE = "mandates.route_overall@1"
EVERY_OUTCOME = {"pass": "END", "fail": "END", "inconclusive": "END"}


def toml_value(value) -> str:
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {toml_value(v)}" for k, v in value.items()) + " }"
    return f'"{value}"'


def agent_toml(nodes: dict, edges: dict, skills: list[str] | None = None) -> str:
    permitted = list(dict.fromkeys(nodes.values())) if skills is None else skills
    lines = [
        "[agent]",
        'id = "a"',
        'version = "1.0.0"',
        'name = "Agente"',
        'description = "Faz algo."',
        "",
        "[permissions]",
        "skills = [" + ", ".join(f'"{skill}"' for skill in permitted) + "]",
        "",
        "[prompt]",
        'role = "Você revisa."',
        "",
        "[workflow]",
        f'entrypoint = "{next(iter(nodes))}"',
        "",
        "[workflow.nodes]",
        *(f'{name} = "{skill}"' for name, skill in nodes.items()),
        "",
        "[workflow.edges]",
        *(f"{source} = {toml_value(target)}" for source, target in edges.items()),
    ]
    return "\n".join(lines) + "\n"


def without(mapping: dict, key: str) -> dict:
    return {k: v for k, v in mapping.items() if k != key}


def checked(directory: Path, text: str):
    (directory / "a.toml").write_text(text, encoding="utf-8")
    return check(str(directory))


INVALID = {
    "skill-fora-das-permissoes": (
        agent_toml(EVALUATE, CHAIN, list(EVALUATE.values())[:3]),
        "a.toml: workflow.nodes.validate: 'mandates.consolidate@1' não está em "
        "permissions.skills",
    ),
    "no-inalcancavel": (
        agent_toml({**EVALUATE, "solto": "mandates.select@1"}, {**CHAIN, "solto": "evaluate"}),
        "a.toml: workflow.nodes.solto: nó inalcançável a partir de entrypoint 'load_issue'",
    ),
    "caminho-sem-end": (
        agent_toml(EVALUATE, without(CHAIN, "validate")),
        "a.toml: workflow.edges.validate: o nó não tem aresta de saída; todo caminho precisa "
        "terminar em END",
    ),
    "ciclo": (
        agent_toml(EVALUATE, {**CHAIN, "validate": "select_mandates"}),
        "a.toml: workflow.edges: ciclo select_mandates -> evaluate -> validate -> "
        "select_mandates",
    ),
    "write-sem-aprovacao": (
        agent_toml(
            without(GENERATE, "await_approval"),
            {**without(PUBLISH, "await_approval"), "open_proposal": "publish"},
        ),
        "a.toml: workflow.nodes.publish: 'confluence.page.publish@1' tem efeito write e exige "
        "aprovação; ponha core.approval@1 antes dele em todo caminho",
    ),
    "write-sem-aprovacao-num-caminho": (
        agent_toml(
            GENERATE,
            {
                **PUBLISH,
                "open_proposal": {
                    "conditional": ROUTE,
                    "paths": {"pass": "await_approval", "fail": "publish", "inconclusive": "END"},
                },
            },
        ),
        "a.toml: workflow.nodes.publish: 'confluence.page.publish@1' tem efeito write",
    ),
    "tipos-incompativeis": (
        agent_toml(
            without(EVALUATE, "select_mandates"),
            {**without(CHAIN, "select_mandates"), "load_issue": "evaluate"},
        ),
        "a.toml: workflow.nodes.evaluate: 'mandates.evaluate@1' precisa de 'applicable' "
        "(list[Mandate]), e nem o input do run nem os nós antes dele, em todo caminho, o gravam",
    ),
    "resultado-do-run-ausente": (
        agent_toml({"load_issue": "jira.issue.read@1"}, {"load_issue": "END"}),
        "a.toml: workflow: o run chega a END sem 'evaluation' (Evaluation), que o resultado do "
        "run exige",
    ),
    "dois-geradores": (
        agent_toml(
            {**GENERATE, "again": "artifact.generate.dr@1"},
            {**PUBLISH, "draft": "again", "again": "check_artifact"},
        ),
        "a.toml: workflow.nodes: mais de um nó gera artefato (draft, again)",
    ),
    "resultado-do-roteador-sem-destino": (
        agent_toml(
            EVALUATE, {**CHAIN, "validate": {"conditional": ROUTE, "paths": {"pass": "END"}}}
        ),
        "a.toml: workflow.edges.validate.paths: faltam fail, inconclusive, resultados de "
        "mandates.route_overall@1",
    ),
}


@pytest.mark.parametrize(("text", "message"), INVALID.values(), ids=list(INVALID))
def test_the_check_and_the_registry_refuse_an_invalid_workflow(tmp_path, text, message):
    result = checked(tmp_path, text)

    assert result.exit_code == 2
    assert message in result.output, result.output
    with pytest.raises(ConfigError, match="agentes inválidos"):
        AgentRegistry.load(tmp_path, MODELS)


def test_a_conditional_workflow_with_registered_skills_and_router_passes(tmp_path):
    routed = {**CHAIN, "validate": {"conditional": ROUTE, "paths": EVERY_OUTCOME}}

    result = checked(tmp_path, agent_toml(EVALUATE, routed))

    errors = [line for line in result.output.splitlines() if line.startswith("erro:")]
    assert errors == ["erro: a: sem teto de gasto em [budget] daily_usd do platform.toml"], (
        "o workflow passa; só o agente de teste não tem teto"
    )
    assert AgentRegistry.load(tmp_path, MODELS).get("a").flow == "evaluation"


OUTSIDE = {
    "funcao-python": (
        "plataforma.evaluation.graph.load_issue",
        "a.toml: workflow.nodes.load_issue: String should match pattern",
    ),
    "funcao-python-com-versao": (
        "plataforma.evaluation.graph.load_issue@1",
        "a.toml: workflow.nodes.load_issue: 'plataforma.evaluation.graph.load_issue@1' não é "
        "uma Skill do registro",
    ),
    "modulo-e-atributo": ("os:system", "a.toml: workflow.nodes.load_issue: String should match"),
    "skill-inventada": (
        "jira.issue.delete@1",
        "a.toml: workflow.nodes.load_issue: 'jira.issue.delete@1' não é uma Skill do registro",
    ),
}


@pytest.mark.parametrize(("target", "message"), OUTSIDE.values(), ids=list(OUTSIDE))
def test_no_toml_can_point_a_node_at_code_outside_the_registry(tmp_path, target, message):
    nodes = {**EVALUATE, "load_issue": target}

    result = checked(tmp_path, agent_toml(nodes, CHAIN, [*EVALUATE.values(), target]))

    assert result.exit_code == 2
    assert message in result.output, result.output


def test_a_permission_outside_the_registry_is_refused(tmp_path):
    result = checked(tmp_path, agent_toml(EVALUATE, CHAIN, [*EVALUATE.values(), "os.system@1"]))

    assert result.exit_code == 2
    assert "a.toml: permissions.skills: 'os.system@1' não é uma Skill do registro" in (
        result.output
    )


def test_a_router_outside_the_registry_is_refused(tmp_path):
    routed = {
        **CHAIN,
        "validate": {"conditional": "plataforma.runtime.clock@1", "paths": EVERY_OUTCOME},
    }

    result = checked(tmp_path, agent_toml(EVALUATE, routed))

    assert result.exit_code == 2
    assert (
        "a.toml: workflow.edges.validate.conditional: 'plataforma.runtime.clock@1' não é um "
        "roteador do registro" in result.output
    )
