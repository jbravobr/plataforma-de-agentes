"""O motor dos workflows: o que `check_workflow` recusa e o grafo que `compile_workflow` monta."""

from uuid import uuid4

import pytest

from plataforma.evaluation.graph import EVALUATION, EvaluationOutput, IssueKeyInput
from plataforma.proposals.graph import PROPOSAL, SourceInput
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import (
    APPROVAL,
    Contract,
    NoFields,
    RouterSpec,
    SkillSpec,
    Workflow,
    check_workflow,
    compile_workflow,
)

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


def problems(nodes, edges, *, entrypoint="load_issue", permitted=None, skills=SKILLS, end=NoFields):
    workflow = Workflow(entrypoint=entrypoint, nodes=nodes, edges=edges)
    return check_workflow(
        workflow,
        permitted=set(nodes.values()) if permitted is None else permitted,
        skills=skills,
        routers=ROUTERS,
        start=IssueKeyInput,
        end=end,
    )


def test_the_platform_workflows_pass_the_check():
    assert problems(EVALUATE, CHAIN, end=EvaluationOutput) == []
    assert (
        check_workflow(
            PROPOSAL,
            permitted=set(PROPOSAL.nodes.values()),
            skills=SKILLS,
            routers=ROUTERS,
            start=SourceInput,
        )
        == []
    )
    assert EVALUATION.nodes == EVALUATE and EVALUATION.edges == CHAIN


ROUTED = {
    **CHAIN,
    "validate": {
        "conditional": "mandates.route_overall@1",
        "paths": {"pass": "END", "fail": "END", "inconclusive": "END"},
    },
}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            {"nodes": {**EVALUATE, "evaluate": "os.system@1"}},
            "workflow.nodes.evaluate: 'os.system@1' não é uma Skill do registro",
        ),
        (
            {"permitted": set(EVALUATE.values()) - {"mandates.evaluate@1"}},
            "workflow.nodes.evaluate: 'mandates.evaluate@1' não está em permissions.skills",
        ),
        (
            {"entrypoint": "inicio"},
            "workflow.entrypoint: 'inicio' não é um nó de workflow.nodes",
        ),
        (
            {"edges": {**CHAIN, "evaluate": "consolidar"}},
            "workflow.edges.evaluate: destino 'consolidar' não é um nó de workflow.nodes nem END",
        ),
        (
            {"edges": {**CHAIN, "fantasma": "END"}},
            "workflow.edges.fantasma: 'fantasma' não é um nó de workflow.nodes",
        ),
        (
            {"edges": {k: v for k, v in CHAIN.items() if k != "validate"}},
            "workflow.edges.validate: o nó não tem aresta de saída; todo caminho precisa "
            "terminar em END",
        ),
        (
            {"edges": {**CHAIN, "select_mandates": "validate"}},
            "workflow.nodes.evaluate: nó inalcançável a partir de entrypoint 'load_issue'",
        ),
        (
            {"edges": {**CHAIN, "validate": "select_mandates"}},
            "workflow.edges: ciclo select_mandates -> evaluate -> validate -> select_mandates",
        ),
        (
            {"edges": {**ROUTED, "validate": {**ROUTED["validate"], "conditional": "x.y@1"}}},
            "workflow.edges.validate.conditional: 'x.y@1' não é um roteador do registro",
        ),
        (
            {"edges": {**ROUTED, "validate": {**ROUTED["validate"], "paths": {"pass": "END"}}}},
            "workflow.edges.validate.paths: faltam fail, inconclusive, resultados de "
            "mandates.route_overall@1",
        ),
        (
            {
                "edges": {
                    **ROUTED,
                    "validate": {
                        **ROUTED["validate"],
                        "paths": {**ROUTED["validate"]["paths"], "talvez": "END"},
                    },
                }
            },
            "workflow.edges.validate.paths.talvez: mandates.route_overall@1 não devolve 'talvez'",
        ),
        (
            {"edges": {**CHAIN, "select_mandates": "validate", "evaluate": "END"}},
            "workflow.nodes.evaluate: nó inalcançável",
        ),
    ],
    ids=[
        "skill-fora-do-registro",
        "skill-fora-das-permissoes",
        "entrypoint-desconhecido",
        "aresta-para-no-desconhecido",
        "aresta-de-no-desconhecido",
        "caminho-sem-end",
        "no-inalcancavel",
        "ciclo",
        "roteador-desconhecido",
        "resultado-sem-destino",
        "resultado-que-o-roteador-nao-devolve",
        "no-inalcancavel-com-saida",
    ],
)
def test_check_refuses_naming_the_field(change, expected):
    arguments = {"nodes": EVALUATE, "edges": CHAIN, **change}

    found = problems(**arguments)

    assert any(problem.startswith(expected) for problem in found), found


