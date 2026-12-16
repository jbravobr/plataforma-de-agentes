"""A revisão de uma execução: o arquiteto responde às perguntas, confere as suposições e aceita
ou pede ajuste em cada artefato. Tudo por controles web; o arquiteto nunca edita arquivos.

O formato (Revisao, DecisaoDeArtefato, Resposta, Entrega) fica dentro da Execucao, em
execucoes.py. Aqui ficam:
- as mudanças puras (Execucao, agora, artefatos, ...) → Execucao. Cada uma confere o estado na
  tabela de transições: só esperando_revisao, pronta_para_entrega e entregue aceitam a revisão;
- a regra que abre a entrega (`pendencias`): todo artefato aceito na versão mais nova e toda
  pergunta respondida. Depois de cada mudança, a execução fica pronta_para_entrega ou volta a
  esperando_revisao por essa regra, e o que já tinha saído na entrega fica pendente de novo;
- o ADR da revisão: o ADR do agente com as respostas do arquiteto (quem_respondeu=arquiteto), as
  suposições conferidas e os ajustes pedidos. Toda mudança que ele mostra devolve o ADR aceito
  para decidir;
- o ajuste: roda de novo o agente da fase que entregou o artefato, pelo mesmo caminho do modelo,
  com o comentário e as respostas. A nova versão volta para a revisão."""

import logging
import re
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field
from pydantic_core import PydanticCustomError

from plataforma import agente as agentes
from plataforma.artefatos import ESPECIES, Artefato, Artefatos, Autor, Origem
from plataforma.cadastros import Artefato as TipoDeArtefato
from plataforma.cadastros import NaoExiste, _Formato
from plataforma.configuracoes import utf8
from plataforma.conversas import Pensando, Uso
from plataforma.documentos import Adr, Curadoria, Pergunta, markdown
from plataforma.execucoes import (
    NA_REVISAO,
    PLATAFORMA,
    Aceito,
    Acompanhamento,
    Ajuste,
    Ambiente,
    Card,
    ConferenciaDaSuposicao,
    Confirmada,
    Corrigida,
    EstadoDaExecucao,
    Execucao,
    Execucoes,
    Pendente,
    Registro,
    Resposta,
    _estado,
    _evento,
    _no_passo,
)

logger = logging.getLogger(__name__)

ARQUITETO = "Arquiteto"
Situacao = Literal["aceito", "refazendo", "para_decidir"]


class ForaDaRevisao(Exception):
    """O pedido não cabe no estado da execução ou da versão; a frase vai ao arquiteto."""


FORA: dict[EstadoDaExecucao, str] = {
    "na_fila": "A execução ainda está na fila. A revisão abre quando a última fase terminar.",
    "em_andamento": "Os agentes ainda estão trabalhando. A revisão abre quando a última fase "
    "terminar.",
    "em_ajuste": "Um agente está refazendo um artefato. Espere a nova versão chegar.",
    "entregando": "A entrega está em curso. Espere ela terminar.",
    "falhou": "A execução parou antes da revisão. Dispare o workflow de novo.",
    "interrompida": "A execução foi interrompida antes da revisão. Retome-a na tela da execução.",
}


# --- O que a revisão lê dos artefatos ----------------------------------------------------------


def nome(a: Artefato) -> str:
    return f"{ESPECIES[a.tipo].nome} “{a.versoes[-1].titulo}”"


def situacao(ex: Execucao, a: Artefato) -> Situacao:
    """O aceite vale só para a versão aceita: uma versão nova volta a ficar para decidir."""
    match ex.revisao.decisoes.get(a.id):
        case Aceito(versao=versao) if versao == a.versoes[-1].versao:
            return "aceito"
        case Ajuste():
            return "refazendo"
    return "para_decidir"


def _codigos(registros: list[Registro]) -> str:
    codigos = [r.codigo for r in registros]
    return ", ".join(codigos[:-1]) + f" e {codigos[-1]}" if len(codigos) > 1 else codigos[0]


