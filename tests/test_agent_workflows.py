"""Os agentes reescritos com nodes e edges fazem o que os templates `flow` faziam: o workflow de
cada agente de avaliação dá, caso a caso do gabarito, a mesma avaliação que o gabarito mede, e os
geradores têm a sequência de nós de antes."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from builders import TODAY, ports
from workers import CONFIG

from plataforma.evaluation.graph import EVALUATION, run_evaluation
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.evaluation.ports import SnapshotIssueSource
from plataforma.factory import build_agent_graph
from plataforma.gabarito.bundle import load_bundle
from plataforma.ports import RunContext
from plataforma.runtime import agent_registry

AGENTS = agent_registry(CONFIG)
CATALOG = StaticCatalog.from_yaml(CONFIG.paths.mandates_dir)
GENERATION_NODES = [
    "load_context",
    "draft",
    "check_artifact",
    "review_rules",
    "open_proposal",
    "await_approval",
    "publish",
]
"""Os nós do template `generation` da fase 5.5, na ordem."""


@pytest.mark.parametrize("agent_id", ["solution_architect", "definition_of_ready"])
def test_the_agent_workflow_gives_the_evaluation_the_gate_measures_on_every_seed_case(agent_id):
    agent = AGENTS.get(agent_id)
    cases = load_bundle(CONFIG.paths.agents_dir.parent / "eval" / "seed" / f"{agent_id}.yaml")
    assert agent.workflow == EVALUATION
    for case in cases.cases:
        source = SnapshotIssueSource([case.snapshot])
        given = ports(
            sources=lambda _user, source=source: source,
            evaluators={agent_id: HeuristicEvaluator()},
            catalog=CATALOG,
        )
        context = RunContext(agent, SimpleNamespace(requested_by=uuid4()), given, TODAY)
        graph = build_agent_graph(agent, context, None)

        final = graph.invoke(
            {"issue_key": case.snapshot.issue_key}, {"configurable": {"thread_id": case.id}}
        )

        assert final["evaluation"] == run_evaluation(
            case.snapshot.issue_key,
            source=source,
            evaluator=HeuristicEvaluator(),
            catalog=CATALOG.active(TODAY, agent_id),
            today=TODAY,
        ), case.id
        assert final["snapshot"] == case.snapshot


@pytest.mark.parametrize(
    ("agent_id", "generator"),
    [
        ("architecture_diagrams", "artifact.generate.diagrams@1"),
        ("adr_writer", "artifact.generate.adr@1"),
        ("dr_planner", "artifact.generate.dr@1"),
    ],
)
def test_the_generators_keep_the_nodes_of_the_generation_template(agent_id, generator):
    workflow = AGENTS.get(agent_id).workflow

    assert list(workflow.nodes) == GENERATION_NODES
    assert workflow.entrypoint == GENERATION_NODES[0]
    assert [workflow.edges[name] for name in GENERATION_NODES] == [*GENERATION_NODES[1:], "END"]
    assert workflow.nodes["draft"] == generator
