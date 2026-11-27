"""Skills: as capacidades revisadas em código que um workflow de agente pode usar como nó.

Uma Skill é um contrato: o que lê do estado do grafo (`input`), o que grava nele (`output`),
o efeito externo e se exige aprovação humana. `node` monta a função do nó a partir do contexto
do run; o TOML só cita o id dela."""

from collections.abc import Callable
from typing import Annotated, Any, Literal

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
    purpose="Pausa o run até uma pessoa aprovar a proposta aberta antes; rejeição ou "
    "expiração encerram o run sem passar daqui.",
    owner="plataforma",
    input=ProposalRef,
    output=NoFields,
    effect="read",
    node=await_approval,
)
