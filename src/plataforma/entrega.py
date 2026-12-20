"""A entrega de uma execução revisada: uma página no Confluence, um comentário no card do Jira
e um .zip para baixar. Cada destino tem o próprio estado na Entrega da execução (execucoes.py);
uma falha num destino deixa os outros como estão, e a tela mostra o que saiu e o que falta.

O que sai:
- os arquivos, com os nomes do protótipo: relatorio-curadoria-psr-482.md, adr-psr-482.md e, por
  diagrama, psr-482-fluxo.mmd, .drawio e .png (-2, -3 quando há mais de um do mesmo tipo). O
  nome não muda de uma versão para a outra: publicar de novo troca o anexo de mesmo nome;
- a página: "PSR-482 · <título do ADR> (execução 12)", em XHTML de armazenamento, com o ADR da
  revisão, a curadoria e a imagem de cada diagrama. Todo texto entra escapado, e os únicos
  elementos ac: e ri: são os que a plataforma escreve: a imagem e o anexo dela;
- o comentário: ADF só com parágrafos de texto e o link da página.

A regra: só pronta_para_entrega e entregue entregam; o card colado só baixa; o Confluence e o
download esperam o PNG de cada diagrama; o comentário espera a página, porque leva o link dela.
As mudanças são puras (comecar_entrega, terminar_entrega). A casca Entregas grava entregando,
chama a Atlassian fora da trava da execução e grava o resultado."""

import io
import logging
import re
import zipfile
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from html import escape
from typing import Annotated, Any

from pydantic import Field
from sqlalchemy import Engine

from plataforma.artefatos import DIAGRAMA, ESPECIES, Artefato, Artefatos, Origem
from plataforma.atlassian import (
    Anexo,
    ClienteAtlassian,
    EspacosLidos,
    FalhaNaAtlassian,
    PaginaDoEspaco,
)
from plataforma.banco import gravar, ler
from plataforma.cadastros import _Formato
from plataforma.configuracoes import Atlassian
from plataforma.execucoes import (
    PLATAFORMA,
    ComentarioPublicado,
    Destino,
    EstadoDaExecucao,
    EstadoDoDestino,
    Execucao,
    Execucoes,
    Falhou,
    Feito,
    PaginaPublicada,
    _estado,
    _evento,
    entregue_em_tudo,
)
from plataforma.revisao import ARQUITETO, FORA, decidido, documento, nome, pendencias

logger = logging.getLogger(__name__)


class ForaDaEntrega(Exception):
    """O destino não abre agora; a frase diz por quê."""


PERMITIDOS: dict[str, tuple[Destino, ...]] = {
    "jira": ("confluence", "jira", "download"),
    "colado": ("download",),
}
"""Os destinos que cada origem de card pode usar. Os que fazem a execução entregue ficam em
execucoes.DESTINOS: o download é opcional para o card do Jira."""
TIPOS = {
    "md": "text/markdown",
    "mmd": "text/plain",
    "drawio": "application/xml",
    "png": "image/png",
}
DO_DESTINO: dict[Destino, str] = {
    "confluence": "a página no Confluence",
    "jira": "o comentário no card do Jira",
    "download": "o pacote para baixar",
}


# --- O que sai ---------------------------------------------------------------------------------


def nomes(ex: Execucao, artefatos: list[Artefato]) -> dict[int, str]:
    """O nome de cada artefato nos arquivos da entrega, sem a extensão."""
    chave = ex.card.chave.lower()
    vistos: Counter[str] = Counter()
    saida: dict[int, str] = {}
    for a in artefatos:
        vistos[a.tipo] += 1
        sufixo = "" if vistos[a.tipo] == 1 else f"-{vistos[a.tipo]}"
        if a.tipo == "adr":
            saida[a.id] = f"adr-{chave}{sufixo}"
        elif a.tipo == "curadoria":
            saida[a.id] = f"relatorio-curadoria-{chave}{sufixo}"
        else:
            saida[a.id] = f"{chave}-{a.tipo}{sufixo}"
    return saida


LerPng = Callable[[Artefato], bytes]


