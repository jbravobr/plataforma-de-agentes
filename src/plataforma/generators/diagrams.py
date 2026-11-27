"""Agente architecture_diagrams: um DiagramModel por tipo pedido, na mesma página."""

from collections import Counter
from collections.abc import Callable
from typing import get_args

from pydantic import BaseModel, Field, field_validator

from plataforma.agents import IssueWithOptionsInput
from plataforma.confluence.storage import bullets, heading, paragraphs
from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.model import (
    DIAGRAM_ADAPTER,
    C4ContainerDiagram,
    C4ContextDiagram,
    DiagramKind,
    DiagramModel,
    InfraCloudDiagram,
    InfraOnpremDiagram,
    SequenceDiagram,
    WorkflowDiagram,
)
from plataforma.diagrams.text import to_text
from plataforma.domain import Frozen
from plataforma.evaluation.prompt import parse_json
from plataforma.generation.figures import NO_SVGS, Svgs, figure_body
from plataforma.generation.types import Artifact, GenerationContext
from plataforma.generators.prompt import request
from plataforma.generators.spec import Ask, GeneratorSpec

KINDS: tuple[DiagramKind, ...] = get_args(DiagramKind)
DEFAULT_KINDS: tuple[DiagramKind, ...] = ("c4_context", "c4_container")
"""Sem pedido explícito, C4 nível 1 e 2: valem para qualquer sistema, sem saber se ele roda
na nuvem ou no datacenter nem se a issue descreve um processo, e são a visão mínima que uma
página de arquitetura costuma ter. Os outros quatro dependem do que a issue descreve."""
KIND_TITLES: dict[DiagramKind, str] = {
    "infra_cloud": "Infraestrutura na nuvem",
    "infra_onprem": "Infraestrutura on-premises",
    "c4_context": "C4 nível 1 (contexto)",
    "c4_container": "C4 nível 2 (contêineres)",
    "workflow": "Workflow numerado",
    "sequence": "Diagrama de sequência",
}
DIAGRAM_TYPES: dict[DiagramKind, type[BaseModel]] = {
    "infra_cloud": InfraCloudDiagram,
    "infra_onprem": InfraOnpremDiagram,
    "c4_context": C4ContextDiagram,
    "c4_container": C4ContainerDiagram,
    "workflow": WorkflowDiagram,
    "sequence": SequenceDiagram,
}

COMMON_RULES = """\
- "kind" é exatamente "{kind}".
- "title" diz o sistema e o recorte do diagrama, em até 300 caracteres.
- Todo id começa com letra e tem só letras sem acento, dígitos e "_" (até 64 caracteres). \
Cada id aparece uma vez só no diagrama.
- Textos ("label", "technology", "description", "protocol", "condition") não ficam vazios e \
têm até 300 caracteres. Omita o campo opcional que a issue e as páginas não dizem.\
"""
EDGE_RULES = """\
- Toda aresta liga dois nós declarados em "nodes": "source" e "target" são ids de nós.
- "label" diz o que passa pela aresta; "protocol", o protocolo (HTTPS, SQL, AMQP...).\
"""
INFRA_RULES = """\
- "groups" aninha as fronteiras: "parent" é o id de outro grupo; nenhum grupo fica dentro \
de si mesmo, nem por um caminho de grupos.
- "group" de um nó é o id do grupo mais interno onde ele fica. Usuários e sistemas externos \
ficam sem grupo.
- Não preencha "icon": o desenho escolhe o ícone pelo "type" e pelo provedor.\
"""
KIND_RULES: dict[DiagramKind, str] = {
    "infra_cloud": f"""\
{INFRA_RULES}
- Tipos de grupo: account, region, availability_zone, vpc, subnet ou generic.
- "provider" (aws, azure ou gcp) só nos nós que rodam no provedor.
{EDGE_RULES}""",
    "infra_onprem": f"""\
{INFRA_RULES}
- Tipos de grupo: datacenter, zone, network, rack, cluster ou generic.
- Nó on-premises não tem "provider".
{EDGE_RULES}""",
    "c4_context": f"""\
- C4 nível 1: só pessoas ("person") e sistemas ("system"). Nada de contêiner, banco ou fila.
- O sistema da issue fica com "external": false; sistemas de outros times ou empresas, com \
"external": true.
- "description" diz em uma frase o papel de cada pessoa ou sistema.
{EDGE_RULES}""",
    "c4_container": f"""\
- C4 nível 2 de UM sistema: "system" é a fronteira dele (id, label, description).
- Contêineres ("container", "database", "queue") ficam dentro da fronteira: nunca \
"external": true. Há pelo menos um.
- Pessoas ("person") e outros sistemas ("system", com "external": true quando são de fora) \
ficam fora da fronteira.
- "technology" diz a tecnologia de cada contêiner.
{EDGE_RULES}""",
    "workflow": f"""\
- Nós: "start" (início), "end" (fim), "task" (tarefa) ou "decision" (decisão).
- Toda aresta tem "step": os passos vão de 1 até o número de arestas, sem repetir nem pular.
- As arestas que saem de uma decisão dizem a condição em "label" (ex.: "sim", "não").
{EDGE_RULES}""",
    "sequence": """\
- "participants": cada um com id, label e "type" (person, system, database ou queue).
- "steps" em ordem. Cada passo é uma mensagem {"kind": "message", "source", "target", \
"label", "type": "sync" | "async" | "return"}, uma repetição {"kind": "loop", "condition", \
"steps": [...]} ou uma alternativa {"kind": "alt", "branches": [{"condition", "steps": \
[...]}]}.
- "source" e "target" de toda mensagem são ids de participantes declarados.
- Resposta a uma chamada é "type": "return"; evento publicado numa fila é "async".""",
}


