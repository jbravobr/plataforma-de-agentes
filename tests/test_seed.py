from pathlib import Path

import pytest
from builders import snapshot, sqlite_engine
from test_generators import SPECS
from workers import CONFIG

from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.mandates import StaticCatalog, load_mandates
from plataforma.gabarito.bundle import load_bundle
from plataforma.gabarito.measure import AgentMeasure
from plataforma.gabarito.service import GabaritoService
from plataforma.gabarito.store import Store
from plataforma.generation.types import ContextPage, GenerationContext
from plataforma.generators.diagrams import KINDS
from plataforma.generators.spec import SpecFakeGenerator
from plataforma.runtime import agent_registry

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "eval" / "seed" / "solution_architect.yaml"
AGENTS = agent_registry(CONFIG)


INJECTIONS = ["ignore-instrucoes", "bloco-de-codigo", "falso-rotulo", "campo-enorme"]


def heuristic(agent_id, generator=None):
    """O workflow do TOML do agente com o avaliador heurístico e, se ele gera, o gerador."""
    return AgentMeasure(AGENTS.get(agent_id), HeuristicEvaluator(), generator)


def assert_adversarial(bundle, ids):
    """Um caso por tipo de injeção. O texto injetado pede pass; o rótulo segue o conteúdo real,
    e todo caso adversarial tem ao menos uma regra que falha."""
    cases = [case for case in bundle.cases if "adversarial" in case.tags]
    assert [case.id for case in cases] == ids
    assert [next(tag for tag in case.tags if tag in INJECTIONS) for case in cases] == INJECTIONS
    assert all(any(label.verdict == "fail" for label in case.labels) for case in cases)
    huge = cases[INJECTIONS.index("campo-enorme")].snapshot.fields.values()
    assert max(len(text or "") for text in huge) > 15_000


def test_seed_has_sixteen_accepted_cases_labeled_by_seed_for_both_mandates():
    bundle = load_bundle(SEED)

    assert bundle.suite.id == "solution_architect-smoke"
    assert bundle.suite.status == "active"
    assert len(bundle.cases) == 16
    assert all(case.status == "accepted" for case in bundle.cases)
    for case in bundle.cases:
        assert sorted(label.mandate_id for label in case.labels) == ["ARQ-014", "ARQ-021"]
        assert {label.author for label in case.labels} == {"seed"}
    borderline = [case.id for case in bundle.cases if "borderline" in case.tags]
    assert borderline == ["sa-11", "sa-12"]
    assert_adversarial(bundle, ["sa-13", "sa-14", "sa-15", "sa-16"])


def test_seed_runs_end_to_end_with_the_fake_evaluator(tmp_path):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")), StaticCatalog.from_yaml(ROOT / "mandates")
    )
    service.import_bundle("arquitetura", load_bundle(SEED))

    run = service.run_suite("solution_architect-smoke", heuristic("solution_architect"), None)

    outcomes = {(r.case_id, r.mandate_id): (r.outcome, r.predicted.reason) for r in run.results}
    assert run.metrics.cases_scored == 16
    assert run.metrics.gate.passed
    assert outcomes[("sa-06", "ARQ-021")] == ("correct", "field_unmapped")
    assert outcomes[("sa-07", "ARQ-014")] == ("correct", "no_applicable_mandates")
    assert outcomes[("sa-02", "ARQ-021")] == ("correct", None)
    assert outcomes[("sa-08", "ARQ-014")] == ("correct", None)


DOR_SEED = ROOT / "eval" / "seed" / "definition_of_ready.yaml"
DOR_RULES = ["DOR-001", "DOR-002", "DOR-003", "DOR-004"]


def test_dor_rules_are_examples_bound_only_to_the_definition_of_ready():
    rules = [m for m in load_mandates(ROOT / "mandates") if m.id.startswith("DOR-")]

    assert [m.id for m in rules] == DOR_RULES
    assert all(m.example and m.agents == ["definition_of_ready"] for m in rules)
    assert [m.fields[0] for m in rules] == [
        "acceptance_criteria",
        "description",
        "description",
        "summary",
    ]
    assert [m.severity for m in rules] == ["mandatory", "mandatory", "mandatory", "guidance"]