def arquivos(
    ex: Execucao, artefatos: list[Artefato], png: LerPng, so_diagramas: bool = False
) -> list[Anexo]:
    """Os arquivos da versão mais nova de cada artefato. O ADR sai como a revisão o mostra, com
    as respostas do arquiteto. `so_diagramas` dá os anexos da página."""
    base = nomes(ex, artefatos)
    saida: list[Anexo] = []
    for a in artefatos:
        texto = documento(a, ex, artefatos)
        if texto is not None:
            if not so_diagramas:
                saida.append(Anexo(f"{base[a.id]}.md", TIPOS["md"], texto.encode()))
            continue
        for arquivo in a.versoes[-1].arquivos:
            dados = arquivo.texto.encode() if arquivo.texto is not None else png(a)
            saida.append(Anexo(f"{base[a.id]}.{arquivo.formato}", TIPOS[arquivo.formato], dados))
    return saida


def zip_(anexos: list[Anexo]) -> bytes:
    pacote = io.BytesIO()
    with zipfile.ZipFile(pacote, "w", zipfile.ZIP_DEFLATED) as saida:
        for anexo in anexos:
            saida.writestr(anexo.nome, anexo.dados)
    return pacote.getvalue()


def nome_do_zip(ex: Execucao) -> str:
    return f"{ex.card.chave.lower()}-artefatos.zip"


def _principal(artefatos: list[Artefato]) -> Artefato:
    """O artefato que dá nome à página: o ADR, senão a curadoria, senão o primeiro."""
    for tipo in ("adr", "curadoria"):
        achado = next((a for a in artefatos if a.tipo == tipo), None)
        if achado is not None:
            return achado
    return artefatos[0]


def titulo_da_pagina(ex: Execucao, artefatos: list[Artefato]) -> str:
    titulo = _principal(artefatos).versoes[-1].titulo
    fim = f" (execução {ex.id})"
    return f"{ex.card.chave} · {titulo}"[: 255 - len(fim)] + fim


def _em_linha(texto: str) -> str:
    """Uma linha do Markdown gerado, em XHTML. O texto é escapado antes; depois, só os pares de
    ** viram negrito, e cada par fecha na mesma linha: as tags ficam sempre aninhadas."""
    texto = escape(texto, quote=True)
    if texto == "_Sem resposta._":
        return "<em>Sem resposta.</em>"
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", texto)


LISTA = re.compile(r"(- |\d+\. )(.*)")


def xhtml(markdown: str) -> str:
    """O Markdown que documentos.py gera (títulos, parágrafos, listas com um nível de sub-item
    e negrito), em XHTML de armazenamento."""
    saida: list[str] = []
    itens: list[tuple[str, list[str]]] = []
    lista = "ul"

    def fechar() -> None:
        if itens:
            lis = "".join(
                f"<li>{item}"
                + ("<ul>" + "".join(f"<li>{s}</li>" for s in subs) + "</ul>" if subs else "")
                + "</li>"
                for item, subs in itens
            )
            saida.append(f"<{lista}>{lis}</{lista}>")
            itens.clear()

    for linha in markdown.splitlines():
        if linha.startswith("  - ") and itens:
            itens[-1][1].append(_em_linha(linha[4:]))
            continue
        if casou := LISTA.fullmatch(linha):
            tipo = "ul" if casou.group(1) == "- " else "ol"
            if tipo != lista:
                fechar()
            lista = tipo
            itens.append((_em_linha(casou.group(2)), []))
            continue
        fechar()
        if linha.startswith("## "):
            saida.append(f"<h3>{_em_linha(linha[3:])}</h3>")
        elif linha.startswith("# "):
            saida.append(f"<h2>{_em_linha(linha[2:])}</h2>")
        elif linha.strip():
            saida.append(f"<p>{_em_linha(linha)}</p>")
    fechar()
    return "".join(saida)


