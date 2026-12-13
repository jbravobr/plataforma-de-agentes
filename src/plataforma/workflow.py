"""Skills e workflows: as capacidades revisadas em código e o grafo que um TOML monta com elas.

Uma Skill é um contrato: o que lê do estado do grafo (`input`), o que grava nele (`output`),
o efeito externo e se exige aprovação humana. `node` monta a função do nó a partir do contexto
do run; o TOML só cita o id dela. Um workflow liga nós (cada um uma Skill) por arestas simples
ou condicionais; `check_workflow` recusa topologia e tipos inválidos sem executar nada, e
`compile_workflow` monta o StateGraph."""

import re
from collections.abc import Callable, Collection, Iterator, Mapping
from typing import Annotated, Any, Literal, TypedDict, get_args

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END as GRAPH_END
from langgraph.graph import START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from plataforma.domain import Frozen

SkillId = Annotated[
    str,
    Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+@[1-9][0-9]*$", max_length=100),
]
"""`domínio.capacidade@versão`, como `jira.issue.read@1`. Roteadores usam o mesmo formato."""
Effect = Literal["read", "propose", "write"]
"""read: não muda nada fora da plataforma; propose: abre uma proposta que uma pessoa decide;
write: muda o Jira ou o Confluence, e por isso exige aprovação antes."""
State = dict[str, Any]
Node = Callable[[State], State]