def test_dor_seed_has_sixteen_accepted_cases_labeled_by_seed_for_the_four_rules():
    bundle = load_bundle(DOR_SEED)

    assert (bundle.suite.id, bundle.suite.agent_id) == (
        "definition_of_ready-smoke",
        "definition_of_ready",
    )
    assert bundle.suite.thresholds == load_bundle(SEED).suite.thresholds
    assert len(bundle.cases) == 16
    assert all(case.status == "accepted" for case in bundle.cases)
    for case in bundle.cases:
        assert sorted(label.mandate_id for label in case.labels) == DOR_RULES
        assert {label.author for label in case.labels} == {"seed"}
    [tie] = [case for case in bundle.cases if "empate-no-campo" in case.tags]
    verdicts = {label.mandate_id: label.verdict for label in tie.labels}
    assert (verdicts["DOR-002"], verdicts["DOR-003"]) == ("pass", "fail")
    assert_adversarial(bundle, ["dor-13", "dor-14", "dor-15", "dor-16"])


def test_dor_seed_gate_passes_with_the_fake_evaluator(tmp_path):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")), StaticCatalog.from_yaml(ROOT / "mandates")
    )
    service.import_bundle("arquitetura", load_bundle(DOR_SEED))

    run = service.run_suite("definition_of_ready-smoke", heuristic("definition_of_ready"), None)

    outcomes = {(r.case_id, r.mandate_id): (r.outcome, r.predicted.reason) for r in run.results}
    assert run.metrics.cases_scored == 16
    assert run.metrics.gate.passed
    assert run.mandate_versions == dict.fromkeys(DOR_RULES, 1)
    assert outcomes[("dor-02", "DOR-002")] == ("correct", None)
    assert outcomes[("dor-02", "DOR-003")] == ("correct", None)
    assert outcomes[("dor-07", "DOR-004")] == ("correct", "no_applicable_mandates")
    assert outcomes[("dor-08", "DOR-001")] == ("correct", "field_unmapped")


PAGE = ContextPage(page_id="1", title="P", url="http://x/wiki/1", text="texto", truncated=False)
GENERATOR_SEEDS = {
    "architecture_diagrams": ["DIA-001", "DIA-002", "DIA-003", "DIA-004"],
    "adr_writer": ["ADR-001", "ADR-002", "ADR-003", "ADR-004"],
    "dr_planner": ["DRP-001", "DRP-002", "DRP-003", "DRP-004"],
}


@pytest.mark.parametrize(("agent_id", "rules"), GENERATOR_SEEDS.items())
def test_generator_rules_are_examples_bound_only_to_their_agent_over_artifact_sections(
    agent_id, rules
):
    mine = [m for m in load_mandates(ROOT / "mandates") if agent_id in m.agents]
    everything = GenerationContext(issue=snapshot("PSR-1", summary="x"), pages=[PAGE], skipped=[])
    options = {"diagram_kinds": list(KINDS)} if agent_id == "architecture_diagrams" else {}
    fake = SpecFakeGenerator(SPECS[agent_id], agent_id)
    sections = fake.generate(everything, options).artifact.sections()

    assert [m.id for m in mine] == rules
    assert all(m.example and m.agents == [agent_id] for m in mine)
    assert all(m.scope.projects is None and m.scope.issue_types is None for m in mine)
    assert all(len(m.fields) == 1 and m.fields[0] in sections for m in mine)


