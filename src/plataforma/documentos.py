"""Os documentos que o agente entrega, cada um com as próprias seções, e o Markdown deles.

Formato dos dados:
- Adr{tipo="adr", titulo, card, contexto, direcionamentos[texto],
  decisoes[Decisao{decisao, porque, mandates, citacoes[Citacao{onde, trecho}]}],
  suposicoes[Suposicao{suposicao, critica}],
  perguntas[Pergunta{quem_perguntou, pergunta, resposta, quem_respondeu}], pendencias[texto],
  consequencias[texto]}. O ADR é o registro da atividade, não só da decisão. Quem respondeu
  vem escrito, nunca deduzido de quem perguntou: o arquiteto pode responder à própria pergunta.
  Uma pergunta sem resposta (resposta null) aparece também nas pendências.
- Curadoria{tipo="curadoria", titulo, card, pedido, criterios[Criterio{criterio, avaliacao}],
  lacunas[texto], mandates[MandateAplicado{codigo, motivo}], suposicoes, perguntas}. O veredito
  do portão chega com o workflow, na U5.

O Markdown sai de uma função pura, com a versão no cabeçalho. O texto de cada item fica numa
linha só, para que nenhum campo abra uma seção nova no meio do documento."""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from plataforma.citacoes import Citacao
from plataforma.textos import Formato, linha, opcional, paragrafos

Texto = Annotated[str, linha(1_000)]
Titulo = Annotated[str, linha(200)]
Card = Annotated[
    str | None,
    Field(
        pattern=r"^[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}$",
        description="A chave do card no Jira, como PSR-482; ou null.",
    ),
]
CodigoDoMandate = Annotated[str, Field(pattern=r"^MAN-[0-9]{2,}$", description="Como MAN-07.")]


class Suposicao(Formato):
    suposicao: Texto = Field(description="O que você supôs sem ter a informação.")
    critica: Texto = Field(description="A crítica: o que pode dar errado se a suposição falhar.")


Lado = Literal["arquiteto", "agente"]
OUTRO: dict[str, Lado] = {"arquiteto": "agente", "agente": "arquiteto"}


class Pergunta(Formato):
    quem_perguntou: Lado = Field(
        description="arquiteto para um porquê do arquiteto; agente para uma pergunta sua ao "
        "arquiteto."
    )
    pergunta: Texto
    resposta: Annotated[str | None, opcional(1_000)] = Field(
        description="A resposta, ou null quando ainda não houve."
    )
    quem_respondeu: Lado | None = Field(
        description="Quem deu a resposta: arquiteto ou agente; null sem resposta. Uma pergunta "
        "que o arquiteto fez e ele mesmo respondeu tem arquiteto nos dois campos."
    )

    @model_validator(mode="before")
    @classmethod
    def _gravada_antes(cls, dados: Any) -> Any:
        """A pergunta gravada antes deste campo: quem respondeu era o outro lado."""
        if isinstance(dados, dict) and "quem_respondeu" not in dados:
            lado = OUTRO.get(dados.get("quem_perguntou")) if dados.get("resposta") else None
            return {**dados, "quem_respondeu": lado}
        return dados


class Decisao(Formato):
    decisao: Texto = Field(description="A decisão, em uma frase.")
    porque: Texto = Field(description="Por que esta decisão, em uma ou duas frases.")
    mandates: list[CodigoDoMandate] = Field(
        max_length=20, description="Os mandates que sustentam a decisão; lista vazia se nenhum."
    )
    citacoes: list[Citacao] = Field(
        default=[],
        max_length=10,
        description="Os trechos das fontes que sustentam a decisão. A plataforma confere cada um "
        "na fonte. Lista vazia se a decisão não vem de uma fonte.",
    )


class Adr(Formato):
    tipo: Literal["adr"] = "adr"
    titulo: Titulo = Field(description="A decisão em poucas palavras.")
    card: Card
    contexto: Annotated[str, paragrafos(8_000)] = Field(
        description="O contexto do card: o problema, o que existe hoje e o que o card pede."
    )
    direcionamentos: list[Texto] = Field(
        max_length=30, description="O que o arquiteto pediu para priorizar ou evitar."
    )
    decisoes: list[Decisao] = Field(min_length=1, max_length=30)
    suposicoes: list[Suposicao] = Field(max_length=30)
    perguntas: list[Pergunta] = Field(max_length=40)
    pendencias: list[Texto] = Field(max_length=30, description="O que falta resolver.")
    consequencias: list[Texto] = Field(max_length=30)


