"""Skills do agente gerador: contexto, rascunho, validação, regras, proposta e publicação."""

from datetime import date
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from plataforma.config import ConfigError, Destination
from plataforma.confluence.storage import storage_to_text
from plataforma.domain import DomainError
from plataforma.evaluation.graph import run_evaluation
from plataforma.evaluation.ports import Evaluator, SnapshotIssueSource, Usage
from plataforma.evaluation.types import Finding, IssueSnapshot, Mandate
from plataforma.generation.context import load_context
from plataforma.generation.ports import Generator, Options
from plataforma.generation.publishing import publish_approved
from plataforma.generation.types import Artifact, ContextPage, GenerationContext, SkippedPage
from plataforma.jira.oauth import CONFLUENCE_READ_SCOPES, PUBLISH_SCOPES, READ_SCOPE
from plataforma.ports import RunContext
from plataforma.proposals.types import PagePayload
from plataforma.workflow import (
    Contract,
    Node,
    NoFields,
    ProposalRef,
    SkillSpec,
    State,
    await_approval,
)

GENERATION_STATE_TYPES = (GenerationContext, ContextPage, SkippedPage)
"""Tipos do estado da geração que voltam do checkpoint, além dos da avaliação. O artefato
fica no estado como JSON: o tipo concreto é do gerador, e a G3 não precisa registrá-lo."""
CONTEXT_SCOPES = (READ_SCOPE, *CONFLUENCE_READ_SCOPES)
GENERATE = "artifact.generate."
"""Prefixo das Skills que geram o artefato do agente; o gerador do agente sai delas."""


class GenerationState(TypedDict, total=False):
    issue_key: str
    options: dict[str, Any]
    context: GenerationContext
    artifact: dict[str, Any]
    usage: Usage | None
    findings: list[Finding]
    proposal_id: str
    event_detail: dict[str, str | int]


class ArtifactRefusedError(DomainError):
    """O artefato não passou na validação determinística."""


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


def generator_of(context: RunContext) -> Generator:
    generator = context.ports.generators.get(context.agent.id)
    if generator is None:
        raise DomainError(f"o agente {context.agent.id} não gera artefatos")
    return generator


def destination_of(context: RunContext) -> Destination:
    destination = context.ports.config.destinations.get(context.agent.id)
    if destination is None:
        raise ConfigError(
            f"o agente {context.agent.id} não tem destino em [generation.destinations]"
        )
    return destination


def _artifact(generator: Generator, state: State) -> Artifact:
    return generator.artifact_type.model_validate(state["artifact"])


def load(context: RunContext) -> Node:
    ports, requester = context.ports, context.requester

    def node(state: State) -> State:
        workspace = ports.workspaces(requester)
        issue = ports.sources(requester).load(state["issue_key"])
        links = workspace.links.remote_links(issue.issue_key)
        loaded = load_context(issue, links, workspace.confluence, ports.config)
        return {"context": loaded, "event_detail": loaded.summary()}

    return node


def draft(context: RunContext) -> Node:
    generator = generator_of(context)

    def node(state: State) -> State:
        artifact, usage = generator.generate(state["context"], state.get("options") or {})
        return {"artifact": artifact.model_dump(mode="json"), "usage": usage}

    return node


def check(context: RunContext) -> Node:
    generator = generator_of(context)

    def node(state: State) -> State:
        problems = _artifact(generator, state).problems()
        if problems:
            raise ArtifactRefusedError("artefato recusado: " + "; ".join(problems))
        return {}

    return node


def review_rules(context: RunContext) -> Node:
    generator, evaluator = generator_of(context), context.evaluator
    ports, agent_id = context.ports, context.agent.id

    def node(state: State) -> State:
        today = ports.clock().date()
        mandates = ports.catalog.active(today, agent_id)
        issue = state["context"].issue
        return {"findings": review(_artifact(generator, state), issue, evaluator, mandates, today)}

    return node


def open_proposal(context: RunContext) -> Node:
    generator, destination = generator_of(context), destination_of(context)
    ports, agent, run = context.ports, context.agent, context.run

    def node(state: State) -> State:
        artifact = _artifact(generator, state)
        loaded = state["context"]
        issue = loaded.issue
        confluence = ports.workspaces(run.requested_by).confluence
        parent = confluence.parent_id(destination)
        title = page_title(issue, artifact.LABEL)
        logical_id = artifact_id(agent.id, issue.issue_key, artifact.KIND)
        page = confluence.find_artifact(parent, logical_id, title)
        svgs = ports.render(artifact.figures())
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
            f"{len(loaded.pages)} página(s) do Confluence"
        )
        proposal_id = ports.proposals.open_page(
            run,
            payload,
            attachments,
            state["findings"],
            storage_to_text(page.body) if page else None,
            rationale,
            page.url if page else None,
        )
        return {"proposal_id": str(proposal_id)}

    return node