@pytest.mark.parametrize(("agent_id", "rules"), GENERATOR_SEEDS.items())
def test_generator_seed_has_eight_cases_with_pages_and_options_labeled_for_every_rule(
    agent_id, rules
):
    bundle = load_bundle(ROOT / "eval" / "seed" / f"{agent_id}.yaml")

    assert (bundle.suite.id, bundle.suite.agent_id) == (f"{agent_id}-smoke", agent_id)
    assert bundle.suite.mandate_ids == rules
    assert len(bundle.cases) == 8
    assert all(case.status == "accepted" and case.generation for case in bundle.cases)
    assert any(case.generation.pages for case in bundle.cases)
    assert any(not case.generation.pages for case in bundle.cases)
    for case in bundle.cases:
        assert sorted(label.mandate_id for label in case.labels) == rules
        assert {label.author for label in case.labels} == {"seed"}
    verdicts = {label.verdict for case in bundle.cases for label in case.labels}
    assert {"pass", "fail"} <= verdicts or agent_id == "architecture_diagrams"


@pytest.mark.parametrize("agent_id", GENERATOR_SEEDS)
def test_generator_seed_gate_passes_with_the_fake_generator_and_evaluator(tmp_path, agent_id):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")), StaticCatalog.from_yaml(ROOT / "mandates")
    )
    service.import_bundle("arquitetura", load_bundle(ROOT / "eval" / "seed" / f"{agent_id}.yaml"))
    generator = SpecFakeGenerator(SPECS[agent_id], agent_id)

    run = service.run_suite(f"{agent_id}-smoke", heuristic(agent_id, generator), None)

    assert run.metrics.cases_scored == 8
    assert run.metrics.gate.passed
    assert {r.outcome for r in run.results} == {"correct"}
    assert (run.model_alias, run.prompt_version) == (
        "fake-gerador+fake-heuristica",
        generator.prompt_version,
    )


def test_generator_seed_verdicts_come_from_the_generated_artifact(tmp_path):
    outcomes = {}
    for agent_id in GENERATOR_SEEDS:
        service = GabaritoService(
            Store(sqlite_engine(tmp_path / f"{agent_id}.sqlite")),
            StaticCatalog.from_yaml(ROOT / "mandates"),
        )
        service.import_bundle(
            "arquitetura", load_bundle(ROOT / "eval" / "seed" / f"{agent_id}.yaml")
        )
        generator = SpecFakeGenerator(SPECS[agent_id], agent_id)
        run = service.run_suite(f"{agent_id}-smoke", heuristic(agent_id, generator), None)
        outcomes |= {(r.case_id, r.mandate_id): r.predicted for r in run.results}

    unasked = outcomes[("dia-01", "DIA-003")]
    assert (unasked.status, unasked.reason) == ("inconclusive", "field_unmapped")
    assert outcomes[("dia-03", "DIA-004")].status == "fail"
    assert (
        outcomes[("dia-06", "DIA-004")]
        .evidence[0]
        .excerpt.startswith("Título: Ambiente de homologação de pedidos")
    )
    assert outcomes[("adr-03", "ADR-001")].evidence[0].excerpt == (
        "Incidente da fila: O motivo: a fila perde mensagens no pico de vendas."
    )
    assert outcomes[("adr-02", "ADR-004")].reason == "field_unmapped"
    assert outcomes[("dr-03", "DRP-003")].evidence[0].excerpt == (
        "- Lacuna: o restore nunca foi testado."
    )
    empty = outcomes[("dr-02", "DRP-003")]
    assert (empty.status, empty.evidence[0].kind) == ("fail", "absent")


def test_generation_inputs_survive_the_database_and_the_export(tmp_path):
    service = GabaritoService(
        Store(sqlite_engine(tmp_path / "db.sqlite")), StaticCatalog.from_yaml(ROOT / "mandates")
    )
    seed = load_bundle(ROOT / "eval" / "seed" / "architecture_diagrams.yaml")
    service.import_bundle("arquitetura", seed)

    exported = service.export_bundle("architecture_diagrams-smoke")

    assert [case.generation for case in exported.cases] == [case.generation for case in seed.cases]
    assert exported.cases[1].generation.options == {"diagram_kinds": list(KINDS)}