def pendencias(ex: Execucao, artefatos: list[Artefato]) -> list[str]:
    """O que falta para a entrega abrir, numa frase por item. Lista vazia: pode entregar."""
    faltam: list[str] = []
    sem_resposta = [
        r for r in ex.registros if r.tipo == "pergunta" and r.codigo not in ex.revisao.respostas
    ]
    if sem_resposta:
        faltam.append(f"Responder {_codigos(sem_resposta)}.")
    if not artefatos:
        faltam.append("A execução não entregou artefatos: não há o que entregar.")
    para_decidir = [a for a in artefatos if situacao(ex, a) != "aceito"]
    if para_decidir:
        faltam.append(f"Aceitar {'; '.join(nome(a) for a in para_decidir)}.")
    return faltam


# --- O ADR da revisão ------------------------------------------------------------------------


def _normal(texto: str) -> str:
    return " ".join(texto.casefold().split())


def adr_da_revisao(adr: Adr, ex: Execucao, artefatos: list[Artefato]) -> Adr:
    """O ADR do agente com o que o arquiteto fez na revisão: as respostas às perguntas da
    execução, as suposições que ele confirmou ou corrigiu e os ajustes que pediu. A pergunta do
    agente com o mesmo texto de uma pergunta da execução dá lugar a ela."""
    perguntas = [r for r in ex.registros if r.tipo == "pergunta"]
    da_execucao = {_normal(r.texto) for r in perguntas}
    respondidas: list[Pergunta] = []
    for r in perguntas:
        resposta = ex.revisao.respostas.get(r.codigo)
        respondidas.append(
            Pergunta(
                quem_perguntou="agente",
                pergunta=r.texto,
                resposta=resposta.texto if resposta else None,
                quem_respondeu="arquiteto" if resposta else None,
            )
        )
    conferidas: list[str] = []
    for r in ex.registros:
        match ex.revisao.suposicoes.get(r.codigo):
            case Confirmada():
                conferidas.append(f"Confirmou a suposição {r.codigo}: {r.texto}")
            case Corrigida(correcao=correcao):
                conferidas.append(f"Corrigiu a suposição {r.codigo} ({r.texto}): {correcao}")
    ajustes = [
        f"Pediu ajuste no {ESPECIES[a.tipo].nome} “{antes.titulo}” (versão {antes.versao}): "
        f"{depois.nota}"
        for a in artefatos
        for antes, depois in zip(a.versoes, a.versoes[1:], strict=False)
        if depois.nota
    ]
    return adr.model_copy(
        update={
            "perguntas": [
                *(p for p in adr.perguntas if _normal(p.pergunta) not in da_execucao),
                *respondidas,
            ],
            "direcionamentos": [*adr.direcionamentos, *conferidas, *ajustes],
        }
    )


def documento(a: Artefato, ex: Execucao, artefatos: list[Artefato]) -> str | None:
    """O Markdown que o arquiteto aceita e que sai na entrega; None para um diagrama."""
    v = a.versoes[-1]
    match v.conteudo:
        case Adr():
            return markdown(adr_da_revisao(v.conteudo, ex, artefatos), v.versao)
        case Curadoria():
            return markdown(v.conteudo, v.versao)
    return None


# --- As mudanças, puras ----------------------------------------------------------------------


def _na_revisao(ex: Execucao) -> None:
    if ex.estado not in NA_REVISAO:
        raise ForaDaRevisao(FORA[ex.estado])


def _registro(ex: Execucao, codigo: str, tipo: Literal["pergunta", "suposicao"]) -> Registro:
    achado = next((r for r in ex.registros if r.codigo == codigo and r.tipo == tipo), None)
    if achado is None:
        oque = "a pergunta" if tipo == "pergunta" else "a suposição"
        raise NaoExiste(f"A execução {ex.id} não tem {oque} {codigo}.")
    return achado


def _artefato(artefatos: list[Artefato], id_: int) -> Artefato:
    achado = next((a for a in artefatos if a.id == id_), None)
    if achado is None:
        raise NaoExiste(f"O artefato {id_} não é desta execução.")
    return achado


