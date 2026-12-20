"""A revisão de uma execução: o arquiteto responde às perguntas, confere as suposições e aceita
ou pede ajuste em cada artefato. Tudo por controles web; o arquiteto nunca edita arquivos.

O formato (Revisao, DecisaoDeArtefato, Resposta, Entrega) fica dentro da Execucao, em
execucoes.py. Aqui ficam:
- as mudanças puras (Execucao, agora, artefatos, ...) → Execucao. Cada uma confere o estado na
  tabela de transições: só esperando_revisao, pronta_para_entrega e entregue aceitam a revisão;
- a regra que abre a entrega (`pendencias`): todo artefato aceito na versão mais nova, toda
  pergunta e divergência respondida, toda crítica tratada ou decidida e as regras confrontadas
  (confronto.py). "Não sei" é uma resposta honesta e deixa o item aberto. Depois de cada
  mudança, a execução fica pronta_para_entrega ou volta a esperando_revisao por essa regra, e o que
  já tinha saído na entrega fica pendente de novo;
- o ADR da revisão: o ADR do agente com as respostas do arquiteto (quem_respondeu=arquiteto), as
  suposições conferidas e os ajustes pedidos. Toda mudança que ele mostra devolve o ADR aceito
  para decidir. A resposta que o agente ainda não levou em conta deixa o ADR defasado: ele só é
  aceito depois de refeito com ela, porque anexar a resposta não tira a regra antiga do texto;
- a versão nova de um ADR ou diagrama tira o aceite dos outros: eles foram aceitos contra o
  texto antigo. A curadoria descreve o card e fica;
- o ajuste: roda de novo o agente da fase que entregou o artefato, pelo mesmo caminho do modelo,
  com o comentário e as respostas. A nova versão volta para a revisão."""

import logging
import re
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import AfterValidator, Field
from pydantic_core import PydanticCustomError

from plataforma import agente as agentes
from plataforma.artefatos import ESPECIES, Artefato, Artefatos, Atual, Autor, Origem
from plataforma.cadastros import Artefato as TipoDeArtefato
from plataforma.cadastros import NaoExiste, _Formato
from plataforma.citacoes import Citacao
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
    Descartada,
    EstadoDaExecucao,
    Execucao,
    Execucoes,
    NaoSei,
    Pendente,
    Registro,
    Resposta,
    RespostaDoArquiteto,
    TipoDeRegistro,
    VereditoDoPortao,
    _estado,
    _evento,
    _no_passo,
    conhecidos,
    ferramenta_de_registro,
    limites_da_mensagem,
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
    "em_confronto": "A plataforma está confrontando as regras. Espere o resultado.",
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


def _e(codigos: list[str]) -> str:
    return ", ".join(codigos[:-1]) + f" e {codigos[-1]}" if len(codigos) > 1 else codigos[0]


def decidido(ex: Execucao, r: Registro) -> bool:
    return isinstance(ex.revisao.respostas.get(r.codigo), Resposta | Descartada)


def aberto(ex: Execucao, r: Registro) -> bool:
    match r.tipo:
        case "pergunta" | "divergencia":
            return not decidido(ex, r)
        case "critica":
            return (
                ex.confronto is not None
                and r.codigo not in ex.confronto.resolvidas
                and not decidido(ex, r)
            )
    return False


def _no_adr(ex: Execucao) -> dict[str, str]:
    respostas = {c: r.texto for c, r in ex.revisao.respostas.items() if isinstance(r, Resposta)}
    correcoes = {
        c: s.correcao for c, s in ex.revisao.suposicoes.items() if isinstance(s, Corrigida)
    }
    return respostas | correcoes


def fora_do_adr(ex: Execucao, a: Artefato) -> list[str]:
    if a.tipo != "adr":
        return []
    agora, vistas = _no_adr(ex), ex.revisao.vistas.get(a.id, {})
    fora = (c for c in agora.keys() | vistas.keys() if agora.get(c) != vistas.get(c))
    return sorted(fora, key=lambda codigo: (codigo[0], int(codigo[1:])))


PASSADAS = 2


def retrato(ex: Execucao, artefatos: list[Artefato]) -> dict[str, str]:
    versoes = {f"artefato {a.id}": f"v{a.versoes[-1].versao}" for a in artefatos}
    return versoes | _no_adr(ex)


def mudou_depois_do_confronto(ex: Execucao, artefatos: list[Artefato]) -> bool:
    return ex.confronto is not None and ex.confronto.visto != retrato(ex, artefatos)