class Criterio(Formato):
    criterio: Texto = Field(description="O critério de aceite, como está no card.")
    avaliacao: Texto = Field(description="Se é testável e o que falta para ser.")


class MandateAplicado(Formato):
    codigo: CodigoDoMandate
    motivo: Texto = Field(description="Por que o mandate vale para este card.")


class Curadoria(Formato):
    tipo: Literal["curadoria"] = "curadoria"
    titulo: Titulo
    card: Card
    pedido: Annotated[str, paragrafos(8_000)] = Field(description="O que o card pede.")
    criterios: list[Criterio] = Field(max_length=40)
    lacunas: list[Texto] = Field(max_length=30, description="O que falta no card.")
    mandates: list[MandateAplicado] = Field(max_length=40)
    suposicoes: list[Suposicao] = Field(max_length=30)
    perguntas: list[Pergunta] = Field(max_length=40)


def _itens(itens: list[str], vazio: str) -> list[str]:
    return [f"- {i}" for i in itens] or [vazio]


def _suposicoes(suposicoes: list[Suposicao]) -> list[str]:
    linhas: list[str] = []
    for s in suposicoes:
        linhas += [f"- {s.suposicao}", f"  - Crítica: {s.critica}"]
    return linhas or ["O agente não registrou suposições."]


def _perguntas(perguntas: list[Pergunta]) -> list[str]:
    linhas: list[str] = []
    for p in perguntas:
        quem = p.quem_respondeu or OUTRO[p.quem_perguntou]
        resposta = f"**Resposta do {quem}:** {p.resposta}" if p.resposta else "_Sem resposta._"
        linhas += [f"- **Pergunta do {p.quem_perguntou}:** {p.pergunta}", f"  - {resposta}"]
    return linhas or ["Nenhuma pergunta registrada."]


def _documento(titulo: str, cabeca: list[str], secoes: list[tuple[str, list[str]]]) -> str:
    partes = [f"# {titulo}", " · ".join(cabeca)]
    for nome, linhas in secoes:
        partes += [f"## {nome}", "\n".join(linhas)]
    return "\n\n".join(partes) + "\n"


def _cabeca(especie: str, card: str | None, versao: int, *extra: str) -> list[str]:
    return [especie, *extra, *([f"card {card}"] if card else []), f"versão {versao}"]


def _adr(a: Adr, versao: int) -> str:
    decisoes = [
        f"{n}. **{d.decisao}** Por quê: {d.porque}"
        + (f" Mandates: {', '.join(d.mandates)}." if d.mandates else "")
        + "".join(f"\n  - Fonte, {c.onde}: “{c.trecho}”" for c in d.citacoes)
        for n, d in enumerate(a.decisoes, 1)
    ]
    sem_resposta = [
        f"Responder à pergunta do {p.quem_perguntou}: {p.pergunta}"
        for p in a.perguntas
        if not p.resposta
    ]
    return _documento(
        a.titulo,
        _cabeca("ADR", a.card, versao, "Proposto"),
        [
            ("Contexto do card", [a.contexto]),
            (
                "Direcionamentos do arquiteto",
                _itens(a.direcionamentos, "O arquiteto não deu direcionamentos."),
            ),
            ("Decisões", decisoes),
            ("Suposições do agente", _suposicoes(a.suposicoes)),
            ("Perguntas e respostas", _perguntas(a.perguntas)),
            ("Pendências", _itens([*a.pendencias, *sem_resposta], "Nenhuma pendência.")),
            ("Consequências", _itens(a.consequencias, "Nenhuma consequência registrada.")),
        ],
    )


def _curadoria(c: Curadoria, versao: int) -> str:
    return _documento(
        c.titulo,
        _cabeca("Relatório de curadoria", c.card, versao),
        [
            ("O que o card pede", [c.pedido]),
            (
                "Critérios de aceite",
                _itens(
                    [f"{k.criterio} Avaliação: {k.avaliacao}" for k in c.criterios],
                    "O card não tem critérios de aceite.",
                ),
            ),
            ("Lacunas", _itens(c.lacunas, "Nenhuma lacuna encontrada.")),
            (
                "Mandates que se aplicam",
                _itens(
                    [f"**{m.codigo}**: {m.motivo}" for m in c.mandates],
                    "Nenhum mandate se aplica.",
                ),
            ),
            ("Suposições do agente", _suposicoes(c.suposicoes)),
            ("Perguntas e respostas", _perguntas(c.perguntas)),
        ],
    )


def markdown(documento: Adr | Curadoria, versao: int) -> str:
    match documento:
        case Adr():
            return _adr(documento, versao)
        case Curadoria():
            return _curadoria(documento, versao)
