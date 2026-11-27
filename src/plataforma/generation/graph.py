"""Grafo do agente gerador: contexto, rascunho, validação, regras, proposta, aprovação e
publicação."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from plataforma.agents import AgentDefinition
from plataforma.config import ConfigError, GenerationConfig
from plataforma.confluence.storage import storage_to_text
from plataforma.diagrams.model import DiagramModel
from plataforma.domain import DomainError
from plataforma.evaluation.graph import run_evaluation
from plataforma.evaluation.mandates import MandateCatalog
from plataforma.evaluation.ports import Evaluator, IssueSource, SnapshotIssueSource, Usage
from plataforma.evaluation.types import Finding, IssueSnapshot, Mandate
from plataforma.generation.context import load_context
from plataforma.generation.figures import render_figures
from plataforma.generation.ports import Generator
from plataforma.generation.publishing import WorkspaceFactory, publish_approved
from plataforma.generation.types import Artifact, ContextPage, GenerationContext, SkippedPage
from plataforma.proposals.repository import Proposals
from plataforma.proposals.types import PagePayload
from plataforma.runs.types import Run

GENERATION_STATE_TYPES = (GenerationContext, ContextPage, SkippedPage)
"""Tipos do estado da geração que voltam do checkpoint, além dos da avaliação. O artefato
fica no estado como JSON: o tipo concreto é do gerador, e a G3 não precisa registrá-lo."""

NODES = (
    "load_context",
    "draft",
    "check_artifact",
    "review_rules",
    "open_proposal",
    "await_approval",
    "publish",
)


class ArtifactRefusedError(DomainError):
    """O artefato não passou na validação determinística."""


class GenerationState(TypedDict, total=False):
    issue_key: str
    options: dict[str, Any]
    context: GenerationContext
    artifact: dict[str, Any]
    usage: Usage | None
    findings: list[Finding]
    proposal_id: str
    event_detail: dict[str, str | int]


@dataclass(frozen=True)
class GenerationDeps:
    sources: Callable[[UUID], IssueSource]
    workspaces: WorkspaceFactory
    generators: Mapping[str, Generator]
    evaluators: Mapping[str, Evaluator]
    catalog: MandateCatalog
    proposals: Proposals
    config: GenerationConfig
    clock: Callable[[], datetime]
    render: Callable[[Mapping[str, DiagramModel]], dict[str, str]] = render_figures


def page_title(issue: IssueSnapshot, label: str) -> str:
    """Título determinístico: `[<ISSUE>] <tipo> — <título da issue>`."""
    summary = " ".join((issue.fields.get("summary") or "").split())
    head = f"[{issue.issue_key}] {label}"
    return f"{head} — {summary}" if summary else head


def artifact_id(agent_id: str, issue_key: str, kind: str) -> str:
    """Id lógico do artefato: agente, issue e tipo. É a propriedade que acha a página."""
    return f"{agent_id}:{issue_key}:{kind}"


def review(
    artifact: Artifact,
    issue: IssueSnapshot,
    evaluator: Evaluator,
    mandates: list[Mandate],
    today: date,
) -> list[Finding]:
    """As regras do agente sobre o artefato, pelo mesmo avaliador e as mesmas regras de
    evidência da avaliação de issue: os campos lógicos são as seções do artefato."""
    evaluation = run_evaluation(
        issue.issue_key,
        source=SnapshotIssueSource([artifact.as_issue(issue)]),
        evaluator=evaluator,
        catalog=mandates,
        today=today,
    )
    return evaluation.findings


def build_generation_graph(
    deps: GenerationDeps, run: Run, agent: AgentDefinition, checkpointer: BaseCheckpointSaver
):
    """Grafo de um run de geração. Antes da aprovação tudo usa o acesso de quem pediu; a
    publicação usa o de quem aprovou. O estado guarda o `proposal_id`, e o nó de publicação
    lê a proposta do banco, que é a fonte de verdade do payload e do status."""
    requester = run.requested_by
    generator = deps.generators.get(agent.id)
    if generator is None:
        raise DomainError(f"o agente {agent.id} não gera artefatos")
    evaluator = deps.evaluators[agent.id]
    destination = deps.config.destinations.get(agent.id)
    if destination is None:
        raise ConfigError(f"o agente {agent.id} não tem destino em [generation.destinations]")

    def artifact_of(state: GenerationState) -> Artifact:
        return generator.artifact_type.model_validate(state["artifact"])

    def load(state: GenerationState) -> GenerationState:
        workspace = deps.workspaces(requester)
        issue = deps.sources(requester).load(state["issue_key"])
        links = workspace.links.remote_links(issue.issue_key)
        context = load_context(issue, links, workspace.confluence, deps.config)
        return {"context": context, "event_detail": context.summary()}

    def draft(state: GenerationState) -> GenerationState:
        artifact, usage = generator.generate(state["context"], state.get("options") or {})
        return {"artifact": artifact.model_dump(mode="json"), "usage": usage}

    def check(state: GenerationState) -> GenerationState:
        problems = artifact_of(state).problems()
        if problems:
            raise ArtifactRefusedError("artefato recusado: " + "; ".join(problems))
        return {}

    def review_rules(state: GenerationState) -> GenerationState:
        today = deps.clock().date()
        mandates = deps.catalog.active(today, agent.id)
        issue = state["context"].issue
        return {"findings": review(artifact_of(state), issue, evaluator, mandates, today)}

    def open_proposal(state: GenerationState) -> GenerationState:
        artifact = artifact_of(state)
        context = state["context"]
        issue = context.issue
        confluence = deps.workspaces(requester).confluence
        parent = confluence.parent_id(destination)
        title = page_title(issue, artifact.LABEL)
        logical_id = artifact_id(agent.id, issue.issue_key, artifact.KIND)
        page = confluence.find_artifact(parent, logical_id, title)
        svgs = deps.render(artifact.figures())
        attachments = artifact.attachments(svgs)
        payload = PagePayload(
            issue_key=issue.issue_key,
            artifact_id=logical_id,
            space_key=destination.space_key,
            parent_id=parent,
            title=title,
            body=artifact.page_body(svgs),
            attachments=[attachment.digest() for attachment in attachments],
            base_version=page.version if page else None,
        )
        rationale = (
            f"{agent.name}: {artifact.LABEL} gerado a partir da issue e de "
            f"{len(context.pages)} página(s) do Confluence"
        )
        proposal_id = deps.proposals.open_page(
            run,
            payload,
            attachments,
            state["findings"],
            storage_to_text(page.body) if page else None,
            rationale,
            page.url if page else None,
        )
        return {"proposal_id": str(proposal_id)}

    def await_approval(state: GenerationState) -> GenerationState:
        interrupt({"proposal_id": state["proposal_id"]})
        return {}

    def publish(state: GenerationState) -> GenerationState:
        publish_approved(deps.proposals, deps.workspaces, UUID(state["proposal_id"]), deps.clock)
        return {}

    graph = StateGraph(GenerationState)
    steps = (load, draft, check, review_rules, open_proposal, await_approval, publish)
    for name, node in zip(NODES, steps, strict=True):
        graph.add_node(name, node)
    graph.add_edge(START, NODES[0])
    for before, after in zip(NODES, NODES[1:], strict=False):
        graph.add_edge(before, after)
    graph.add_edge(NODES[-1], END)
    return graph.compile(checkpointer=checkpointer)
