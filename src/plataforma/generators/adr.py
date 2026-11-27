"""Agente adr_writer: um ADR no formato MADR para a decisão que a issue pede."""

from collections import Counter
from collections.abc import Callable
from datetime import date as Date
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from plataforma.confluence.storage import bullets, heading, paragraphs
from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.model import DIAGRAM_ADAPTER, DiagramModel, Text
from plataforma.diagrams.text import to_text
from plataforma.domain import Frozen
from plataforma.evaluation.prompt import parse_json
from plataforma.generation.figures import NO_SVGS, Svgs, figure_body
from plataforma.generation.types import Artifact, GenerationContext
from plataforma.generators.prompt import request
from plataforma.generators.spec import Ask, GeneratorSpec, NoOptions, without_problems

LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


def _key(name: str) -> str:
    return " ".join(name.casefold().split())


class ConsideredOption(Frozen):
    name: Text = Field(description="Nome curto da opção; a decisão cita este nome.")
    description: LongText = Field(description="O que a opção é, em uma ou duas frases.")
    pros: list[Text] = Field(min_length=1, description="Prós: o que a opção tem de bom.")
    cons: list[Text] = Field(min_length=1, description="Contras: o que a opção tem de ruim.")


class AdrDraft(Frozen):
    """O ADR como o modelo escreve: status, data, issue e links vêm do código."""

    title: Text = Field(description="A decisão em uma frase curta.")
    context: LongText = Field(
        description="Contexto e problema: a situação de hoje e a pergunta que a decisão responde."
    )
    drivers: list[Text] = Field(
        min_length=1, description="Direcionadores da decisão: requisitos, restrições e forças."
    )
    options: list[ConsideredOption] = Field(min_length=2, description="Opções consideradas.")
    chosen_option: Text = Field(description="O nome exato de uma das opções consideradas.")
    justification: LongText = Field(
        description="Por que a opção escolhida vence as outras, ligada aos direcionadores."
    )
    positive_consequences: list[Text] = Field(min_length=1)
    negative_consequences: list[Text] = Field(min_length=1)
    diagram: DiagramModel | None = Field(
        default=None, description="Opcional: um diagrama que ajude a entender a decisão."
    )


class AdrDocument(Artifact, AdrDraft):
    KIND = "adr"
    LABEL = "ADR"
    SECTIONS = (
        "titulo",
        "contexto",
        "direcionadores",
        "opcoes",
        "decisao",
        "consequencias",
        "diagrama",
        "links",
    )

    issue_key: str
    status: Literal["proposto"] = "proposto"
    date: Date
    sources: list[str] = Field(default_factory=list, description="URLs das páginas lidas.")

    def problems(self) -> list[str]:
        names = Counter(_key(option.name) for option in self.options)
        repeated = [
            f"opção '{option.name}' repetida; cada opção tem um nome próprio"
            for option in self.options
            if names[_key(option.name)] > 1
        ]
        chosen = [] if _key(self.chosen_option) in names else [
            f"a decisão escolhe '{self.chosen_option}', que não está entre as opções "
            "consideradas: " + ", ".join(f"'{option.name}'" for option in self.options)
        ]
        return list(dict.fromkeys(repeated)) + chosen

    def _option_text(self, option: ConsideredOption) -> str:
        return "\n".join(
            [
                f"Opção: {option.name}",
                option.description,
                "Prós:",
                *(f"- {pro}" for pro in option.pros),
                "Contras:",
                *(f"- {con}" for con in option.cons),
            ]
        )

    def sections(self) -> dict[str, str]:
        """MADR por seção; `diagrama` só existe quando o ADR tem diagrama."""
        diagram = {"diagrama": to_text(self.diagram)} if self.diagram else {}
        return {
            "titulo": self.title,
            "contexto": self.context,
            "direcionadores": "\n".join(f"- {driver}" for driver in self.drivers),
            "opcoes": "\n\n".join(self._option_text(option) for option in self.options),
            "decisao": f"Opção escolhida: {self.chosen_option}\n{self.justification}",
            "consequencias": "\n".join(
                [
                    "Positivas:",
                    *(f"- {item}" for item in self.positive_consequences),
                    "Negativas:",
                    *(f"- {item}" for item in self.negative_consequences),
                ]
            ),
            **diagram,
            "links": "\n".join([f"Issue: {self.issue_key}", *self.sources]),
        }

    def figures(self) -> dict[str, DiagramModel]:
        return {f"{self.issue_key}-adr-{self.diagram.kind}": self.diagram} if self.diagram else {}

    def page_body(self, svgs: Svgs = NO_SVGS) -> str:
        """A ordem do modelo MADR: contexto, direcionadores, opções, decisão e consequências,
        prós e contras de cada opção, diagrama e links."""
        options = "".join(
            heading(option.name, 3)
            + paragraphs(option.description)
            + paragraphs("Prós:")
            + bullets(option.pros)
            + paragraphs("Contras:")
            + bullets(option.cons)
            for option in self.options
        )
        figures = "".join(
            heading("Diagrama") + figure_body(name, model, svgs.get(name))
            for name, model in self.figures().items()
        )
        return "".join(
            [
                paragraphs(
                    f"Decisão: {self.title}\nStatus: {self.status}\nData: "
                    f"{self.date.isoformat()}\nIssue: {self.issue_key}"
                ),
                heading("Contexto e problema"),
                paragraphs(self.context),
                heading("Direcionadores da decisão"),
                bullets(self.drivers),
                heading("Opções consideradas"),
                bullets([option.name for option in self.options]),
                heading("Decisão"),
                paragraphs(f"Opção escolhida: {self.chosen_option}.\n{self.justification}"),
                heading("Consequências", 3),
                paragraphs("Positivas:"),
                bullets(self.positive_consequences),
                paragraphs("Negativas:"),
                bullets(self.negative_consequences),
                heading("Prós e contras das opções"),
                options,
                figures,
                heading("Links"),
                bullets([f"Issue {self.issue_key}", *self.sources]),
            ]
        )


