"""A regra diz a quais agentes vale: só entra na avaliação, no gabarito e nas propostas deles."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from builders import TODAY, mandate, ports, snapshot
from sqlalchemy import select, text
from workers import AGENT_IDS, CONFIG

from plataforma.agents import AgentDefinition, AgentRegistry
from plataforma.db import alembic_config, make_engine
from plataforma.domain import DomainError
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.mandates import StaticCatalog, load_mandates
from plataforma.evaluation.ports import SnapshotIssueSource
from plataforma.factory import build_agent_graph
from plataforma.jira.fields import load_fields_config
from plataforma.mandates.repository import Mandates
from plataforma.mandates.rules import IncompleteMandateError, UnknownAgentError
from plataforma.mandates.store import MandateRow
from plataforma.mandates.types import MandateDraft
from plataforma.ports import RunContext
from plataforma.proposals.service import ProposalService

T0 = datetime(2026, 11, 27, 12, tzinfo=UTC)
SA = "solution_architect"


def agent(agent_id: str, proposals: bool = True) -> AgentDefinition:
    return AgentDefinition(
        id=agent_id,
        name=agent_id,
        description="teste",
        flow="evaluation",
        input="issue",
        proposals=proposals,
        prompt={"role": "Você avalia."},
    )


def used_by(agent_id: str, catalog: StaticCatalog) -> list[str]:
    issue = snapshot("PSR-1", description="Migrar porque o suporte acaba.", summary="Migrar")
    definition = agent(agent_id)
    given = ports(
        sources=lambda _user: SnapshotIssueSource([issue]),
        evaluators={agent_id: HeuristicEvaluator()},
        catalog=catalog,
    )
    run = SimpleNamespace(requested_by=uuid4())
    graph = build_agent_graph(definition, RunContext(definition, run, given, TODAY), None)
    final = graph.invoke({"issue_key": "PSR-1"}, {"configurable": {"thread_id": agent_id}})
    return [mandate_id for mandate_id, _ in final["evaluation"].mandates_used]


def test_a_rule_enters_only_the_evaluation_of_the_agents_it_lists():
    catalog = StaticCatalog(
        [
            mandate("ARQ-1", agents=(SA,)),
            mandate("DOR-1", fields=("summary",), agents=("dor",)),
            mandate("AMBOS-1", agents=(SA, "dor")),
        ]
    )

    assert used_by(SA, catalog) == ["AMBOS-1", "ARQ-1"]
    assert used_by("dor", catalog) == ["AMBOS-1", "DOR-1"]
    assert used_by("outro", catalog) == []


def test_the_agents_of_the_version_in_force_decide_not_the_older_versions():
    catalog = StaticCatalog(
        [mandate("M-1", version=1, agents=(SA,)), mandate("M-1", version=2, agents=("dor",))]
    )

    assert catalog.active(TODAY, SA) == []
    assert [(m.id, m.version) for m in catalog.active(TODAY, "dor")] == [("M-1", 2)]


def test_yaml_without_agents_belongs_to_the_solution_architect(tmp_path):
    base = "version: 1\ntitle: t\ntext: x\nseverity: mandatory\nscope: {}\n"
    base += "fields: [description]\nstatus: approved\nvalid_from: 2026-01-01\n"
    base += "source: s\nowner: o\n"
    (tmp_path / "A.yaml").write_text(f"id: A\n{base}", encoding="utf-8")
    (tmp_path / "B.yaml").write_text(f"id: B\n{base}agents: [dor]\n", encoding="utf-8")

    loaded = {m.id: m.agents for m in load_mandates(tmp_path)}

    assert loaded == {"A": [SA], "B": ["dor"]}


def test_proposal_is_refused_for_an_agent_without_proposals():
    source = SimpleNamespace(job=SimpleNamespace(agent_id="sem_proposta"))
    runs = SimpleNamespace(visible=lambda user, run_id: source)
    registry = AgentRegistry([agent("sem_proposta", proposals=False)])
    service = ProposalService(None, runs, None, None, registry)

    with pytest.raises(DomainError, match="sem_proposta não propõe correção"):
        service.request(SimpleNamespace(id=uuid4()), uuid4(), "M-1", "k")


def test_migration_0006_gives_every_existing_rule_to_the_solution_architect(tmp_path):
    url = f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}"
    command.upgrade(alembic_config(url), "0005")
    engine = make_engine(url)
    body = '{"title": "t", "text": "x"}'
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO mandates (id, version, status, body, owners, created_by, edited_by,"
                " provenance, created_at, updated_at) VALUES ('A', 1, 'draft', :body, '[\"a\"]',"
                " 'a', 'a', '{}', :at, :at)"
            ),
            {"body": body, "at": T0},
        )

    command.upgrade(alembic_config(url), "head")
    with engine.connect() as connection:
        upgraded = connection.scalar(select(MandateRow.body))
    command.downgrade(alembic_config(url), "0005")
    with engine.connect() as connection:
        downgraded = connection.scalar(select(MandateRow.body))
    engine.dispose()

    assert upgraded == {"title": "t", "text": "x", "agents": [SA]}
    assert downgraded == {"title": "t", "text": "x"}


@pytest.mark.postgres
class TestRepository:
    @pytest.fixture
    def repo(self, db_url):
        engine = make_engine(db_url)
        fields = load_fields_config(CONFIG.paths.jira_fields)
        yield Mandates(engine, clock=lambda: T0, fields=fields, agents=AGENT_IDS)
        engine.dispose()

    def draft(self, **changes) -> MandateDraft:
        values = {
            "title": "Riscos",
            "text": "A Story lista os riscos.",
            "severity": "mandatory",
            "scope": {"projects": ["PSR"]},
            "fields": ["summary"],
            "valid_from": "2026-01-01",
            "source": "teste",
            "owner": "arquitetura",
        }
        return MandateDraft.model_validate({**values, **changes})

    def test_submit_refuses_a_rule_without_agents_or_with_an_unknown_one(self, repo):
        repo.create("ana", "T-1", self.draft())
        repo.create("ana", "T-2", self.draft(agents=[]))
        repo.create("ana", "T-3", self.draft(agents=[SA, "nada"]))

        with pytest.raises(IncompleteMandateError, match="agents"):
            repo.transition("ana", "T-1", 1, "submit")
        with pytest.raises(IncompleteMandateError, match="agents"):
            repo.transition("ana", "T-2", 1, "submit")
        with pytest.raises(UnknownAgentError, match="nada"):
            repo.transition("ana", "T-3", 1, "submit")

    def test_latest_filters_by_the_agent_the_rule_lists(self, repo):
        repo.create("ana", "T-1", self.draft(agents=["dor"]))

        assert [r.id for r in repo.latest(agent="dor")] == ["T-1"]
        assert [r.id for r in repo.latest(agent=SA)] == ["ARQ-014", "ARQ-021"]

    def test_load_yaml_refuses_a_rule_of_an_unknown_agent(self, repo):
        rule = mandate("T-1", agents=("nada",))

        with pytest.raises(UnknownAgentError, match="nada"):
            repo.load_yaml("arquitetura", [rule])
