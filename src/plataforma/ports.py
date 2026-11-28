"""As portas que as Skills usam e o contexto de um run, que o nó de cada Skill recebe."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from plataforma.config import GenerationConfig
from plataforma.diagrams.model import DiagramModel
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.ports import Evaluator, IssueSource
from plataforma.evaluation.types import Mandate
from plataforma.generation.figures import render_figures
from plataforma.generation.ports import Generator
from plataforma.generation.publishing import WorkspaceFactory
from plataforma.proposals.ports import Proposer
from plataforma.proposals.repository import Proposals
from plataforma.proposals.writing import WriterFactory
from plataforma.runs.types import Run

if TYPE_CHECKING:
    from plataforma.agents import AgentDefinition


@dataclass(frozen=True)
class Ports:
    """Montadas uma vez no runtime. Avaliadores e geradores são por id de agente; fontes,
    workspaces e escritores, pelo usuário cujo acesso a chamada usa."""

    sources: Callable[[UUID], IssueSource]
    workspaces: WorkspaceFactory
    writers: WriterFactory
    evaluators: Mapping[str, Evaluator]
    generators: Mapping[str, Generator]
    proposer: Proposer
    catalog: MandateCatalog
    proposals: Proposals
    runs: Callable[[UUID], Run | None]
    config: GenerationConfig
    clock: Callable[[], datetime]
    render: Callable[[Mapping[str, DiagramModel]], dict[str, str]] = render_figures
    site: Callable[[UUID | None], str | None] = lambda _user_id: None
    """O site do Jira da conexão de cada pessoa; None nos modos locais."""


@dataclass(frozen=True)
class RunContext:
    """O que o nó de uma Skill recebe num run: o agente, o run, as portas e a data do run.
    Antes da aprovação tudo usa o acesso de quem pediu. Sem run (o gate do gabarito pela
    CLI), nenhuma Skill que abre proposta ou escreve roda, e as portas não olham o usuário."""

    agent: "AgentDefinition"
    run: Run | None
    ports: Ports
    today: date

    @property
    def requester(self) -> UUID | None:
        return self.run.requested_by if self.run else None

    @property
    def source(self) -> IssueSource:
        return self.ports.sources(self.requester)

    @property
    def evaluator(self) -> Evaluator:
        return self.ports.evaluators[self.agent.id]

    @property
    def mandates(self) -> list[Mandate]:
        """As regras vigentes ligadas ao agente."""
        return self.ports.catalog.active(self.today, self.agent.id)