def _na_versao(a: Artefato, versao: int) -> None:
    atual = a.versoes[-1].versao
    if versao != atual:
        raise ForaDaRevisao(
            f"O {nome(a)} está na versão {atual}, e você decidiu a versão {versao}. Confira a "
            "versão nova antes de decidir."
        )


def _sem_aceite_do_adr(decisoes: dict[int, Any], artefatos: list[Artefato]) -> dict[int, Any]:
    adrs = {a.id for a in artefatos if a.tipo == "adr"}
    return {n: d for n, d in decisoes.items() if not (n in adrs and isinstance(d, Aceito))}


def _situar(ex: Execucao, artefatos: list[Artefato]) -> Execucao:
    """Depois de uma mudança na revisão: o que já tinha saído na entrega ficou velho e volta a
    pendente (a página e o comentário ficam guardados para sair de novo no mesmo lugar), e a
    regra decide entre pronta_para_entrega e esperando_revisao."""
    entrega = ex.entrega.model_copy(
        update={"confluence": Pendente(), "jira": Pendente(), "download": Pendente()}
    )
    ex = ex.model_copy(update={"entrega": entrega, "motivo": None})
    alvo = "esperando_revisao" if pendencias(ex, artefatos) else "pronta_para_entrega"
    return ex if ex.estado == alvo else _estado(ex, alvo)


def _revisada(
    ex: Execucao,
    agora: datetime,
    artefatos: list[Artefato],
    texto: str,
    adr_muda: bool,
    **mudancas: Any,
) -> Execucao:
    revisao = ex.revisao.model_copy(update=mudancas)
    if adr_muda:
        decisoes = _sem_aceite_do_adr(revisao.decisoes, artefatos)
        revisao = revisao.model_copy(update={"decisoes": decisoes})
    ex = _evento(ex.model_copy(update={"revisao": revisao}), agora, ARQUITETO, texto, "revisao")
    return _situar(ex, artefatos)


def responder(
    ex: Execucao, agora: datetime, artefatos: list[Artefato], codigo: str, texto: str
) -> Execucao:
    """A resposta entra no ADR: o ADR aceito volta para decidir."""
    _na_revisao(ex)
    _registro(ex, codigo, "pergunta")
    antes = ex.revisao.respostas.get(codigo)
    if antes is not None and antes.texto == texto:
        return ex
    respostas = {**ex.revisao.respostas, codigo: Resposta(texto=texto, em=agora)}
    feito = "Editou a resposta de" if antes else "Respondeu"
    return _revisada(ex, agora, artefatos, f"{feito} {codigo}: {texto}", True, respostas=respostas)


def conferir(
    ex: Execucao,
    agora: datetime,
    artefatos: list[Artefato],
    codigo: str,
    correcao: str | None,
) -> Execucao:
    """Sem correção, o arquiteto confirma a suposição; com ela, corrige. As duas entram no ADR."""
    _na_revisao(ex)
    _registro(ex, codigo, "suposicao")
    antes = ex.revisao.suposicoes.get(codigo)
    if (correcao is None and isinstance(antes, Confirmada)) or (
        isinstance(antes, Corrigida) and antes.correcao == correcao
    ):
        return ex
    conferencia: ConferenciaDaSuposicao = (
        Confirmada(em=agora) if correcao is None else Corrigida(correcao=correcao, em=agora)
    )
    texto = (
        f"Confirmou a suposição {codigo}."
        if correcao is None
        else f"Corrigiu a suposição {codigo}: {correcao}"
    )
    suposicoes = {**ex.revisao.suposicoes, codigo: conferencia}
    return _revisada(ex, agora, artefatos, texto, True, suposicoes=suposicoes)


def aceitar(
    ex: Execucao, agora: datetime, artefatos: list[Artefato], id_: int, versao: int
) -> Execucao:
    _na_revisao(ex)
    a = _artefato(artefatos, id_)
    _na_versao(a, versao)
    if situacao(ex, a) == "aceito":
        return ex
    decisoes = {**ex.revisao.decisoes, id_: Aceito(versao=versao, em=agora)}
    texto = f"Aceitou o {nome(a)} (versão {versao})."
    return _revisada(ex, agora, artefatos, texto, False, decisoes=decisoes)


