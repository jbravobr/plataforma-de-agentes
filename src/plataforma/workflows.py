"""O modelo pronto Curadoria → Artefatos → Revisão: o ponto de partida do formulário de workflow.

Formato dos dados: Rascunho{nome, descricao, fases[FaseDoRascunho]}. É o Workflow ainda sem a
validação do cadastro: a fase traz `agente` None quando nenhum agente cadastrado serve, e o
arquiteto escolhe no formulário antes de salvar."""

from plataforma.cadastros import (
    WORKFLOWS,
    Agente,
    Cadastro,
    Portao,
    Sessao,
    _Formato,
)
from plataforma.cadastros import Artefato as TipoDeArtefato

NOME = "Curadoria → Artefatos → Revisão"
DESCRICAO = (
    "O caminho padrão: cura o card, produz o ADR e o diagrama de fluxo e confere tudo contra "
    "os mandates."
)


class FaseDoRascunho(_Formato):
    nome: str
    agente: int | None
    instrucao: str
    artefatos: list[TipoDeArtefato]
    portao: Portao | None


class Rascunho(_Formato):
    nome: str
    descricao: str
    fases: list[FaseDoRascunho]


def _produz(artefatos: list[TipoDeArtefato]):
    return lambda a: set(artefatos) <= set(a.artefatos)


def _revisa(a: Agente) -> bool:
    return a.fontes.mandates and not a.artefatos


FASES = (
    (
        "Curadoria",
        "Leia o card e diga se ele está pronto para virar solução: o objetivo, os critérios de "
        "aceite e o volume esperado. Entregue o relatório de curadoria.",
        ["curadoria"],
        "O card tem objetivo, critérios de aceite e volume esperado.",
    ),
    (
        "Artefatos",
        "A partir do card e da curadoria, proponha a solução. Entregue o ADR com as decisões e o "
        "porquê de cada uma, e o diagrama de fluxo da solução.",
        ["adr", "fluxo"],
        None,
    ),
    (
        "Revisão",
        "Confira o ADR e os diagramas das fases anteriores contra o card, o direcionamento e os "
        "mandates que se aplicam. Registre como crítica cada ponto que não atende um mandate, "
        "citando o código dele, e como pergunta cada par de regras que não vale junto, com os dois "
        "trechos e um caso concreto.",
        [],
        "Os artefatos respeitam os mandates que se aplicam.",
    ),
)


def modelo_pronto(agentes: list[Cadastro[Agente]], nome_livre: str = NOME) -> Rascunho:
    """O modelo com o agente de cada fase sugerido: o primeiro que entrega os artefatos da fase,
    e, na revisão, o primeiro que lê mandates e não entrega artefato."""

    def sugerir(artefatos: list[TipoDeArtefato]) -> int | None:
        serve = _produz(artefatos) if artefatos else _revisa
        return next((a.numero for a in agentes if serve(a.conteudo)), None)

    return Rascunho(
        nome=nome_livre,
        descricao=DESCRICAO,
        fases=[
            FaseDoRascunho(
                nome=nome,
                agente=sugerir(artefatos),
                instrucao=instrucao,
                artefatos=artefatos,
                portao=None if criterio is None else Portao(criterio=criterio),
            )
            for nome, instrucao, artefatos, criterio in FASES
        ],
    )


def nome_livre(sessao: Sessao) -> str:
    """O nome do modelo, ou com “(cópia)” quando já existe um workflow com ele."""
    n = 1
    nome = NOME
    while sessao.numero_do_nome(WORKFLOWS, nome) is not None:
        nome = f"{NOME} (cópia)" if n == 1 else f"{NOME} (cópia {n})"
        n += 1
    return nome