GENERATE = {
    "load_context": "confluence.context.read@1",
    "draft": "artifact.generate.adr@1",
    "check_artifact": "artifact.check@1",
    "review_rules": "mandates.review_artifact@1",
    "open_proposal": "confluence.page.propose_publish@1",
    "await_approval": APPROVAL.id,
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


def generation(nodes, edges, entrypoint="load_context"):
    workflow = Workflow(entrypoint=entrypoint, nodes=nodes, edges=edges)
    return check_workflow(
        workflow,
        permitted=set(nodes.values()),
        skills=SKILLS,
        routers=ROUTERS,
        start=IssueKeyInput,
    )


def test_the_generation_workflow_passes():
    assert generation(GENERATE, PUBLISH) == []


def test_a_write_skill_reachable_without_approval_is_refused():
    skipped = {**PUBLISH, "open_proposal": "publish"}
    skipped.pop("await_approval")
    nodes = {name: skill for name, skill in GENERATE.items() if name != "await_approval"}

    assert generation(nodes, skipped) == [
        "workflow.nodes.publish: 'confluence.page.publish@1' tem efeito write e exige "
        "aprovação; ponha core.approval@1 antes dele em todo caminho"
    ]


def test_a_write_skill_needs_approval_on_every_path_not_on_one():
    nodes = {**EVALUATE, **GENERATE}
    edges = {
        **CHAIN,
        **PUBLISH,
        "validate": {
            "conditional": "mandates.route_overall@1",
            "paths": {"pass": "END", "fail": "load_context", "inconclusive": "publish"},
        },
    }

    found = problems(nodes, edges)

    assert "workflow.nodes.publish: 'confluence.page.publish@1' tem efeito write" in found[0]


def test_an_input_that_no_earlier_node_writes_is_refused():
    found = generation(
        {"check_artifact": "artifact.check@1"}, {"check_artifact": "END"}, "check_artifact"
    )

    assert found == [
        "workflow.nodes.check_artifact: 'artifact.check@1' precisa de 'artifact' "
        "(dict[str, Any]), e nem o input do run nem os nós antes dele, em todo caminho, o gravam"
    ]


def test_an_input_written_on_only_one_branch_does_not_arrive():
    nodes = {**EVALUATE, "decide": "mandates.consolidate@1"}
    edges = {
        **CHAIN,
        "select_mandates": {
            "conditional": "mandates.route_overall@1",
            "paths": {"pass": "evaluate", "fail": "decide", "inconclusive": "decide"},
        },
        "evaluate": "decide",
        "decide": "END",
    }
    nodes.pop("validate")
    edges.pop("validate")

    found = problems(nodes, edges)

    assert (
        "workflow.edges.select_mandates: 'mandates.route_overall@1' precisa de 'evaluation' "
        "(Evaluation), que não chega a esta aresta" in found
    )
    assert any(
        p.startswith("workflow.nodes.decide: 'mandates.consolidate@1' precisa de 'sent'")
        for p in found
    )


def test_the_result_the_run_needs_must_reach_end():
    found = problems(
        {"load_issue": "jira.issue.read@1"}, {"load_issue": "END"}, end=EvaluationOutput
    )

    assert found == [
        "workflow: o run chega a END sem 'evaluation' (Evaluation), que o resultado do run exige"
    ]


class Text(Contract):
    snapshot: str


def test_two_types_for_the_same_key_are_incompatible():
    writer = SkillSpec(
        id="teste.texto@1",
        purpose="Grava snapshot como texto.",
        owner="teste",
        input=NoFields,
        output=Text,
        effect="read",
        node=lambda _context: lambda _state: {},
    )
    skills = {**SKILLS, writer.id: writer}

    found = problems(
        {"load_issue": writer.id, "select_mandates": "mandates.select@1"},
        {"load_issue": "select_mandates", "select_mandates": "END"},
        skills=skills,
    )

    assert found == [
        "workflow.nodes.select_mandates: mandates.select@1 usa 'snapshot' como IssueSnapshot, "
        "mas teste.texto@1 usa como str"
    ]


class Verdict(Contract):
    veredito: str


class End(Contract):
    fim: str


def finish(text: str) -> SkillSpec:
    return SkillSpec(
        id=f"teste.{text}@1",
        purpose=text,
        owner="teste",
        input=NoFields,
        output=End,
        effect="read",
        node=lambda _context: lambda _state: {"fim": text},
    )


ROUTE = RouterSpec(
    id="teste.veredito@1",
    purpose="Segue pelo veredito do input.",
    owner="teste",
    input=Verdict,
    outcomes=("pass", "fail"),
    route=lambda state: state["veredito"],
)


@pytest.mark.parametrize(("verdict", "end"), [("pass", "passou"), ("fail", "falhou")])
def test_a_conditional_edge_follows_the_registered_router(verdict, end):
    skills = {spec.id: spec for spec in (finish("aceita"), finish("passou"), finish("falhou"))}
    workflow = Workflow(
        entrypoint="decide",
        nodes={"decide": "teste.aceita@1", "ok": "teste.passou@1", "nok": "teste.falhou@1"},
        edges={
            "decide": {"conditional": ROUTE.id, "paths": {"pass": "ok", "fail": "nok"}},
            "ok": "END",
            "nok": "END",
        },
    )
    arguments = {"skills": skills, "routers": {ROUTE.id: ROUTE}, "start": Verdict}
    assert check_workflow(workflow, permitted=set(skills), **arguments) == []
    graph = compile_workflow(workflow, None, checkpointer=None, **arguments)

    final = graph.invoke({"veredito": verdict}, {"configurable": {"thread_id": uuid4().hex}})

    assert final == {"veredito": verdict, "fim": end}