def desfazer_aceite(ex: Execucao, agora: datetime, artefatos: list[Artefato], id_: int) -> Execucao:
    _na_revisao(ex)
    a = _artefato(artefatos, id_)
    if situacao(ex, a) != "aceito":
        return ex
    decisoes = {n: d for n, d in ex.revisao.decisoes.items() if n != id_}
    texto = f"Desfez o aceite do {nome(a)}."
    return _revisada(ex, agora, artefatos, texto, False, decisoes=decisoes)


def fase_do_artefato(ex: Execucao, id_: int) -> int | None:
    """A fase que entregou o artefato pela primeira vez."""
    return next(
        (i for i, p in enumerate(ex.passos) if any(e.id == id_ for e in p.rastro.artefatos)),
        None,
    )


def pedir_ajuste(
    ex: Execucao,
    agora: datetime,
    artefatos: list[Artefato],
    id_: int,
    versao: int,
    comentario: str,
) -> Execucao:
    """O artefato vai para o agente da fase que o entregou; a execução fica em_ajuste até a
    versão nova chegar. Um aceito precisa ser desfeito antes: o aceite é uma decisão."""
    _na_revisao(ex)
    a = _artefato(artefatos, id_)
    _na_versao(a, versao)
    if situacao(ex, a) == "aceito":
        raise ForaDaRevisao(f"O {nome(a)} está aceito. Desfaça o aceite antes de pedir ajuste.")
    if fase_do_artefato(ex, id_) is None:
        raise ForaDaRevisao(f"Nenhuma fase desta execução entregou o {nome(a)}.")
    decisoes = _sem_aceite_do_adr(ex.revisao.decisoes, artefatos)
    decisoes = {**decisoes, id_: Ajuste(versao=versao, comentario=comentario, em=agora)}
    revisao = ex.revisao.model_copy(update={"decisoes": decisoes})
    ex = _estado(ex.model_copy(update={"revisao": revisao}), "em_ajuste")
    texto = f"Pediu ajuste no {nome(a)} (versão {versao}): {comentario}"
    return _evento(ex, agora, ARQUITETO, texto, "revisao")


def _somar(antes: Uso | None, agora: Uso) -> Uso:
    if antes is None:
        return agora
    custo = (
        None
        if antes.custo_usd is None or agora.custo_usd is None
        else antes.custo_usd + agora.custo_usd
    )
    return Uso(
        tokens_entrada=antes.tokens_entrada + agora.tokens_entrada,
        tokens_saida=antes.tokens_saida + agora.tokens_saida,
        custo_usd=custo,
    )


def terminar_ajuste(
    ex: Execucao,
    agora: datetime,
    id_: int,
    quem: str,
    nova: int | None,
    motivo: str | None,
    uso: Uso | None,
) -> Execucao:
    """O ajuste acabou, com a versão nova ou com o motivo de não ter saído. O Ajuste sai das
    decisões: o artefato fica para decidir. O uso do modelo soma no da fase."""
    decisoes = {n: d for n, d in ex.revisao.decisoes.items() if n != id_}
    ex = ex.model_copy(update={"revisao": ex.revisao.model_copy(update={"decisoes": decisoes})})
    i = fase_do_artefato(ex, id_)
    if uso is not None and i is not None:
        ex = _no_passo(ex, i, uso=_somar(ex.passos[i].uso, uso))
    ex = _estado(ex, "esperando_revisao", motivo)
    if motivo is not None:
        return _evento(ex, agora, PLATAFORMA, motivo, "falha")
    return _evento(ex, agora, quem, f"Entregou a versão {nova} com o ajuste pedido.", "artefato")


# --- O ajuste: o agente da fase de novo, pelo mesmo caminho do modelo --------------------------