def _falta_confrontar(ex: Execucao, artefatos: list[Artefato]) -> bool:
    return (
        ex.confronto is not None
        and ex.confronto.passadas < PASSADAS
        and mudou_depois_do_confronto(ex, artefatos)
    )


VERBOS: tuple[tuple[str, TipoDeRegistro], ...] = (
    ("Responder", "pergunta"),
    ("Decidir a divergência", "divergencia"),
    ("Decidir a crítica", "critica"),
)


def _antes_do_confronto(ex: Execucao, artefatos: list[Artefato]) -> list[str]:
    faltam: list[str] = []
    abertos = [r for r in ex.registros if aberto(ex, r)]
    nao_sei = [r for r in abertos if isinstance(ex.revisao.respostas.get(r.codigo), NaoSei)]
    for verbo, tipo in VERBOS:
        if novos := [r.codigo for r in abertos if r.tipo == tipo and r not in nao_sei]:
            faltam.append(f"{verbo} {_e(novos)}.")
    if nao_sei:
        codigos = _e([r.codigo for r in nao_sei])
        faltam.append(f"Levar {codigos} a quem sabe: você respondeu “não sei”.")
    if not artefatos:
        faltam.append("A execução não entregou artefatos: não há o que entregar.")
    para_decidir = [a for a in artefatos if situacao(ex, a) != "aceito"]
    defasados = [a for a in para_decidir if fora_do_adr(ex, a)]
    for a in defasados:
        faltam.append(f"Atualizar o {nome(a)} com o que você decidiu em {_e(fora_do_adr(ex, a))}.")
    if resto := [a for a in para_decidir if a not in defasados]:
        faltam.append(f"Aceitar {'; '.join(nome(a) for a in resto)}.")
    return faltam


def pendencias(ex: Execucao, artefatos: list[Artefato]) -> list[str]:
    """O que falta para a entrega abrir, numa frase por item. Lista vazia: pode entregar."""
    faltam = _antes_do_confronto(ex, artefatos)
    if _falta_confrontar(ex, artefatos):
        assert ex.confronto is not None
        faltam.append(
            "Confrontar as regras: o confronto do fim das fases não saiu."
            if ex.confronto.passadas == 0
            else "Confrontar as regras de novo: houve mudança depois do último confronto."
        )
    return faltam


def pode_confrontar(ex: Execucao, artefatos: list[Artefato]) -> bool:
    if ex.estado != "esperando_revisao" or not _falta_confrontar(ex, artefatos):
        return False
    assert ex.confronto is not None
    return ex.confronto.passadas == 0 or not _antes_do_confronto(ex, artefatos)


# --- O ADR da revisão ------------------------------------------------------------------------


def _normal(texto: str) -> str:
    return " ".join(texto.casefold().split())


COM_CODIGO = re.compile(r"\s*([PD][1-9][0-9]*)\s*[:.)–—-]\s*(.+)", re.DOTALL)
ATUALIZE = "Atualize o ADR com as respostas e correções desta revisão."


def _da_execucao(pergunta: str, registros: list[Registro]) -> Registro | None:
    casou = COM_CODIGO.fullmatch(pergunta)
    texto = _normal(casou[2] if casou else pergunta)
    return next(
        (r for r in registros if (casou and r.codigo == casou[1]) or _normal(r.texto) == texto),
        None,
    )


def _perguntas(ex: Execucao) -> list[Registro]:
    return [r for r in ex.registros if r.tipo in ("pergunta", "divergencia")]


def _com_resposta(ex: Execucao, r: Registro) -> Pergunta:
    resposta: str | None = None
    match ex.revisao.respostas.get(r.codigo):
        case Resposta(texto=texto):
            resposta = texto
        case Descartada(motivo=motivo):
            resposta = f"Não há divergência. {motivo}"
    return Pergunta(
        quem_perguntou="agente",
        pergunta=r.texto,
        resposta=resposta,
        quem_respondeu="arquiteto" if resposta else None,
    )


def curadoria_da_revisao(c: Curadoria, ex: Execucao) -> Curadoria:
    perguntas = [
        _com_resposta(ex, r) if (r := _da_execucao(p.pergunta, _perguntas(ex))) else p
        for p in c.perguntas
    ]
    return c.model_copy(update={"perguntas": perguntas})


