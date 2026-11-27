"""O gate do gabarito mede o workflow do TOML do agente: dois TOMLs do mesmo agente gerador, um
com artifact.check@1 e outro sem, dão gates diferentes para o mesmo caso."""

from datetime import UTC, datetime

import pytest
from builders import mandate, snapshot, sqlite_engine
from workers import GEN_CONFIG, GENERATOR

from plataforma.agents import AgentDefinition, check_definition
from plataforma.domain import DomainError
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.mandates import StaticCatalog
from plataforma.gabarito.measure import AgentMeasure
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.gabarito.types import Suite, Thresholds
from plataforma.generation.fake import FakeGenerator
from plataforma.generation.ports import Generated
from plataforma.runtime import agent_registry

AGENT = agent_registry(GEN_CONFIG).get(GENERATOR)
RULE = mandate("NOTA-001", fields=("resumo",), agents=(GENERATOR,))
SUITE = Suite(
    id="nota-smoke",
    name="Nota",
    agent_id=GENERATOR,
    owners=["ana"],
    mandate_ids=[RULE.id],
    thresholds=Thresholds(
        max_false_fail_rate=0, max_false_pass_rate=0, max_inconclusive_rate=0, min_cases=1
    ),
)


class BlankSummary(FakeGenerator):
    """A nota com o resumo em branco, que artifact.check@1 recusa."""

    def generate(self, context, options):
        artifact, usage = super().generate(context, options)
        return Generated(artifact.model_copy(update={"resumo": " "}), usage)


def without_check(agent: AgentDefinition) -> AgentDefinition:
    data = agent.model_dump()
    workflow = data["workflow"]
    del workflow["nodes"]["check_artifact"], workflow["edges"]["check_artifact"]
    workflow["edges"]["draft"] = "review_rules"
    return AgentDefinition.model_validate(data)


@pytest.fixture
def service(tmp_path):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")),
        StaticCatalog([RULE]),
        clock=lambda: datetime(2026, 11, 27, 12, tzinfo=UTC),
    )
    service.create_suite("ana", SUITE)
    service.update_suite("ana", SUITE.id, {"status": "active"})
    case = service.add_case("ana", SUITE.id, snapshot("PSR-1", summary="Migrar"), [])
    service.transition_case("ana", case.id, "accept")
    service.label("ana", case.id, RULE.id, "fail", "o resumo está em branco")
    return service


def test_the_gate_runs_the_nodes_of_the_agent_toml(service):
    variant = without_check(AGENT)
    assert check_definition(variant) == []

    with pytest.raises(DomainError, match="resumo: vazio"):
        service.run_suite(SUITE.id, AgentMeasure(AGENT, HeuristicEvaluator(), BlankSummary()), None)
    run = service.run_suite(
        SUITE.id, AgentMeasure(variant, HeuristicEvaluator(), BlankSummary()), None
    )

    [result] = run.results
    assert (result.predicted.status, result.outcome) == ("fail", "correct")
    assert run.metrics.gate.passed