def na_ordem(artefatos: list[Artefato]) -> list[Artefato]:
    """A ordem da página e do comentário: o ADR, que dá o título à página, os outros documentos
    e os diagramas por último, qualquer que seja a ordem em que os agentes entregaram."""
    return sorted(artefatos, key=lambda a: (a.tipo != "adr", ESPECIES[a.tipo].formatos == DIAGRAMA))


def corpo_da_pagina(ex: Execucao, artefatos: list[Artefato]) -> str:
    base = nomes(ex, artefatos)
    partes = [
        f"<p>Entrega da execução {ex.id} do workflow “{escape(ex.workflow.nome)}” sobre o card "
        f"{escape(ex.card.chave)}, revisada e aceita pelo arquiteto na plataforma de agentes.</p>"
    ]
    for a in na_ordem(artefatos):
        texto = documento(a, ex, artefatos)
        if texto is not None:
            partes.append(xhtml(texto))
            continue
        arquivo = escape(base[a.id], quote=True)
        rotulo = nome(a)
        partes += [
            f"<h2>{escape(rotulo[:1].upper() + rotulo[1:])}</h2>",
            f'<p><ac:image ac:alt="{escape(a.versoes[-1].titulo, quote=True)}">'
            f'<ri:attachment ri:filename="{arquivo}.png" /></ac:image></p>',
            f"<p>Para editar: {arquivo}.drawio (draw.io) e {arquivo}.mmd (Mermaid), anexados a "
            "esta página.</p>",
        ]
    return "".join(partes)


def _texto(texto: str, link: str | None = None) -> dict[str, Any]:
    no: dict[str, Any] = {"type": "text", "text": texto}
    if link is not None:
        no["marks"] = [{"type": "link", "attrs": {"href": link}}]
    return no


def comentario(ex: Execucao, artefatos: list[Artefato], pagina: PaginaPublicada | None) -> dict:
    """O comentário do card em ADF, com o texto do protótipo. Sem página, é a prévia."""
    principal = nome(_principal(artefatos))
    perguntas = [r for r in ex.registros if r.tipo in ("pergunta", "divergencia")]
    respondidas = [r for r in perguntas if decidido(ex, r)]
    publicada = (
        [
            _texto(
                f"Execução {ex.id} concluída. {principal} publicado no Confluence, em "
                f"{pagina.espaco}: "
            ),
            _texto(pagina.titulo, pagina.url),
            _texto("."),
        ]
        if pagina is not None
        else [_texto(f"Execução {ex.id} concluída. {principal} pronto para publicação.")]
    )
    paragrafos = [
        publicada,
        [_texto(f"Artefatos: {'; '.join(nome(a) for a in na_ordem(artefatos))}.")],
        [_texto(f"Perguntas respondidas: {len(respondidas)} de {len(perguntas)}.")],
    ]
    return {
        "version": 1,
        "type": "doc",
        "content": [{"type": "paragraph", "content": p} for p in paragrafos],
    }


def texto_do_adf(adf: dict) -> str:
    return "\n".join(
        "".join(no["text"] for no in paragrafo["content"]) for paragrafo in adf["content"]
    )


# --- A regra e as mudanças, puras ------------------------------------------------------------


def destinos(ex: Execucao) -> list[Destino]:
    return list(PERMITIDOS[ex.card.origem])


def so_download(ex: Execucao) -> str | None:
    if ex.card.origem != "colado":
        return None
    return (
        f"O card {ex.card.chave} foi colado no disparo, sem a conexão com o Atlassian. Por isso a "
        "entrega desta execução é só o download: não há card no Jira para comentar nem página "
        "ligada a ele."
    )


def png_pendentes(artefatos: list[Artefato]) -> list[Artefato]:
    return [a for a in artefatos if not all(arq.pronto for arq in a.versoes[-1].arquivos)]