def publish(context: RunContext) -> Node:
    ports = context.ports

    def node(state: State) -> State:
        publish_approved(ports.proposals, ports.workspaces, UUID(state["proposal_id"]), ports.clock)
        return {}

    return node


class IssueKeyInput(Contract):
    issue_key: str


class ContextOutput(Contract):
    context: GenerationContext
    event_detail: dict[str, str | int]


class DraftInput(Contract):
    context: GenerationContext
    options: Options = {}


class DraftOutput(Contract):
    artifact: dict[str, Any]
    usage: Usage | None


class ArtifactInput(Contract):
    artifact: dict[str, Any]


class ReviewInput(Contract):
    context: GenerationContext
    artifact: dict[str, Any]


class FindingsOutput(Contract):
    findings: list[Finding]


class ProposeInput(Contract):
    context: GenerationContext
    artifact: dict[str, Any]
    findings: list[Finding]


def _generate(kind: str, purpose: str) -> SkillSpec:
    return SkillSpec(
        id=f"{GENERATE}{kind}@1",
        purpose=purpose,
        owner="plataforma",
        input=DraftInput,
        output=DraftOutput,
        effect="read",
        node=draft,
    )


GENERATION_SKILLS = (
    SkillSpec(
        id="confluence.context.read@1",
        purpose="Lê a issue, os remote links dela e as páginas do Confluence ligadas, com o "
        "acesso de quem pediu e dentro dos limites de texto do platform.toml.",
        owner="plataforma",
        input=IssueKeyInput,
        output=ContextOutput,
        effect="read",
        scopes=CONTEXT_SCOPES,
        node=load,
    ),
    _generate("adr", "Escreve um ADR no formato MADR para a decisão que a issue pede."),
    _generate(
        "diagrams",
        "Desenha os diagramas de arquitetura pedidos (nuvem, on-premises, C4 1 e 2, workflow "
        "e sequência) em Mermaid e draw.io.",
    ),
    _generate("dr", "Escreve o plano de desastre e recuperação com RTO, RPO e runbooks."),
    _generate(
        "nota",
        "Nota mínima da issue e das páginas lidas, sem modelo: só roda com "
        "PLATAFORMA_EVALUATOR=fake e prova o encanamento da geração.",
    ),
    SkillSpec(
        id="artifact.check@1",
        purpose="Recusa o artefato que quebra as regras determinísticas do tipo dele.",
        owner="plataforma",
        input=ArtifactInput,
        output=NoFields,
        effect="read",
        node=check,
    ),
    SkillSpec(
        id="mandates.review_artifact@1",
        purpose="Avalia as seções do artefato contra as regras vigentes do agente, com o "
        "avaliador e as regras de evidência da avaliação de issue.",
        owner="plataforma",
        input=ReviewInput,
        output=FindingsOutput,
        effect="read",
        node=review_rules,
    ),
    SkillSpec(
        id="confluence.page.propose_publish@1",
        purpose="Abre a proposta de publicar o artefato como página no destino do agente, com o "
        "texto atual da página quando ela já existe.",
        owner="plataforma",
        input=ProposeInput,
        output=ProposalRef,
        effect="propose",
        scopes=CONFLUENCE_READ_SCOPES,
        node=open_proposal,
    ),
    SkillSpec(
        id="confluence.page.publish@1",
        purpose="Publica a página aprovada e comenta o link na issue, com o acesso de quem "
        "aprovou.",
        owner="plataforma",
        input=ProposalRef,
        output=NoFields,
        effect="write",
        scopes=tuple(sorted(PUBLISH_SCOPES)),
        requires_approval=True,
        node=publish,
    ),
)


NODES = {
    "load_context": load,
    "draft": draft,
    "check_artifact": check,
    "review_rules": review_rules,
    "open_proposal": open_proposal,
    "await_approval": await_approval,
    "publish": publish,
}


def build_generation_graph(context: RunContext, checkpointer: BaseCheckpointSaver):
    """Grafo de um run de geração. Antes da aprovação tudo usa o acesso de quem pediu; a
    publicação usa o de quem aprovou. O estado guarda o `proposal_id`, e o nó de publicação
    lê a proposta do banco, que é a fonte de verdade do payload e do status."""
    graph = StateGraph(GenerationState)
    for name, node in NODES.items():
        graph.add_node(name, node(context))
    names = list(NODES)
    graph.add_edge(START, names[0])
    for before, after in zip(names, names[1:], strict=False):
        graph.add_edge(before, after)
    graph.add_edge(names[-1], END)
    return graph.compile(checkpointer=checkpointer)