def adr_da_revisao(adr: Adr, ex: Execucao, artefatos: list[Artefato]) -> Adr:
    """O ADR do agente com o que o arquiteto fez na revisão: as respostas às perguntas e às
    divergências da execução, as críticas que ele decidiu, as suposições que confirmou ou
    corrigiu e os ajustes que pediu. A pergunta do agente que repete uma da execução dá lugar a
    ela."""
    perguntas = _perguntas(ex)
    respondidas = [_com_resposta(ex, r) for r in perguntas]
    conferidas: list[str] = []
    for r in ex.registros:
        match ex.revisao.suposicoes.get(r.codigo):
            case Confirmada():
                conferidas.append(f"Confirmou a suposição {r.codigo}: {r.texto}")
            case Corrigida(correcao=correcao):
                conferidas.append(f"Corrigiu a suposição {r.codigo} ({r.texto}): {correcao}")
        if r.tipo == "critica":
            match ex.revisao.respostas.get(r.codigo):
                case Resposta(texto=texto):
                    conferidas.append(f"Decidiu a crítica {r.codigo} ({r.texto}): {texto}")
                case Descartada(motivo=motivo):
                    conferidas.append(f"Descartou a crítica {r.codigo} ({r.texto}): {motivo}")
    ajustes = [
        f"Pediu ajuste no {ESPECIES[a.tipo].nome} “{antes.titulo}” (versão {antes.versao}): "
        f"{depois.nota}"
        for a in artefatos
        for antes, depois in zip(a.versoes, a.versoes[1:], strict=False)
        if depois.nota and depois.nota != ATUALIZE
    ]
    return adr.model_copy(
        update={
            "perguntas": [
                *(p for p in adr.perguntas if _da_execucao(p.pergunta, perguntas) is None),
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
            return markdown(curadoria_da_revisao(v.conteudo, ex), v.versao)
    return None


# --- As mudanças, puras ----------------------------------------------------------------------


def _na_revisao(ex: Execucao) -> None:
    if ex.estado not in NA_REVISAO:
        raise ForaDaRevisao(FORA[ex.estado])


def _registro(ex: Execucao, codigo: str, suposicao: bool = False) -> Registro:
    achado = next(
        (r for r in ex.registros if r.codigo == codigo and (r.tipo == "suposicao") == suposicao),
        None,
    )
    if achado is None:
        oque = "a suposição" if suposicao else "o item"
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


NAO_SEI = re.compile(
    r"(?:eu\s+)?(?:ainda\s+)?n[ãa]o\s+sei(?:\s+(?:ainda|dizer|informar|responder))?"
    r"|sem resposta|a (?:definir|confirmar|decidir)|\?+",
    re.IGNORECASE,
)


def _decidir(
    ex: Execucao,
    agora: datetime,
    artefatos: list[Artefato],
    codigo: str,
    nova: RespostaDoArquiteto,
    texto: str,
) -> Execucao:
    antes = ex.revisao.respostas.get(codigo)
    if antes is not None and antes.model_copy(update={"em": agora}) == nova:
        return ex
    respostas = {**ex.revisao.respostas, codigo: nova}
    return _revisada(ex, agora, artefatos, texto, True, respostas=respostas)


def responder(
    ex: Execucao, agora: datetime, artefatos: list[Artefato], codigo: str, texto: str
) -> Execucao:
    """A resposta entra no ADR: o ADR aceito volta para decidir."""
    if NAO_SEI.fullmatch(texto.strip(" .!")):
        return nao_saber(ex, agora, artefatos, codigo)
    _na_revisao(ex)
    _registro(ex, codigo)
    feito = "Editou a resposta de" if codigo in ex.revisao.respostas else "Respondeu"
    resposta = Resposta(texto=texto, em=agora)
    return _decidir(ex, agora, artefatos, codigo, resposta, f"{feito} {codigo}: {texto}")


def nao_saber(ex: Execucao, agora: datetime, artefatos: list[Artefato], codigo: str) -> Execucao:
    _na_revisao(ex)
    _registro(ex, codigo)
    texto = f"Disse que não sabe responder {codigo}. O item continua aberto."
    return _decidir(ex, agora, artefatos, codigo, NaoSei(em=agora), texto)


def descartar(
    ex: Execucao, agora: datetime, artefatos: list[Artefato], codigo: str, motivo: str
) -> Execucao:
    _na_revisao(ex)
    if _registro(ex, codigo).tipo == "pergunta":
        raise ForaDaRevisao(f"{codigo} é uma pergunta: responda, ou diga que não sabe.")
    texto = f"Descartou {codigo}: {motivo}"
    return _decidir(ex, agora, artefatos, codigo, Descartada(motivo=motivo, em=agora), texto)


def conferir(
    ex: Execucao,
    agora: datetime,
    artefatos: list[Artefato],
    codigo: str,
    correcao: str | None,
) -> Execucao:
    """Sem correção, o arquiteto confirma a suposição; com ela, corrige. As duas entram no ADR."""
    _na_revisao(ex)
    _registro(ex, codigo, suposicao=True)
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
    if fora := fora_do_adr(ex, a):
        raise ForaDaRevisao(
            f"O {nome(a)} foi escrito antes do que você decidiu em {_e(fora)}. Atualize-o com as "
            "respostas antes de aceitar: a regra antiga pode continuar no texto."
        )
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
    comentario: str | None,
) -> Execucao:
    """O artefato vai para o agente da fase que o entregou; a execução fica em_ajuste até a
    versão nova chegar. Um aceito precisa ser desfeito antes: o aceite é uma decisão.
    Sem comentário, o ajuste é atualizar o ADR com as respostas."""
    _na_revisao(ex)
    a = _artefato(artefatos, id_)
    _na_versao(a, versao)
    if situacao(ex, a) == "aceito":
        raise ForaDaRevisao(f"O {nome(a)} está aceito. Desfaça o aceite antes de pedir ajuste.")
    if fase_do_artefato(ex, id_) is None:
        raise ForaDaRevisao(f"Nenhuma fase desta execução entregou o {nome(a)}.")
    if comentario is None:
        if not fora_do_adr(ex, a):
            raise ForaDaRevisao(f"O {nome(a)} já leva em conta tudo o que você decidiu.")
        comentario = ATUALIZE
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
    decisões: o artefato fica para decidir. Com a versão nova, os outros ADRs e diagramas também:
    eles foram aceitos contra o texto antigo. O ADR novo já leva em conta as respostas. O uso
    do modelo soma no da fase."""
    tipos = {e.id: e.tipo for p in ex.passos for e in p.rastro.artefatos}
    vistas = ex.revisao.vistas
    if nova is not None and tipos.get(id_) == "adr":
        vistas = {**vistas, id_: _no_adr(ex)}
    decisoes = {
        n: d
        for n, d in ex.revisao.decisoes.items()
        if n != id_ and (nova is None or tipos.get(n) == "curadoria")
    }
    revisao = ex.revisao.model_copy(update={"decisoes": decisoes, "vistas": vistas})
    ex = ex.model_copy(update={"revisao": revisao})
    i = fase_do_artefato(ex, id_)
    if uso is not None and i is not None:
        ex = _no_passo(ex, i, uso=_somar(ex.passos[i].uso, uso))
    ex = _estado(ex, "esperando_revisao", motivo)
    if motivo is not None:
        return _evento(ex, agora, PLATAFORMA, motivo, "falha")
    return _evento(ex, agora, quem, f"Entregou a versão {nova} com o ajuste pedido.", "artefato")


# --- O ajuste: o agente da fase de novo, pelo mesmo caminho do modelo --------------------------


def mensagem_do_ajuste(
    ex: Execucao, i: int, a: Artefato, ajuste: Ajuste, atuais: list[Atual]
) -> dict[str, Any]:
    passo = ex.passos[i]
    respostas = ex.revisao.respostas
    mensagem: dict[str, Any] = {
        "workflow": ex.workflow.nome,
        "fase": {
            "numero": i + 1,
            "de": len(ex.passos),
            "nome": passo.fase.nome,
            "instrucao": passo.fase.instrucao,
        },
        "resumo_da_fase": passo.resumo,
        "card": {
            "chave": ex.card.chave,
            "titulo": ex.card.titulo,
            "origem": ex.card.origem,
            "texto": ex.texto_do_card,
        },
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
            if r.tipo in ("pergunta", "divergencia")
            and isinstance(resposta := respostas.get(r.codigo), Resposta)
        ],
        "sem_resposta": [
            {"codigo": r.codigo, "pergunta_do_agente": r.texto}
            for r in _perguntas(ex)
            if not decidido(ex, r)
        ],
        "registros": [
            {"codigo": r.codigo, "tipo": r.tipo, "fase": r.fase, "texto": r.texto}
            | _como_decidiu(respostas.get(r.codigo))
            for r in ex.registros
            if r.tipo == "critica" or isinstance(respostas.get(r.codigo), Descartada)
        ],
        "portoes": [
            {"fase": n, "veredito": p.portao.veredito, "motivo": p.portao.motivo}
            for n, p in enumerate(ex.passos, 1)
            if p.portao is not None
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
    if em_conflito := limites_da_mensagem(ex, atuais):
        mensagem["limites_em_conflito"] = em_conflito
    return mensagem


def _como_decidiu(resposta: RespostaDoArquiteto | None) -> dict[str, str]:
    match resposta:
        case Resposta(texto=texto):
            return {"decisao_do_arquiteto": texto}
        case Descartada(motivo=motivo):
            return {"descartada_pelo_arquiteto": motivo}
    return {}


def decisoes_do_arquiteto(ex: Execucao) -> dict[str, str]:
    textos: dict[str, str] = {}
    for r in ex.registros:
        match ex.revisao.respostas.get(r.codigo) or ex.revisao.suposicoes.get(r.codigo):
            case Resposta(texto=texto) | Descartada(motivo=texto) | Corrigida(correcao=texto):
                textos[r.codigo] = texto
            case Confirmada():
                textos[r.codigo] = r.texto
    return textos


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
            "não saiu. Dispare o workflow de novo com outro agente nessa fase."
        )
        return acompanhamento.mudar(terminar_ajuste, id_, PLATAFORMA, None, motivo, None)
    autor = Autor(numero=cadastro.numero, versao=cadastro.versao, nome=cadastro.conteudo.nome)
    origem = Origem(tipo="execucao", id=ex.id)
    atuais = armazem.atuais(origem)
    pedido = agentes.PedidoDaFase(
        agente=cadastro.conteudo,
        mensagem=agentes.mensagem_da_fase(mensagem_do_ajuste(ex, i, a, ajuste, atuais), atuais),
        artefatos=[a.tipo],
        criterio=None,
        entrega=agentes.Entrega(
            armazem,
            origem,
            autor,
            ajuste.comentario,
            so_substitui=id_,
            mandates=ambiente.agente.fontes.mandates,
        ),
        extras=[ferramenta_de_registro(acompanhamento, i, autor.nome, de_novo=False)],
        atuais=tuple(atuais),
        conhecidos=conhecidos(ex) | decisoes_do_arquiteto(ex),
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
    resposta: RespostaDoArquiteto | None


class DivergenciaNaRevisao(PerguntaNaRevisao):
    trechos: list[Citacao]
    caso: str | None


class CriticaNaRevisao(PerguntaNaRevisao):
    resolvida: Citacao | None
    aberta: bool


class PortaoNaRevisao(_Formato):
    fase: int
    nome_da_fase: str
    portao: VereditoDoPortao


class ConfrontoNaRevisao(_Formato):
    passadas: int
    de: int
    em: datetime | None
    notas: list[str]
    mudou: bool
    pode: bool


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
    fora: list[str]


class VistaDaRevisao(_Formato):
    id: int
    estado: EstadoDaExecucao
    motivo: str | None
    card: Card
    workflow: str
    marcada: bool
    portoes: list[PortaoNaRevisao]
    confronto: ConfrontoNaRevisao | None
    perguntas: list[PerguntaNaRevisao]
    divergencias: list[DivergenciaNaRevisao]
    criticas: list[CriticaNaRevisao]
    suposicoes: list[SuposicaoNaRevisao]
    artefatos: list[ArtefatoNaRevisao]
    pendencias: list[str]


def _ordem(codigo: str) -> int:
    return int(codigo[1:])


def vista(ex: Execucao, artefatos: list[Artefato]) -> VistaDaRevisao:
    """Os itens abertos vêm primeiro, e dentro de cada grupo, pela fase."""

    def fase(r: Registro) -> tuple[int, str]:
        return r.fase, ex.passos[r.fase - 1].fase.nome

    def comum(r: Registro) -> dict[str, Any]:
        return {
            "codigo": r.codigo,
            "texto": r.texto,
            "fase": r.fase,
            "nome_da_fase": fase(r)[1],
            "autor": r.autor,
            "resposta": ex.revisao.respostas.get(r.codigo),
        }

    def do_tipo(tipo: TipoDeRegistro) -> list[Registro]:
        return sorted(
            (r for r in ex.registros if r.tipo == tipo),
            key=lambda r: (not aberto(ex, r), r.fase, _ordem(r.codigo)),
        )

    resolvidas = ex.confronto.resolvidas if ex.confronto else {}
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
        marcada=ex.marcada,
        portoes=[
            PortaoNaRevisao(fase=n, nome_da_fase=p.fase.nome, portao=p.portao)
            for n, p in enumerate(ex.passos, 1)
            if p.portao is not None
        ],
        confronto=None
        if ex.confronto is None
        else ConfrontoNaRevisao(
            passadas=ex.confronto.passadas,
            de=PASSADAS,
            em=ex.confronto.em,
            notas=ex.confronto.notas,
            mudou=mudou_depois_do_confronto(ex, artefatos),
            pode=pode_confrontar(ex, artefatos),
        ),
        perguntas=[PerguntaNaRevisao(**comum(r)) for r in do_tipo("pergunta")],
        divergencias=[
            DivergenciaNaRevisao(**comum(r), trechos=r.trechos, caso=r.caso)
            for r in do_tipo("divergencia")
        ],
        criticas=[
            CriticaNaRevisao(**comum(r), resolvida=resolvidas.get(r.codigo), aberta=aberto(ex, r))
            for r in do_tipo("critica")
        ],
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
                fora=[] if situacao(ex, a) == "aceito" else fora_do_adr(ex, a),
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


CODIGO = re.compile(r"[PSCD][1-9][0-9]{0,4}")


class RespostaEnviada(_Formato):
    texto: Annotated[str, _texto(1_000, "Escreva a resposta.")]


class DescarteEnviado(_Formato):
    motivo: Annotated[str, _texto(900, "Diga por que não muda nada.")]


class ConferenciaEnviada(_Formato):
    """correcao null confirma a suposição; um texto a corrige."""

    correcao: Annotated[str, _texto(1_000, "Escreva a correção.")] | None = None


class AceiteEnviado(_Formato):
    versao: int = Field(ge=1, le=2**31)


class AjusteEnviado(_Formato):
    """comentario null atualiza o ADR com as respostas e correções do arquiteto."""

    versao: int = Field(ge=1, le=2**31)
    comentario: Annotated[str, _texto(2_000, "Escreva o que ajustar.")] | None


# --- A casca -----------------------------------------------------------------------------------

Ajustar = Callable[[Acompanhamento, int], Execucao]
"""Roda o ajuste de um artefato: na plataforma, `executar_ajuste` com o ambiente dela."""


class Confrontador(NamedTuple):
    rodar: Callable[[Acompanhamento], Any]
    falhar: Callable[[Execucao, datetime, str], Execucao]


def pedir_confronto(ex: Execucao, agora: datetime, artefatos: list[Artefato]) -> Execucao:
    _na_revisao(ex)
    if not pode_confrontar(ex, artefatos):
        faltam = " ".join(_antes_do_confronto(ex, artefatos))
        if _falta_confrontar(ex, artefatos) and faltam:
            raise ForaDaRevisao(f"O último confronto espera o resto da revisão. {faltam}")
        raise ForaDaRevisao("Não há confronto a fazer agora.")
    ex = _estado(ex, "em_confronto")
    return _evento(ex, agora, ARQUITETO, "Pediu o confronto das regras.", "revisao")


class Revisoes:
    """A revisão pela web: cada pedido lê a execução e os artefatos dela, aplica uma mudança e
    grava, uma por vez. O ajuste e o confronto rodam numa thread, que grava só enquanto a
    execução está em ajuste ou em confronto."""

    def __init__(
        self,
        execucoes: Execucoes,
        artefatos: Artefatos,
        ajustar: Ajustar,
        confrontador: Confrontador,
    ):
        self._confrontador = confrontador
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

    def nao_saber(self, id_: int, codigo: str) -> VistaDaRevisao:
        self._mudar(id_, nao_saber, codigo)
        return self.ver(id_)

    def descartar(self, id_: int, codigo: str, enviado: DescarteEnviado) -> VistaDaRevisao:
        self._mudar(id_, descartar, codigo, enviado.motivo)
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

    def confrontar(self, id_: int) -> VistaDaRevisao:
        ex = self._mudar(id_, pedir_confronto)
        acompanhamento = Acompanhamento(
            ex, self._execucoes.gravar_enquanto(frozenset({"em_confronto"}))
        )

        def rodar() -> None:
            try:
                self._confrontador.rodar(acompanhamento)
            except Exception as exc:
                logger.exception("o confronto da execução %s falhou", id_)
                motivo = (
                    "A plataforma falhou ao confrontar as regras (erro interno "
                    f"{type(exc).__name__}). Peça o confronto de novo."
                )
                try:
                    acompanhamento.mudar(self._confrontador.falhar, motivo)
                except Exception:
                    logger.exception("a execução %s não gravou a falha do confronto", id_)

        threading.Thread(target=rodar, name=f"confronto-{id_}", daemon=True).start()
        return self.ver(id_)