def comecar_entrega(
    ex: Execucao, agora: datetime, artefatos: list[Artefato], destino: Destino
) -> Execucao:
    if ex.estado == "esperando_revisao":
        faltam = " ".join(pendencias(ex, artefatos))
        raise ForaDaEntrega(f"A entrega abre quando a revisão terminar. {faltam}")
    if ex.estado not in ("pronta_para_entrega", "entregue"):
        raise ForaDaEntrega(FORA[ex.estado])
    if destino not in PERMITIDOS[ex.card.origem]:
        raise ForaDaEntrega(so_download(ex))
    if destino != "jira" and (sem_png := png_pendentes(artefatos)):
        raise ForaDaEntrega(
            f"Falta gerar o PNG de: {'; '.join(nome(a) for a in sem_png)}. Abra o diagrama na "
            "revisão: o navegador desenha o PNG."
        )
    if destino == "jira" and not isinstance(ex.entrega.confluence, Feito):
        raise ForaDaEntrega("Publique no Confluence primeiro: o comentário leva o link da página.")
    ex = _estado(ex, "entregando")
    return _evento(ex, agora, ARQUITETO, f"Pediu {DO_DESTINO[destino]}.", "revisao")


def terminar_entrega(
    ex: Execucao,
    agora: datetime,
    destino: Destino,
    falha: str | None,
    pagina: PaginaPublicada | None = None,
    comentario_: ComentarioPublicado | None = None,
) -> Execucao:
    """Grava o resultado de um destino. Entregue quando todo destino da origem saiu; senão,
    pronta para entregar, com o motivo da falha."""
    resultado = Feito(em=agora) if falha is None else Falhou(em=agora, motivo=falha)
    mudancas: dict[str, Any] = {destino: resultado}
    if pagina is not None:
        mudancas["pagina"] = pagina
    if comentario_ is not None:
        mudancas["comentario"] = comentario_
    entrega = ex.entrega.model_copy(update=mudancas)
    alvo = "entregue" if entregue_em_tudo(ex, entrega) else "pronta_para_entrega"
    ex = _estado(ex.model_copy(update={"entrega": entrega}), alvo, falha)
    if falha is not None:
        return _evento(ex, agora, PLATAFORMA, falha, "falha")
    match destino, pagina:
        case "confluence", PaginaPublicada(titulo=titulo, versao=versao):
            texto = f"Publicou a página “{titulo}” (versão {versao})."
        case "jira", _:
            texto = f"Comentou no card {ex.card.chave}."
        case _:
            texto = "Montou o pacote para baixar."
    return _evento(ex, agora, PLATAFORMA, texto, "revisao")


# --- A publicação, sobre o cliente -----------------------------------------------------------

CHAVE_DO_ESPACO = r"^~?[A-Za-z0-9_]{1,250}$"
ChaveDoEspaco = Annotated[str, Field(pattern=CHAVE_DO_ESPACO)]
IdDaPagina = Annotated[str, Field(pattern=r"^[0-9]{1,30}$")]


class DestinoNoConfluence(_Formato):
    espaco: ChaveDoEspaco
    pai: IdDaPagina | None = None


def publicar_no_confluence(
    cliente: ClienteAtlassian,
    titulo: str,
    corpo: str,
    anexos: list[Anexo],
    destino: DestinoNoConfluence,
    antes: PaginaPublicada | None,
) -> PaginaPublicada:
    """Cria a página, ou a atualiza com uma versão nova: a que já saiu, pelo id; se ela sumiu, a
    de mesmo título no espaço. Depois envia os anexos."""
    espaco = cliente.espaco(destino.espaco)
    existente = None
    if antes is not None and antes.espaco == destino.espaco:
        existente = cliente.pagina(antes.id, destino.espaco)
    if existente is None:
        existente = cliente.achar_pagina(espaco, titulo)
    if existente is None:
        pagina = cliente.criar_pagina(espaco, destino.pai, titulo, corpo)
    else:
        pagina = cliente.atualizar_pagina(espaco, existente, destino.pai, titulo, corpo)
    publicada = PaginaPublicada(
        id=pagina.id,
        titulo=pagina.titulo,
        url=pagina.url,
        versao=pagina.versao,
        espaco=destino.espaco,
        pai=destino.pai,
    )
    for anexo in anexos:
        try:
            cliente.anexar(pagina.id, anexo)
        except FalhaNaAtlassian as exc:
            motivo = str(exc)
            raise FalhaNaAtlassian(
                f"A página saiu, mas o anexo {anexo.nome} não: {motivo[:1].lower()}{motivo[1:]}",
                publicada,
            ) from None
    return publicada


