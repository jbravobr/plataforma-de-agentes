from fastapi import APIRouter
from pydantic import BaseModel, Field

from plataforma.api.deps import CurrentUser
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import Conditional, Contract, Effect, Workflow, fields_of, type_name

router = APIRouter(tags=["skills"])


class ContractField(BaseModel):
    name: str = Field(description="Chave do estado do grafo.")
    type: str
    required: bool = Field(description="Entrada sem padrão: tem de chegar ao nó.")


class SkillView(BaseModel):
    id: str = Field(description="domínio.capacidade@versão; é o que o TOML cita em nodes.")
    purpose: str
    owner: str
    effect: Effect = Field(
        description="read: não muda nada fora da plataforma; propose: abre proposta; write: "
        "muda Jira ou Confluence e exige aprovação antes."
    )
    scopes: list[str] = Field(description="Escopos OAuth do Atlassian que a Skill usa.")
    requires_approval: bool
    input: list[ContractField]
    output: list[ContractField]


class RouterView(BaseModel):
    id: str = Field(description="O que o TOML cita em `conditional`.")
    purpose: str
    owner: str
    input: list[ContractField]
    outcomes: list[str] = Field(description="As chaves que `paths` tem de cobrir.")


class SkillCatalog(BaseModel):
    skills: list[SkillView]
    routers: list[RouterView]


class WorkflowNode(BaseModel):
    name: str
    skill: str


class WorkflowEdge(BaseModel):
    source: str
    target: str = Field(description="Nome de um nó ou END.")
    router: str | None = Field(default=None, description="Aresta condicional: o roteador.")
    outcome: str | None = Field(default=None, description="O resultado que leva a `target`.")


class AgentWorkflowView(BaseModel):
    entrypoint: str
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]


def contract_fields(contract: type[Contract]) -> list[ContractField]:
    return [
        ContractField(name=name, type=type_name(annotation), required=required)
        for name, (annotation, required) in fields_of(contract).items()
    ]


def workflow_view(workflow: Workflow) -> AgentWorkflowView:
    edges: list[WorkflowEdge] = []
    for source, edge in workflow.edges.items():
        if isinstance(edge, Conditional):
            edges += [
                WorkflowEdge(source=source, target=target, router=edge.conditional, outcome=key)
                for key, target in edge.paths.items()
            ]
        else:
            edges.append(WorkflowEdge(source=source, target=edge))
    return AgentWorkflowView(
        entrypoint=workflow.entrypoint,
        nodes=[WorkflowNode(name=name, skill=skill) for name, skill in workflow.nodes.items()],
        edges=edges,
    )


@router.get("/skills")
def list_skills(_user: CurrentUser) -> SkillCatalog:
    """O catálogo que os workflows de agente podem usar: Skills e roteadores do registro."""
    return SkillCatalog(
        skills=[
            SkillView(
                id=skill.id,
                purpose=skill.purpose,
                owner=skill.owner,
                effect=skill.effect,
                scopes=list(skill.scopes),
                requires_approval=skill.requires_approval,
                input=contract_fields(skill.input),
                output=contract_fields(skill.output),
            )
            for skill in sorted(SKILLS.values(), key=lambda skill: skill.id)
        ],
        routers=[
            RouterView(
                id=route.id,
                purpose=route.purpose,
                owner=route.owner,
                input=contract_fields(route.input),
                outcomes=list(route.outcomes),
            )
            for route in sorted(ROUTERS.values(), key=lambda route: route.id)
        ],
    )