def mensagem_do_ajuste(ex: Execucao, i: int, a: Artefato, ajuste: Ajuste) -> dict[str, Any]:
    passo = ex.passos[i]
    return {
        "workflow": ex.workflow.nome,
        "fase": {
            "numero": i + 1,
            "de": len(ex.passos),
            "nome": passo.fase.nome,
            "instrucao": passo.fase.instrucao,
        },
        "resumo_da_fase": passo.resumo,
        "card": {"chave": ex.card.chave, "titulo": ex.card.titulo, "origem": ex.card.origem},
        "direcionamento_do_arquiteto": ex.direcionamento or None,
        "ajuste": {
            "artefato": a.id,
            "tipo": ESPECIES[a.tipo].nome,
            "versao": ajuste.versao,
            "comentario": ajuste.comentario,
        },
        "respostas_do_arquiteto": [
            {"codigo": r.codigo, "pergunta_do_agente": r.texto, "resposta": resposta.texto}
            for r in ex.registros
            if (resposta := ex.revisao.respostas.get(r.codigo)) is not None
        ],
        "suposicoes_conferidas": [
            {
                "codigo": r.codigo,
                "suposicao_do_agente": r.texto,
                "conferencia": c.tipo,
                "correcao": c.correcao if isinstance(c, Corrigida) else None,
            }
            for r in ex.registros
            if (c := ex.revisao.suposicoes.get(r.codigo)) is not None
        ],
    }


def executar_ajuste(acompanhamento: Acompanhamento, id_: int, ambiente: Ambiente) -> Execucao:
    """Roda o agente da fase que entregou o artefato, na versão atual do cadastro, só com a
    entrega daquele artefato. Uma falha do provedor não tem nova tentativa: o ajuste volta para
    a revisão com o motivo, e o arquiteto pede de novo."""
    ex = acompanhamento.atual
    ajuste = ex.revisao.decisoes[id_]
    assert isinstance(ajuste, Ajuste)
    armazem = ambiente.agente.artefatos
    a = armazem.ler(id_)
    i = fase_do_artefato(ex, id_)
    assert i is not None
    passo = ex.passos[i]
    cadastro = ambiente.agentes(passo.fase.agente)
    if cadastro is None:
        motivo = (
            f"O agente da fase {i + 1}, {passo.fase.nome}, foi excluído: o ajuste do {nome(a)} "
            "não saiu. Aceite a versão que existe ou dispare o workflow de novo."
        )
        return acompanhamento.mudar(terminar_ajuste, id_, PLATAFORMA, None, motivo, None)
    autor = Autor(numero=cadastro.numero, versao=cadastro.versao, nome=cadastro.conteudo.nome)
    origem = Origem(tipo="execucao", id=ex.id)
    pedido = agentes.PedidoDaFase(
        agente=cadastro.conteudo,
        mensagem=agentes.mensagem_da_fase(
            mensagem_do_ajuste(ex, i, a, ajuste), armazem.atuais(origem)
        ),
        artefatos=[a.tipo],
        criterio=None,
        entrega=agentes.Entrega(armazem, origem, autor, ajuste.comentario, so_substitui=id_),
        extras=[],
        onde=agentes.NO_AJUSTE,
    )
    vistos = 0

    def ao_mudar(pensando: Pensando) -> None:
        nonlocal vistos
        novos, vistos = pensando.andamento[vistos:], len(pensando.andamento)
        for texto in novos:
            acompanhamento.mudar(_evento, autor.nome, texto, "andamento")

    resultado = agentes.rodar_fase(pedido, ao_mudar, ambiente.agente)
    nova = armazem.ler(id_).versoes[-1].versao
    if isinstance(resultado, agentes.ProvedorFalhou):
        motivo = f"O ajuste do {nome(a)} não saiu: {resultado.titulo}. {' '.join(resultado.linhas)}"
        return acompanhamento.mudar(terminar_ajuste, id_, autor.nome, None, motivo.strip(), None)
    if nova > ajuste.versao:
        return acompanhamento.mudar(terminar_ajuste, id_, autor.nome, nova, None, resultado.uso)
    motivo = (
        f"O modelo recusou o ajuste do {nome(a)}. Reformule o comentário e peça de novo."
        if isinstance(resultado, agentes.Recusada)
        else f"O agente terminou sem entregar uma versão nova do {nome(a)}. Peça o ajuste de novo."
    )
    return acompanhamento.mudar(terminar_ajuste, id_, autor.nome, None, motivo, resultado.uso)