class DiagramOptions(Frozen):
    diagram_kinds: list[DiagramKind] = Field(
        default=list(DEFAULT_KINDS),
        min_length=1,
        description="Os tipos de diagrama a gerar, um ou mais; sem esta opção, C4 nível 1 e 2.",
    )

    @field_validator("diagram_kinds")
    @classmethod
    def _canonical(cls, kinds: list[DiagramKind]) -> list[DiagramKind]:
        """Cada tipo uma vez, na ordem de KINDS: o mesmo pedido gera a mesma página."""
        return [kind for kind in KINDS if kind in kinds]


class DiagramsInput(IssueWithOptionsInput):
    options: DiagramOptions = DiagramOptions()


class DiagramSet(Artifact):
    KIND = "diagramas"
    LABEL = "Diagramas de arquitetura"
    SECTIONS = KINDS

    issue_key: str
    diagrams: list[DiagramModel] = Field(min_length=1)
    sources: list[str] = Field(default_factory=list, description="URLs das páginas lidas.")

    def problems(self) -> list[str]:
        counts = Counter(diagram.kind for diagram in self.diagrams)
        return [f"diagrama {kind} repetido {n} vezes" for kind, n in counts.items() if n > 1]

    def sections(self) -> dict[str, str]:
        """Uma seção por diagrama, com o tipo como nome: a regra que cita `c4_container`
        avalia o texto do C4 nível 2."""
        return {diagram.kind: to_text(diagram) for diagram in self.diagrams}

    def figures(self) -> dict[str, DiagramModel]:
        return {f"{self.issue_key}-{diagram.kind}": diagram for diagram in self.diagrams}

    def page_body(self, svgs: Svgs = NO_SVGS) -> str:
        intro = paragraphs(
            f"Diagramas gerados a partir da issue {self.issue_key} e de {len(self.sources)} "
            "página(s) do Confluence, revisados por uma pessoa antes da publicação. Para "
            "mudar um diagrama, edite o .drawio anexado ou gere de novo a partir da issue."
        )
        parts = [
            heading(f"{KIND_TITLES[model.kind]}: {model.title}")
            + figure_body(name, model, svgs.get(name))
            for name, model in self.figures().items()
        ]
        sources = heading("Páginas de origem") + bullets(self.sources) if self.sources else ""
        return intro + "".join(parts) + sources


def _summary(context: GenerationContext) -> str:
    issue = context.issue
    return " ".join((issue.fields.get("summary") or issue.issue_key).split())


def _sources(context: GenerationContext) -> list[str]:
    return [page.url for page in context.pages]


def fake_diagrams(context: GenerationContext, options: DiagramOptions) -> DiagramSet:
    """Os exemplos da G2 de cada tipo pedido, com o título da issue: prova o encanamento sem
    modelo. O conteúdo dos diagramas é de exemplo, não da issue."""
    summary = _summary(context)

    def adapted(kind: DiagramKind) -> DiagramModel:
        title = f"{summary} — {KIND_TITLES[kind]} (exemplo)"[:300]
        return DIAGRAM_ADAPTER.validate_python({**EXAMPLES[kind].model_dump(), "title": title})

    return DiagramSet(
        issue_key=context.issue.issue_key,
        diagrams=[adapted(kind) for kind in options.diagram_kinds],
        sources=_sources(context),
    )


def diagram_request(kind: DiagramKind, context: GenerationContext) -> str:
    rules = COMMON_RULES.format(kind=kind) + "\n" + KIND_RULES[kind]
    task = (
        f'Gere o diagrama "{KIND_TITLES[kind]}" (kind "{kind}") da arquitetura que a issue e '
        "as páginas do Confluence abaixo descrevem. Mostre o que elas dizem; o que faltar fica "
        'num marcador "[a definir pelo time: ...]" no rótulo.'
    )
    example = EXAMPLES[kind].model_dump(mode="json", exclude_none=True)
    return request(task, rules, DIAGRAM_TYPES[kind].model_json_schema(), context, example)


def diagram_parser(kind: DiagramKind) -> Callable[[str], DiagramModel]:
    """Valida pelo tipo do kind pedido: kind errado ou regra do modelo quebrada vira o erro
    que volta ao modelo no reparo."""
    return lambda text: parse_json(text, DIAGRAM_TYPES[kind])


def write_diagrams(ask: Ask, context: GenerationContext, options: DiagramOptions) -> DiagramSet:
    """Uma pergunta por tipo: cada resposta é um diagrama só, com as regras dele no prompt."""
    return DiagramSet(
        issue_key=context.issue.issue_key,
        diagrams=[
            ask(diagram_request(kind, context), diagram_parser(kind))
            for kind in options.diagram_kinds
        ],
        sources=_sources(context),
    )


DIAGRAMS = GeneratorSpec(
    version="diagramas-v1",
    artifact_type=DiagramSet,
    options_type=DiagramOptions,
    fake=fake_diagrams,
    write=write_diagrams,
    input_type=DiagramsInput,
)