def comentar_no_jira(
    cliente: ClienteAtlassian, chave: str, adf: dict, antes: ComentarioPublicado | None
) -> ComentarioPublicado:
    """Comenta uma vez; entregar de novo atualiza o mesmo comentário, se ele ainda existe."""
    if antes is not None and cliente.atualizar_comentario(chave, antes.id, adf):
        return antes
    id_ = cliente.comentar(chave, adf)
    url = f"{cliente.site}/browse/{chave}?focusedCommentId={id_}"
    return ComentarioPublicado(id=id_, url=url)


# --- A vista e a casca -----------------------------------------------------------------------


class VistaDaEntrega(_Formato):
    estado: EstadoDaExecucao
    motivo: str | None
    destinos: list[Destino]
    so_download: str | None
    confluence: EstadoDoDestino
    jira: EstadoDoDestino
    download: EstadoDoDestino
    pagina: PaginaPublicada | None
    comentario: ComentarioPublicado | None
    titulo_da_pagina: str | None
    anexos: list[str]
    arquivos: list[str]
    zip: str
    comentario_previsto: str | None
    destino_sugerido: DestinoNoConfluence | None


class PaginaNaLista(_Formato):
    id: str
    titulo: str


class PaginasDoEspaco(_Formato):
    paginas: list[PaginaNaLista]
    erro: str | None = None


CONFIGURE = "Configure o Atlassian em Configurações para publicar no Confluence e no Jira."
ULTIMO_DESTINO = "destino_no_confluence"