class Contract(BaseModel):
    """Entrada ou saída de uma Skill: cada campo é uma chave do estado do grafo com o tipo
    dela. Campo de entrada com padrão é opcional."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class NoFields(Contract):
    pass


class SkillSpec(Frozen):
    id: SkillId
    purpose: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    input: type[Contract]
    output: type[Contract]
    effect: Effect
    scopes: tuple[str, ...] = Field(
        default=(), description="Escopos OAuth do Atlassian que a Skill usa."
    )
    requires_approval: bool = False
    node: Callable[[Any], Node] = Field(
        description="Monta a função do nó com o contexto do run; nunca vem do TOML."
    )

    @model_validator(mode="after")
    def _write_needs_approval(self) -> "SkillSpec":
        if self.effect == "write" and not self.requires_approval:
            raise ValueError(f"{self.id}: Skill write exige aprovação humana")
        return self


class RouterSpec(Frozen):
    """Escolhe a próxima aresta de uma aresta condicional pelo estado: devolve um de
    `outcomes`."""

    id: SkillId
    purpose: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    input: type[Contract]
    outcomes: tuple[str, ...] = Field(min_length=2)
    route: Callable[[State], str]


class ProposalRef(Contract):
    proposal_id: str


def await_approval(_context: object) -> Node:
    def node(state: State) -> State:
        interrupt({"proposal_id": state["proposal_id"]})
        return {}

    return node


APPROVAL = SkillSpec(
    id="core.approval@1",
    purpose="Pausa a execução até uma pessoa aprovar a proposta aberta antes; rejeição ou "
    "expiração encerram a execução sem passar daqui.",
    owner="plataforma",
    input=ProposalRef,
    output=NoFields,
    effect="read",
    node=await_approval,
)

END = "END"
NodeName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=50)]
Target = Annotated[str, Field(pattern=r"^([a-z][a-z0-9_]*|END)$", max_length=50)]
"""Um nó de `nodes` ou END."""


class Conditional(Frozen):
    """Aresta condicional: o roteador registrado escolhe o resultado, e `paths` diz o destino
    de cada resultado possível."""

    conditional: SkillId
    paths: dict[str, Target] = Field(min_length=1)


class Workflow(Frozen):
    entrypoint: NodeName
    nodes: dict[NodeName, SkillId] = Field(min_length=1, description="Nome do nó: id da Skill.")
    edges: dict[NodeName, Target | Conditional] = Field(
        description="Origem: destino, ou {conditional, paths}. Todo caminho termina em END."
    )

    def targets(self, source: str) -> list[str]:
        match self.edges.get(source):
            case None:
                return []
            case Conditional(paths=paths):
                return list(dict.fromkeys(paths.values()))
            case target:
                return [target]


Registry = Mapping[str, SkillSpec]
Routers = Mapping[str, RouterSpec]
Successors = dict[str, list[str]]


def type_name(annotation: Any) -> str:
    """O tipo como o catálogo e as mensagens mostram, sem o caminho do módulo."""
    if isinstance(annotation, type) and not get_args(annotation):
        return annotation.__name__
    return re.sub(r"(?:\w+\.)+(\w+)", r"\1", repr(annotation))


def fields_of(contract: type[Contract]) -> dict[str, tuple[Any, bool]]:
    """Chave do estado: (tipo, obrigatória)."""
    return {
        name: (info.annotation, info.is_required()) for name, info in contract.model_fields.items()
    }


def _structure(
    workflow: Workflow, permitted: Collection[str], skills: Registry, routers: Routers
) -> Iterator[str]:
    for name, skill_id in workflow.nodes.items():
        if skill_id not in skills:
            yield f"workflow.nodes.{name}: {skill_id!r} não é uma Skill do registro"
        elif skill_id not in permitted:
            yield f"workflow.nodes.{name}: {skill_id!r} não está em permissions.skills"
    if workflow.entrypoint not in workflow.nodes:
        yield f"workflow.entrypoint: {workflow.entrypoint!r} não é um nó de workflow.nodes"
    for source, edge in workflow.edges.items():
        field = f"workflow.edges.{source}"
        if source not in workflow.nodes:
            yield f"{field}: {source!r} não é um nó de workflow.nodes"
        if isinstance(edge, Conditional):
            router = routers.get(edge.conditional)
            if router is None:
                yield f"{field}.conditional: {edge.conditional!r} não é um roteador do registro"
            else:
                missing = [outcome for outcome in router.outcomes if outcome not in edge.paths]
                if missing:
                    yield f"{field}.paths: faltam {', '.join(missing)}, resultados de {router.id}"
                for outcome in edge.paths:
                    if outcome not in router.outcomes:
                        yield f"{field}.paths.{outcome}: {router.id} não devolve {outcome!r}"
        for target in workflow.targets(source):
            if target != END and target not in workflow.nodes:
                yield f"{field}: destino {target!r} não é um nó de workflow.nodes nem END"
    for name in workflow.nodes:
        if name not in workflow.edges:
            yield (
                f"workflow.edges.{name}: o nó não tem aresta de saída; todo caminho precisa "
                "terminar em END"
            )


def _successors(workflow: Workflow) -> Successors:
    return {
        name: [target for target in workflow.targets(name) if target != END]
        for name in workflow.nodes
    }


def _reachable(successors: Successors, start: str, stop: Collection[str] = ()) -> set[str]:
    """Os nós alcançáveis de `start`; um nó de `stop` é alcançado, mas não expandido."""
    seen: set[str] = set()
    pending = [start]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in stop:
            pending += successors[name]
    return seen


def _cycle(successors: Successors, start: str) -> list[str] | None:
    path: list[str] = []
    done: set[str] = set()

    def visit(name: str) -> list[str] | None:
        if name in path:
            return [*path[path.index(name) :], name]
        if name in done:
            return None
        path.append(name)
        for target in successors[name]:
            if found := visit(target):
                return found
        path.pop()
        done.add(name)
        return None

    return visit(start)


def _topological(successors: Successors, start: str) -> list[str]:
    order: list[str] = []
    done: set[str] = set()

    def visit(name: str) -> None:
        if name in done:
            return
        done.add(name)
        for target in successors[name]:
            visit(target)
        order.append(name)

    visit(start)
    return order[::-1]


def _contracts(
    workflow: Workflow, order: list[str], skills: Registry, routers: Routers
) -> Iterator[tuple[str, str, type[Contract]]]:
    """(campo do TOML, quem usa, contrato) de cada nó e roteador, na ordem dos nós."""
    for name in order:
        skill = skills[workflow.nodes[name]]
        yield f"workflow.nodes.{name}", skill.id, skill.input
        yield f"workflow.nodes.{name}", skill.id, skill.output
        if isinstance(edge := workflow.edges[name], Conditional):
            yield f"workflow.edges.{name}", edge.conditional, routers[edge.conditional].input


def _one_type_per_key(
    workflow: Workflow,
    order: list[str],
    skills: Registry,
    routers: Routers,
    start: type[Contract],
    end: type[Contract],
) -> Iterator[str]:
    declared: dict[str, tuple[Any, str]] = {}
    uses = [
        ("workflow", "o input do run", start),
        *_contracts(workflow, order, skills, routers),
        ("workflow", "o resultado do run", end),
    ]
    for field, who, contract in uses:
        for key, (annotation, _) in fields_of(contract).items():
            known, first = declared.setdefault(key, (annotation, who))
            if known != annotation:
                yield (
                    f"{field}: {who} usa {key!r} como {type_name(annotation)}, mas {first} "
                    f"usa como {type_name(known)}"
                )


def _inputs_arrive(
    workflow: Workflow,
    order: list[str],
    successors: Successors,
    skills: Registry,
    routers: Routers,
    start: type[Contract],
    end: type[Contract],
) -> Iterator[str]:
    """Cada entrada obrigatória chega ao nó em todo caminho: vem do input do run ou de um nó
    anterior. O mesmo para o roteador de uma aresta e para o resultado que o run exige."""
    predecessors: Successors = {name: [] for name in order}
    for name in order:
        for target in successors[name]:
            predecessors[target].append(name)
    leaves: dict[str, set[str]] = {}
    for name in order:
        skill = skills[workflow.nodes[name]]
        before = [leaves[source] for source in predecessors[name]]
        arrives = set.intersection(*before) if before else set(fields_of(start))
        for key, (annotation, required) in fields_of(skill.input).items():
            if required and key not in arrives:
                yield (
                    f"workflow.nodes.{name}: {skill.id!r} precisa de {key!r} "
                    f"({type_name(annotation)}), e nem o input do run nem os nós antes dele, "
                    "em todo caminho, o gravam"
                )
        leaves[name] = arrives | set(fields_of(skill.output))
        if isinstance(edge := workflow.edges[name], Conditional):
            for key, (annotation, _) in fields_of(routers[edge.conditional].input).items():
                if key not in leaves[name]:
                    yield (
                        f"workflow.edges.{name}: {edge.conditional!r} precisa de {key!r} "
                        f"({type_name(annotation)}), que não chega a esta aresta"
                    )
    finals = [leaves[name] for name in order if END in workflow.targets(name)]
    at_end = set.intersection(*finals) if finals else set()
    for key, (annotation, _) in fields_of(end).items():
        if key not in at_end:
            yield (
                f"workflow: o run chega a END sem {key!r} ({type_name(annotation)}), que o "
                "resultado do run exige"
            )


def check_workflow(
    workflow: Workflow,
    *,
    permitted: Collection[str],
    skills: Registry,
    routers: Routers,
    start: type[Contract],
    end: type[Contract] = NoFields,
) -> list[str]:
    """Os problemas do workflow, cada um com o campo do TOML: Skill fora do registro ou das
    permissões; aresta, roteador ou resultado de roteador desconhecido; nó inalcançável; nó
    sem saída (caminho sem END); ciclo; Skill que exige aprovação alcançável sem passar por
    core.approval; chave do estado com dois tipos; entrada que não chega ao nó. `start` é o
    input do run; `end`, o que o run tem de ter quando chega a END."""
    problems = list(_structure(workflow, permitted, skills, routers))
    if problems:
        return problems
    successors = _successors(workflow)
    reachable = _reachable(successors, workflow.entrypoint)
    problems += [
        f"workflow.nodes.{name}: nó inalcançável a partir de entrypoint {workflow.entrypoint!r}"
        for name in workflow.nodes
        if name not in reachable
    ]
    if cycle := _cycle(successors, workflow.entrypoint):
        problems.append(f"workflow.edges: ciclo {' -> '.join(cycle)}; workflow não aceita ciclo")
    if problems:
        return problems
    approvals = {name for name, skill_id in workflow.nodes.items() if skill_id == APPROVAL.id}
    for name in sorted(_reachable(successors, workflow.entrypoint, approvals)):
        skill = skills[workflow.nodes[name]]
        if skill.requires_approval:
            problems.append(
                f"workflow.nodes.{name}: {skill.id!r} tem efeito {skill.effect} e exige "
                f"aprovação; ponha {APPROVAL.id} antes dele em todo caminho"
            )
    order = _topological(successors, workflow.entrypoint)
    problems += _one_type_per_key(workflow, order, skills, routers, start, end)
    problems += _inputs_arrive(workflow, order, successors, skills, routers, start, end)
    return problems


def state_schema(
    workflow: Workflow, skills: Registry, routers: Routers, start: type[Contract]
) -> type:
    """O estado do grafo: as chaves do input do run e as que as Skills e os roteadores do
    workflow leem ou gravam, com os tipos dos contratos."""
    contracts = [start]
    for name, skill_id in workflow.nodes.items():
        contracts += [skills[skill_id].input, skills[skill_id].output]
        if isinstance(edge := workflow.edges[name], Conditional):
            contracts.append(routers[edge.conditional].input)
    keys = {key: annotation for c in contracts for key, (annotation, _) in fields_of(c).items()}
    return TypedDict("WorkflowState", keys, total=False)  # type: ignore[operator]


def compile_workflow(
    workflow: Workflow,
    context: object,
    *,
    skills: Registry,
    routers: Routers,
    start: type[Contract],
    checkpointer: BaseCheckpointSaver | None,
):
    """O grafo de um workflow já validado, com o nó de cada Skill montado no contexto do run."""

    def target(name: str) -> str:
        return GRAPH_END if name == END else name

    graph = StateGraph(state_schema(workflow, skills, routers, start))
    for name, skill_id in workflow.nodes.items():
        graph.add_node(name, skills[skill_id].node(context))
    graph.add_edge(START, workflow.entrypoint)
    for source, edge in workflow.edges.items():
        if isinstance(edge, Conditional):
            paths = {outcome: target(name) for outcome, name in edge.paths.items()}
            graph.add_conditional_edges(source, routers[edge.conditional].route, paths)
        else:
            graph.add_edge(source, target(edge))
    return graph.compile(checkpointer=checkpointer)