def falha_inesperada_no_ajuste(exc: BaseException) -> str:
    return (
        f"A plataforma falhou ao rodar o ajuste (erro interno {type(exc).__name__}). Peça o "
        "ajuste de novo."
    )


# --- O que a web lê e envia --------------------------------------------------------------------


class PerguntaNaRevisao(_Formato):
    codigo: str
    texto: str
    fase: int
    nome_da_fase: str
    autor: str
    resposta: Resposta | None


class SuposicaoNaRevisao(_Formato):
    codigo: str
    texto: str
    fase: int
    nome_da_fase: str
    autor: str
    conferencia: ConferenciaDaSuposicao | None


class ArtefatoNaRevisao(_Formato):
    id: int
    tipo: TipoDeArtefato
    titulo: str
    versao: int
    versoes: int
    autor: str
    nota: str
    situacao: Situacao
    fase: int | None
    png_pronto: bool
    documento: str | None


class VistaDaRevisao(_Formato):
    id: int
    estado: EstadoDaExecucao
    motivo: str | None
    card: Card
    workflow: str
    perguntas: list[PerguntaNaRevisao]
    suposicoes: list[SuposicaoNaRevisao]
    artefatos: list[ArtefatoNaRevisao]
    pendencias: list[str]


def _ordem(codigo: str) -> int:
    return int(codigo[1:])


def vista(ex: Execucao, artefatos: list[Artefato]) -> VistaDaRevisao:
    """As perguntas sem resposta vêm primeiro, e dentro de cada grupo, pela fase."""

    def fase(r: Registro) -> tuple[int, str]:
        return r.fase, ex.passos[r.fase - 1].fase.nome

    perguntas = [
        PerguntaNaRevisao(
            codigo=r.codigo,
            texto=r.texto,
            fase=r.fase,
            nome_da_fase=fase(r)[1],
            autor=r.autor,
            resposta=ex.revisao.respostas.get(r.codigo),
        )
        for r in ex.registros
        if r.tipo == "pergunta"
    ]
    suposicoes = [
        SuposicaoNaRevisao(
            codigo=r.codigo,
            texto=r.texto,
            fase=r.fase,
            nome_da_fase=fase(r)[1],
            autor=r.autor,
            conferencia=ex.revisao.suposicoes.get(r.codigo),
        )
        for r in ex.registros
        if r.tipo == "suposicao"
    ]
    return VistaDaRevisao(
        id=ex.id,
        estado=ex.estado,
        motivo=ex.motivo,
        card=ex.card,
        workflow=ex.workflow.nome,
        perguntas=sorted(
            perguntas, key=lambda p: (p.resposta is not None, p.fase, _ordem(p.codigo))
        ),
        suposicoes=sorted(
            suposicoes, key=lambda s: (s.conferencia is not None, s.fase, _ordem(s.codigo))
        ),
        artefatos=[
            ArtefatoNaRevisao(
                id=a.id,
                tipo=a.tipo,
                titulo=a.versoes[-1].titulo,
                versao=a.versoes[-1].versao,
                versoes=len(a.versoes),
                autor=a.versoes[-1].autor.nome,
                nota=a.versoes[-1].nota,
                situacao=situacao(ex, a),
                fase=None if (i := fase_do_artefato(ex, a.id)) is None else i + 1,
                png_pronto=all(arq.pronto for arq in a.versoes[-1].arquivos),
                documento=documento(a, ex, artefatos),
            )
            for a in artefatos
        ],
        pendencias=pendencias(ex, artefatos),
    )


