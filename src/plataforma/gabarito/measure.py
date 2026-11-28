"""O que o gate do gabarito mede: o workflow do TOML do agente, caso a caso.

Cada caso é o mundo inteiro do agente: a issue do caso é a única que o Jira tem, e as páginas
do caso chegam prontas ao contexto, sem links nem Confluence além delas. O grafo do agente,
montado pela factory, roda até o primeiro nó cuja Skill age fora da plataforma (abrir
proposta ou escrever), e o gate mede os achados que o workflow produziu até ali."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from plataforma.agents import AgentDefinition, Flow
from plataforma.config import GenerationConfig
from plataforma.domain import DomainError
from plataforma.evaluation.graph import graph_serde
from plataforma.evaluation.ports import Evaluator, SnapshotIssueSource, Usage
from plataforma.evaluation.types import Finding, Mandate
from plataforma.factory import agent_input, build_agent_graph
from plataforma.gabarito.types import Case, GenerationCase
from plataforma.generation.comments import NoRemoteLinks
from plataforma.generation.graph import GENERATION_STATE_TYPES
from plataforma.generation.ports import Generator, Workspace
from plataforma.ports import Ports, RunContext
from plataforma.runs.types import Run
from plataforma.skills import SKILLS

State = dict[str, Any]
MEASURED: dict[Flow, Callable[[State], list[Finding]]] = {
    "evaluation": lambda state: state["evaluation"].findings,
    "generation": lambda state: state["findings"],
}
"""Os achados que o gate compara com os rótulos: os da avaliação da issue, ou os das regras
sobre o artefato gerado."""
SPENT: dict[Flow, Callable[[State], Usage | None]] = {
    "evaluation": lambda state: getattr(state.get("result"), "usage", None),
    "generation": lambda state: state.get("usage"),
}
"""O uso de tokens que o estado do caso guarda: o do avaliador, ou o do gerador. O uso da
revisão das regras sobre o artefato não fica no estado (pendência da 6A)."""


class SuiteCatalog:
    """As regras da suite, na ordem dela, como as vigentes do agente."""

    def __init__(self, mandates: list[Mandate]):
        self._mandates = mandates

    def active(self, today: date, agent_id: str) -> list[Mandate]:
        return self._mandates

    def get(self, mandate_id: str, version: int) -> Mandate | None:
        return next((m for m in self._mandates if (m.id, m.version) == (mandate_id, version)), None)


class NoPages:
    """O Confluence de um caso: nenhuma página além das que o caso dá prontas."""

    def page(self, page_id: str) -> None:
        return None


def _outside(*_args: Any) -> Any:
    raise DomainError("o gate do gabarito não age fora da plataforma")


@dataclass(frozen=True)
class AgentMeasure:
    """Roda o workflow do agente em cada caso, com o avaliador e, se ele gera, o gerador dele.
    `run` é o run da fila que pediu o eval, quando há um."""

    agent: AgentDefinition
    evaluator: Evaluator
    generator: Generator | None = None
    limits: GenerationConfig = GenerationConfig()
    run: Run | None = None
    spent: list[Usage] = field(default_factory=list)
    """O uso de tokens de cada caso medido, para o orçamento do agente."""
    guard: Callable[[Usage | None], None] | None = None
    """Antes de cada caso depois do primeiro, recebe o uso até ali e levanta para parar o eval
    (o orçamento do agente no teto)."""

    @property
    def model_alias(self) -> str:
        if self.generator is None:
            return self.evaluator.model_alias
        return f"{self.generator.model_alias}+{self.evaluator.model_alias}"

    @property
    def billed_alias(self) -> str:
        """O alias cujo uso SPENT soma: o do gerador, se o agente gera; senão, o do avaliador."""
        return (self.generator or self.evaluator).model_alias

    def usage(self) -> Usage | None:
        found = [usage for usage in self.spent if usage is not None]
        return sum(found[1:], found[0]) if found else None

    @property
    def prompt_version(self) -> str:
        return (self.generator or self.evaluator).prompt_version

    def _ports(self, case: Case, mandates: list[Mandate], today: date) -> Ports:
        source = SnapshotIssueSource([case.snapshot])
        workspace = Workspace(confluence=NoPages(), links=NoRemoteLinks(), comments=None)
        started = datetime.combine(today, time(), UTC)
        return Ports(
            sources=lambda _user: source,
            workspaces=lambda _user: workspace,
            writers=_outside,
            evaluators={self.agent.id: self.evaluator},
            generators={self.agent.id: self.generator} if self.generator else {},
            proposer=None,
            catalog=SuiteCatalog(mandates),
            proposals=None,
            runs=_outside,
            config=self.limits,
            clock=lambda: started,
            render=_outside,
        )

    def findings(self, case: Case, mandates: list[Mandate], today: date) -> list[Finding]:
        if self.guard is not None and self.spent:
            self.guard(self.usage())
        context = RunContext(self.agent, self.run, self._ports(case, mandates, today), today)
        saver = MemorySaver(serde=graph_serde(*GENERATION_STATE_TYPES))
        graph = build_agent_graph(self.agent, context, saver)
        nodes = self.agent.workflow.nodes
        outside = [name for name, skill in nodes.items() if SKILLS[skill].effect != "read"]
        given = case.generation or GenerationCase()
        start = agent_input(self.agent, case.snapshot.issue_key, given.options, given.pages)
        state = graph.invoke(
            start, {"configurable": {"thread_id": case.id}}, interrupt_before=outside
        )
        self.spent.append(SPENT[self.agent.flow](state))
        try:
            return MEASURED[self.agent.flow](state)
        except KeyError as exc:
            raise DomainError(
                f"caso {case.id}: o workflow de {self.agent.id} não produz {exc} antes de agir "
                "fora da plataforma; o gate não tem o que medir"
            ) from None