def document(draft: AdrDraft, context: GenerationContext) -> AdrDocument:
    """O rascunho com o que o código sabe: issue, data da leitura da issue e páginas lidas."""
    issue = context.issue
    return AdrDocument(
        **dict(draft),
        issue_key=issue.issue_key,
        date=issue.fetched_at.date(),
        sources=[page.url for page in context.pages],
    )


def fake_adr(context: GenerationContext, options: NoOptions) -> AdrDocument:
    """ADR de exemplo, determinístico: a opção escolhida é o título da issue contra manter
    como está; o contexto é a descrição e a primeira linha de cada página; há diagrama (C4
    nível 1 de exemplo) só quando a issue tem páginas ligadas. Prova o encanamento, não
    decide nada."""
    issue = context.issue
    summary = " ".join((issue.fields.get("summary") or issue.issue_key).split())
    description = (issue.fields.get("description") or "").strip()
    lines = [f"{page.title}: {(page.text.splitlines() or [''])[0]}" for page in context.pages]
    diagram = None
    if context.pages:
        title = f"{summary} — contexto (exemplo)"[:300]
        diagram = DIAGRAM_ADAPTER.validate_python(
            {**EXAMPLES["c4_context"].model_dump(), "title": title}
        )
    draft = AdrDraft(
        title=f"[exemplo] {summary}"[:300],
        context="\n".join([description or "[a definir pelo time: contexto]", *lines]),
        drivers=[f"[exemplo] Atender ao que a issue {issue.issue_key} pede"],
        options=[
            ConsideredOption(
                name="Manter como está",
                description="[exemplo] Não mudar nada agora.",
                pros=["[exemplo] Nenhum esforço de mudança"],
                cons=["[exemplo] O problema da issue continua"],
            ),
            ConsideredOption(
                name=summary[:300],
                description=f"[exemplo] Fazer o que a issue {issue.issue_key} descreve.",
                pros=["[exemplo] Resolve o problema da issue"],
                cons=["[exemplo] Custo e risco da mudança"],
            ),
        ],
        chosen_option=summary[:300],
        justification="[exemplo] O gerador fake escolhe sempre a mudança pedida na issue.",
        positive_consequences=["[exemplo] O problema da issue deixa de existir"],
        negative_consequences=["[exemplo] Custo de implantação e risco durante a troca"],
        diagram=diagram,
    )
    return document(draft, context)


RULES = """\
- "title": a decisão em uma frase curta (ex.: "Usar RDS PostgreSQL para o banco de pedidos").
- "context": a situação de hoje e a pergunta que a decisão responde, com o motivo da mudança.
- "drivers": os direcionadores (requisitos, restrições, forças), um por item.
- "options": pelo menos duas opções, cada uma com nome próprio, "description", pelo menos \
um pró em "pros" e pelo menos um contra em "cons". Inclua as opções que a issue e as páginas \
citam; se citam só uma, inclua a alternativa de manter como está.
- "chosen_option": o nome exato de uma das opções de "options".
- "justification": por que a escolhida vence as outras, ligada aos direcionadores.
- "positive_consequences" e "negative_consequences": pelo menos uma de cada. As negativas \
dizem custo, risco ou esforço.
- "diagram": opcional; inclua só se um diagrama ajudar a entender a decisão. Ele segue as \
regras do tipo: ids únicos que começam com letra, arestas só entre nós declarados, workflow \
com passos 1..n sem repetir nem pular, C4 nível 1 só com pessoas e sistemas, C4 nível 2 com \
os contêineres dentro de uma fronteira de sistema. Sem diagrama, omita o campo.
- Não escreva status, data, issue nem links: o servidor preenche.\
"""


def adr_request(context: GenerationContext) -> str:
    task = (
        "Escreva um ADR (Architecture Decision Record) no formato MADR para a decisão de "
        "arquitetura que a issue pede, a partir da issue e das páginas do Confluence abaixo."
    )
    return request(task, RULES, AdrDraft.model_json_schema(), context)


def adr_parser(context: GenerationContext) -> Callable[[str], AdrDocument]:
    """Esquema e regras do ADR (opção escolhida entre as consideradas, nomes únicos): o que
    falhar volta ao modelo no reparo."""
    return lambda text: without_problems(document(parse_json(text, AdrDraft), context))


def write_adr(ask: Ask, context: GenerationContext, options: NoOptions) -> AdrDocument:
    return ask(adr_request(context), adr_parser(context))


ADR = GeneratorSpec(
    version="adr-v1",
    artifact_type=AdrDocument,
    options_type=NoOptions,
    fake=fake_adr,
    write=write_adr,
)