class Entregas:
    """A entrega pela web. Cada destino grava entregando, roda fora da trava da execução e
    grava o resultado; uma falha inesperada vira o motivo do destino, e a execução sai de
    entregando."""

    def __init__(
        self,
        execucoes: Execucoes,
        artefatos: Artefatos,
        banco: Engine,
        conta: Callable[[], Atlassian | None],
        endereco: Callable[[str], str],
        lidos: EspacosLidos | None = None,
    ):
        self._execucoes = execucoes
        self._artefatos = artefatos
        self._banco = banco
        self._conta = conta
        self._endereco = endereco
        self._lidos = EspacosLidos() if lidos is None else lidos

    def _cliente(self, conta: Atlassian) -> ClienteAtlassian:
        return ClienteAtlassian(conta, self._endereco(conta.site), self._lidos)

    def artefatos(self, id_: int) -> list[Artefato]:
        return self._artefatos.da_origem(Origem(tipo="execucao", id=id_))

    def _png(self, a: Artefato) -> bytes:
        return self._artefatos.arquivo(a.id, a.versoes[-1].versao, "png")[1]

    def ver(self, id_: int) -> VistaDaEntrega:
        ex = self._execucoes.ler(id_)
        artefatos = self.artefatos(id_)
        sem_bytes: LerPng = lambda _: b""  # noqa: E731
        sugerido = (
            DestinoNoConfluence(espaco=ex.entrega.pagina.espaco, pai=ex.entrega.pagina.pai)
            if ex.entrega.pagina
            else self._ultimo_destino()
        )
        return VistaDaEntrega(
            estado=ex.estado,
            motivo=ex.motivo,
            destinos=destinos(ex),
            so_download=so_download(ex),
            confluence=ex.entrega.confluence,
            jira=ex.entrega.jira,
            download=ex.entrega.download,
            pagina=ex.entrega.pagina,
            comentario=ex.entrega.comentario,
            titulo_da_pagina=titulo_da_pagina(ex, artefatos) if artefatos else None,
            anexos=[a.nome for a in arquivos(ex, artefatos, sem_bytes, so_diagramas=True)],
            arquivos=[a.nome for a in arquivos(ex, artefatos, sem_bytes)],
            zip=nome_do_zip(ex),
            comentario_previsto=texto_do_adf(comentario(ex, artefatos, ex.entrega.pagina))
            if artefatos and "jira" in destinos(ex)
            else None,
            destino_sugerido=sugerido,
        )

    def _ultimo_destino(self) -> DestinoNoConfluence | None:
        guardado = ler(self._banco, ULTIMO_DESTINO)
        return None if guardado is None else DestinoNoConfluence.model_validate(guardado)

    def paginas(self, espaco: str) -> PaginasDoEspaco:
        conta = self._conta()
        if conta is None:
            return PaginasDoEspaco(paginas=[], erro=CONFIGURE)
        try:
            with self._cliente(conta) as cliente:
                achadas: list[PaginaDoEspaco] = cliente.paginas(espaco)
        except FalhaNaAtlassian as exc:
            return PaginasDoEspaco(paginas=[], erro=str(exc))
        return PaginasDoEspaco(paginas=[PaginaNaLista(id=p.id, titulo=p.titulo) for p in achadas])

    def _comecar(self, id_: int, destino: Destino) -> Execucao:
        return self._execucoes.mudar(
            id_, lambda ex, agora: comecar_entrega(ex, agora, self.artefatos(id_), destino)
        )

    def _terminar(self, id_: int, destino: Destino, falha: str | None, **feito: Any) -> None:
        try:
            self._execucoes.mudar(
                id_, lambda ex, agora: terminar_entrega(ex, agora, destino, falha, **feito)
            )
        except Exception:
            logger.exception("a entrega %s da execução %s não gravou o fim", destino, id_)

    def _inesperada(self, id_: int, destino: Destino, exc: Exception) -> str:
        logger.exception("a entrega %s da execução %s falhou", destino, id_)
        return (
            f"A plataforma falhou ao montar {DO_DESTINO[destino]} (erro interno "
            f"{type(exc).__name__}). Tente de novo."
        )

    def _conta_ou_recusa(self) -> Atlassian:
        conta = self._conta()
        if conta is None:
            raise ForaDaEntrega(CONFIGURE)
        return conta

    def confluence(self, id_: int, destino: DestinoNoConfluence) -> VistaDaEntrega:
        conta = self._conta_ou_recusa()
        ex = self._comecar(id_, "confluence")
        pagina, falha = None, None
        try:
            artefatos = self.artefatos(id_)
            with self._cliente(conta) as cliente:
                pagina = publicar_no_confluence(
                    cliente,
                    titulo_da_pagina(ex, artefatos),
                    corpo_da_pagina(ex, artefatos),
                    arquivos(ex, artefatos, self._png, so_diagramas=True),
                    destino,
                    ex.entrega.pagina,
                )
        except FalhaNaAtlassian as exc:
            pagina, falha = exc.pagina, f"O Confluence não recebeu a entrega. {exc}"
        except Exception as exc:
            falha = self._inesperada(id_, "confluence", exc)
        gravar(self._banco, ULTIMO_DESTINO, destino.model_dump())
        self._terminar(id_, "confluence", falha, pagina=pagina)
        return self.ver(id_)

    def jira(self, id_: int) -> VistaDaEntrega:
        conta = self._conta_ou_recusa()
        ex = self._comecar(id_, "jira")
        feito, falha = None, None
        try:
            adf = comentario(ex, self.artefatos(id_), ex.entrega.pagina)
            with self._cliente(conta) as cliente:
                feito = comentar_no_jira(cliente, ex.card.chave, adf, ex.entrega.comentario)
        except FalhaNaAtlassian as exc:
            falha = f"O Jira não recebeu o comentário. {exc}"
        except Exception as exc:
            falha = self._inesperada(id_, "jira", exc)
        self._terminar(id_, "jira", falha, comentario_=feito)
        return self.ver(id_)

    def zip(self, id_: int) -> tuple[str, bytes]:
        ex = self._comecar(id_, "download")
        try:
            dados = zip_(arquivos(ex, self.artefatos(id_), self._png))
        except Exception as exc:
            falha = self._inesperada(id_, "download", exc)
            self._terminar(id_, "download", falha)
            raise ForaDaEntrega(falha) from None
        self._terminar(id_, "download", None)
        return nome_do_zip(ex), dados