def _texto(maximo: int, vazio: str) -> AfterValidator:
    def validar(texto: str) -> str:
        texto = " ".join(utf8(texto).split())
        if not texto:
            raise PydanticCustomError("campo", vazio)
        if len(texto) > maximo:
            raise PydanticCustomError("campo", f"Use até {maximo} caracteres.")
        return texto

    return AfterValidator(validar)


CODIGO = re.compile(r"[PS][1-9][0-9]{0,4}")


class RespostaEnviada(_Formato):
    texto: Annotated[str, _texto(1_000, "Escreva a resposta.")]


class ConferenciaEnviada(_Formato):
    """correcao null confirma a suposição; um texto a corrige."""

    correcao: Annotated[str, _texto(1_000, "Escreva a correção.")] | None = None


class AceiteEnviado(_Formato):
    versao: int = Field(ge=1, le=2**31)


class AjusteEnviado(_Formato):
    versao: int = Field(ge=1, le=2**31)
    comentario: Annotated[str, _texto(2_000, "Escreva o que ajustar.")]


# --- A casca -----------------------------------------------------------------------------------

Ajustar = Callable[[Acompanhamento, int], Execucao]
"""Roda o ajuste de um artefato: na plataforma, `executar_ajuste` com o ambiente dela."""


class Revisoes:
    """A revisão pela web: cada pedido lê a execução e os artefatos dela, aplica uma mudança e
    grava, uma por vez. O ajuste roda numa thread, que grava só enquanto a execução está em
    ajuste."""

    def __init__(self, execucoes: Execucoes, artefatos: Artefatos, ajustar: Ajustar):
        self._execucoes = execucoes
        self._artefatos = artefatos
        self._ajustar = ajustar

    def artefatos(self, id_: int) -> list[Artefato]:
        return self._artefatos.da_origem(Origem(tipo="execucao", id=id_))

    def ver(self, id_: int) -> VistaDaRevisao:
        return vista(self._execucoes.ler(id_), self.artefatos(id_))

    def _mudar(self, id_: int, mudanca: Callable[..., Execucao], *argumentos: Any) -> Execucao:
        return self._execucoes.mudar(
            id_, lambda ex, agora: mudanca(ex, agora, self.artefatos(id_), *argumentos)
        )

    def responder(self, id_: int, codigo: str, enviada: RespostaEnviada) -> VistaDaRevisao:
        self._mudar(id_, responder, codigo, enviada.texto)
        return self.ver(id_)

    def conferir(self, id_: int, codigo: str, enviada: ConferenciaEnviada) -> VistaDaRevisao:
        self._mudar(id_, conferir, codigo, enviada.correcao)
        return self.ver(id_)

    def aceitar(self, id_: int, artefato: int, enviado: AceiteEnviado) -> VistaDaRevisao:
        self._mudar(id_, aceitar, artefato, enviado.versao)
        return self.ver(id_)

    def desfazer_aceite(self, id_: int, artefato: int) -> VistaDaRevisao:
        self._mudar(id_, desfazer_aceite, artefato)
        return self.ver(id_)

    def pedir_ajuste(self, id_: int, artefato: int, enviado: AjusteEnviado) -> VistaDaRevisao:
        ex = self._mudar(id_, pedir_ajuste, artefato, enviado.versao, enviado.comentario)
        acompanhamento = Acompanhamento(
            ex, self._execucoes.gravar_enquanto(frozenset({"em_ajuste"}))
        )

        def rodar() -> None:
            try:
                self._ajustar(acompanhamento, artefato)
            except Exception as exc:
                # A thread é a fronteira: sem isto, a execução ficaria em ajuste para sempre.
                logger.exception("o ajuste do artefato %s da execução %s falhou", artefato, id_)
                motivo = falha_inesperada_no_ajuste(exc)
                try:
                    acompanhamento.mudar(terminar_ajuste, artefato, PLATAFORMA, None, motivo, None)
                except Exception:
                    logger.exception("a execução %s não gravou a falha do ajuste", id_)

        threading.Thread(target=rodar, name=f"ajuste-{id_}-{artefato}", daemon=True).start()
        return self.ver(id_)
