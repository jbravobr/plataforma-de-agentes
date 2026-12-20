"""A entrega de uma execução revisada: a regra que a abre, o que sai em cada destino e a
publicação sobre o cliente Atlassian, contra o Atlassian falso local, que registra cada chamada.
O conteúdo que veio do modelo entra como dado: o rótulo hostil leva tags, uma macro do Confluence
e o fim de um CDATA."""

import io
import json
import re
import threading
import zipfile
from xml.etree import ElementTree

import pytest
from atlassian_falso import AtlassianFalso
from casos_de_diagrama import FLUXO
from casos_de_documento import ADR, CURADORIA
from test_artefatos import png
from test_execucoes import Montagem, entrega
from test_revisao import AGENTES, DEPOIS, FASES, refazer_o_adr, registrar

from plataforma import entrega as entregas
from plataforma.artefatos import Origem
from plataforma.atlassian import ClienteAtlassian, FalhaNaAtlassian
from plataforma.configuracoes import Atlassian
from plataforma.entrega import (
    DestinoNoConfluence,
    ForaDaEntrega,
    arquivos,
    comecar_entrega,
    comentar_no_jira,
    comentario,
    corpo_da_pagina,
    publicar_no_confluence,
    terminar_entrega,
    titulo_da_pagina,
)
from plataforma.execucoes import Falhou, Feito, PaginaPublicada
from plataforma.revisao import aceitar, responder

HOSTIL = (
    '<ac:structured-macro ac:name="html"><ac:plain-text-body><![CDATA[<script>x</script>]]>'
    '</ac:plain-text-body></ac:structured-macro> & "a" _b_ ]]> c'
)
SITE = "https://acme.atlassian.net"
TOKEN = "tok-secreto-123"
CONTA = Atlassian(site=SITE, email="ana@acme.com", token=TOKEN)
NS = 'xmlns:ac="http://atlassian.com/content" xmlns:ri="http://atlassian.com/resource/identifier"'


class Pronta:
    """Uma execução sobre o card PSR-482 do Jira, revisada e pronta para entregar: curadoria (1),
    ADR (2) e fluxo (3), com o PNG do fluxo gerado. `hostil` põe o rótulo hostil no contexto do
    ADR, no título do fluxo e na resposta do arquiteto."""

    def __init__(self, tmp_path, hostil=False, png_gerado=True):
        adr = {**ADR, "contexto": f"Contexto {HOSTIL}"} if hostil else ADR
        fluxo = {**FLUXO, "titulo": HOSTIL} if hostil else FLUXO
        self.montagem = Montagem(
            tmp_path,
            [
                ("entregar_curadoria", entrega(CURADORIA)),
                registrar("pergunta", "Quem opera a fila?"),
            ],
            "Curadoria feita.",
            [("entregar_adr", entrega(adr)), ("entregar_diagrama_fluxo", entrega(fluxo))],
            "ADR e fluxo entregues.",
            agentes_=AGENTES,
        )
        ex = self.montagem.rodar(*FASES)
        self.ex = ex.model_copy(update={"card": ex.card.model_copy(update={"origem": "jira"})})
        if png_gerado:
            self.montagem.artefatos.guardar_png(self.artefatos[2].id, 1, png())
        resposta = f"O time de plataforma. {HOSTIL}" if hostil else "O time de plataforma."
        self.ex = responder(self.ex, DEPOIS, self.artefatos, "P1", resposta)
        refazer_o_adr(self)
        for a in self.artefatos:
            self.ex = aceitar(self.ex, DEPOIS, self.artefatos, a.id, a.versoes[-1].versao)
        assert self.ex.estado == "pronta_para_entrega"

    @property
    def artefatos(self):
        return self.montagem.artefatos.da_origem(Origem(tipo="execucao", id=self.ex.id))

    def png(self, a):
        return self.montagem.artefatos.arquivo(a.id, a.versoes[-1].versao, "png")[1]


@pytest.fixture
def falso():
    servidor = AtlassianFalso()
    threading.Thread(target=servidor.servidor.serve_forever, daemon=True).start()
    yield servidor
    servidor.servidor.shutdown()
    servidor.servidor.server_close()


def _xml(corpo):
    return ElementTree.fromstring(f"<raiz {NS}>{corpo}</raiz>")


def _elementos(raiz):
    return {e.tag for e in raiz.iter()}


# O que sai: a página, o comentário e o zip


def test_the_page_carries_hostile_text_as_text_and_only_the_platform_writes_macros(tmp_path):
    pronta = Pronta(tmp_path, hostil=True)

    corpo = corpo_da_pagina(pronta.ex, pronta.artefatos)

    raiz = _xml(corpo)
    assert "{http://atlassian.com/content}structured-macro" not in _elementos(raiz)
    assert "script" not in _elementos(raiz)
    assert _elementos(raiz) - {"raiz"} <= {
        "h2",
        "h3",
        "p",
        "ul",
        "ol",
        "li",
        "strong",
        "em",
        "{http://atlassian.com/content}image",
        "{http://atlassian.com/resource/identifier}attachment",
    }
    texto = "".join(raiz.itertext())
    assert f"Contexto {HOSTIL}" in texto.replace("\n", " ")
    assert "Resposta do arquiteto: O time de plataforma. " in texto
    imagem = raiz.find(".//{http://atlassian.com/content}image")
    assert imagem.get("{http://atlassian.com/content}alt") == HOSTIL
    anexo = imagem.find("{http://atlassian.com/resource/identifier}attachment")
    assert anexo.get("{http://atlassian.com/resource/identifier}filename") == "psr-482-fluxo.png"
    assert "]]>" not in corpo and "<![CDATA[" not in corpo


@pytest.mark.parametrize(
    "texto",
    ["**a _b** c_", "_x **y_ z**", "a ]]> b", "& &amp; &#60;", "**", "_", "- item", "1. um"],
)
def test_the_page_body_is_well_formed_whatever_the_model_writes(tmp_path, texto):
    pronta = Pronta(tmp_path)
    adr = pronta.artefatos[1]
    conteudo = adr.versoes[-1].conteudo.model_copy(update={"contexto": texto, "titulo": texto})
    autor = adr.versoes[-1].autor
    origem = Origem(tipo="execucao", id=pronta.ex.id)
    pronta.montagem.artefatos.entregar(origem, autor, conteudo, adr.id)

    raiz = _xml(corpo_da_pagina(pronta.ex, pronta.artefatos))

    negrito = re.sub(r"\*\*(.+?)\*\*", r"\1", texto)
    assert negrito in "".join(raiz.itertext()), "um par de ** vira negrito, como no .md"


def test_the_page_opens_with_the_adr_then_the_documents_then_the_diagrams(tmp_path):
    """A página tem o título do ADR: ela abre por ele, qualquer que seja a ordem em que os
    agentes entregaram. Cada seção começa em maiúscula."""
    pronta = Pronta(tmp_path)

    corpo = corpo_da_pagina(pronta.ex, list(reversed(pronta.artefatos)))

    secoes = [h.text for h in _xml(corpo).iter("h2")]
    assert secoes == [
        ADR["titulo"],
        CURADORIA["titulo"],
        f"Diagrama de fluxo “{FLUXO['titulo']}”",
    ]


def test_the_jira_comment_lists_the_adr_then_the_documents_then_the_diagrams(tmp_path):
    """O comentário lista os artefatos na ordem da página, qualquer que seja a ordem em que os
    agentes entregaram."""
    pronta = Pronta(tmp_path)

    adf = comentario(pronta.ex, list(reversed(pronta.artefatos)), None)

    (linha,) = [x for x in entregas.texto_do_adf(adf).splitlines() if x.startswith("Artefatos")]
    assert linha == (
        f"Artefatos: ADR “{ADR['titulo']}”; relatório de curadoria “{CURADORIA['titulo']}”; "
        f"diagrama de fluxo “{FLUXO['titulo']}”."
    )


def test_the_jira_comment_keeps_hostile_text_in_text_nodes_and_links_the_page(tmp_path):
    pronta = Pronta(tmp_path, hostil=True)
    pagina = PaginaPublicada(
        id="1001", titulo="PSR-482 · t", url=f"{SITE}/wiki/x", versao=1, espaco="ARQ", pai=None
    )

    adf = comentario(pronta.ex, pronta.artefatos, pagina)

    def nos(no):
        yield no
        for filho in no.get("content", []):
            yield from nos(filho)

    assert {n["type"] for n in nos(adf)} == {"doc", "paragraph", "text"}
    textos = [n["text"] for n in nos(adf) if n["type"] == "text"]
    assert all(textos)
    assert any(HOSTIL in t for t in textos)
    assert [n["marks"] for n in nos(adf) if "marks" in n] == [
        [{"type": "link", "attrs": {"href": f"{SITE}/wiki/x"}}]
    ]
    assert entregas.texto_do_adf(adf).startswith(
        f"Execução {pronta.ex.id} concluída. ADR “Conciliação de pagamentos assíncrona por filas” "
        "publicado no Confluence, em ARQ: PSR-482 · t."
    )
    assert "Perguntas respondidas: 1 de 1." in entregas.texto_do_adf(adf)


def test_the_zip_has_every_artifact_with_the_names_of_the_prototype(tmp_path):
    pronta = Pronta(tmp_path)

    saida = arquivos(pronta.ex, pronta.artefatos, pronta.png)
    dados = entregas.zip_(saida)

    with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
        nomes = pacote.namelist()
        adr = pacote.read("adr-psr-482.md").decode()
        imagem = pacote.read("psr-482-fluxo.png")
    assert nomes == [
        "relatorio-curadoria-psr-482.md",
        "adr-psr-482.md",
        "psr-482-fluxo.mmd",
        "psr-482-fluxo.drawio",
        "psr-482-fluxo.png",
    ]
    assert "**Resposta do arquiteto:** O time de plataforma." in adr
    assert imagem == png()


def test_two_diagrams_of_the_same_type_get_their_own_names(tmp_path):
    pronta = Pronta(tmp_path)
    fluxo = pronta.artefatos[2]
    origem = Origem(tipo="execucao", id=pronta.ex.id)
    outro = pronta.montagem.artefatos.entregar(
        origem, fluxo.versoes[0].autor, fluxo.versoes[0].conteudo, None
    )

    nomes = entregas.nomes(pronta.ex, pronta.artefatos)

    assert nomes[fluxo.id] == "psr-482-fluxo" and nomes[outro.id] == "psr-482-fluxo-2"


def test_the_page_title_names_the_card_the_adr_and_the_execution(tmp_path):
    pronta = Pronta(tmp_path)

    assert titulo_da_pagina(pronta.ex, pronta.artefatos) == (
        f"PSR-482 · Conciliação de pagamentos assíncrona por filas (execução {pronta.ex.id})"
    )


# A regra que abre cada destino


def test_the_delivery_waits_for_the_review(tmp_path):
    pronta = Pronta(tmp_path)
    adr = pronta.artefatos[1]
    ex = responder(pronta.ex, DEPOIS, pronta.artefatos, "P1", "Outra resposta.")

    with pytest.raises(ForaDaEntrega, match="A entrega abre quando a revisão terminar") as erro:
        comecar_entrega(ex, DEPOIS, pronta.artefatos, "confluence")
    assert f"ADR “{adr.versoes[-1].titulo}”" in str(erro.value)


def test_a_pasted_card_is_delivered_only_by_download_and_says_why(tmp_path):
    pronta = Pronta(tmp_path)
    colado = pronta.ex.model_copy(
        update={"card": pronta.ex.card.model_copy(update={"origem": "colado"})}
    )

    for destino in ("confluence", "jira"):
        with pytest.raises(ForaDaEntrega, match="O card PSR-482 foi colado no disparo"):
            comecar_entrega(colado, DEPOIS, pronta.artefatos, destino)
    baixando = comecar_entrega(colado, DEPOIS, pronta.artefatos, "download")
    fim = terminar_entrega(baixando, DEPOIS, "download", None)

    assert fim.estado == "entregue"
    assert entregas.destinos(colado) == ["download"]
    assert "sem a conexão com o Atlassian" in entregas.so_download(colado)


def test_a_diagram_without_its_png_blocks_the_publication_and_is_named(tmp_path):
    pronta = Pronta(tmp_path, png_gerado=False)

    for destino in ("confluence", "download"):
        with pytest.raises(ForaDaEntrega) as erro:
            comecar_entrega(pronta.ex, DEPOIS, pronta.artefatos, destino)
        assert str(erro.value) == (
            "Falta gerar o PNG de: diagrama de fluxo “Conciliação por filas”. Abra o diagrama "
            "na revisão: o navegador desenha o PNG."
        )


def test_the_jira_comment_waits_for_the_page(tmp_path):
    pronta = Pronta(tmp_path)

    with pytest.raises(ForaDaEntrega, match="Publique no Confluence primeiro"):
        comecar_entrega(pronta.ex, DEPOIS, pronta.artefatos, "jira")


def test_a_failed_destination_leaves_the_others_as_they_were(tmp_path):
    pronta = Pronta(tmp_path)
    pagina = PaginaPublicada(id="1", titulo="t", url="u", versao=1, espaco="ARQ", pai=None)
    ex = comecar_entrega(pronta.ex, DEPOIS, pronta.artefatos, "confluence")
    ex = terminar_entrega(ex, DEPOIS, "confluence", None, pagina=pagina)
    assert ex.estado == "pronta_para_entrega" and isinstance(ex.entrega.confluence, Feito)

    ex = comecar_entrega(ex, DEPOIS, pronta.artefatos, "jira")
    assert ex.estado == "entregando"
    ex = terminar_entrega(ex, DEPOIS, "jira", "O Jira respondeu 500.")

    assert ex.estado == "pronta_para_entrega"
    assert ex.motivo == "O Jira respondeu 500."
    assert ex.entrega.jira == Falhou(em=DEPOIS, motivo="O Jira respondeu 500.")
    assert isinstance(ex.entrega.confluence, Feito) and ex.entrega.pagina == pagina
    assert ex.linha_do_tempo[-1].tipo == "falha"

    ex = comecar_entrega(ex, DEPOIS, pronta.artefatos, "jira")
    ex = terminar_entrega(ex, DEPOIS, "jira", None)
    assert ex.estado == "entregue" and ex.motivo is None


def test_nothing_is_delivered_while_another_delivery_runs(tmp_path):
    pronta = Pronta(tmp_path)
    ex = comecar_entrega(pronta.ex, DEPOIS, pronta.artefatos, "download")

    with pytest.raises(ForaDaEntrega, match="A entrega está em curso"):
        comecar_entrega(ex, DEPOIS, pronta.artefatos, "confluence")


# A publicação sobre o cliente, contra o Atlassian falso


def publicar(falso, pronta, antes=None, destino=None):
    destino = destino or DestinoNoConfluence(espaco="ARQ", pai=None)
    with ClienteAtlassian(CONTA, falso.url) as cliente:
        return publicar_no_confluence(
            cliente,
            titulo_da_pagina(pronta.ex, pronta.artefatos),
            corpo_da_pagina(pronta.ex, pronta.artefatos),
            arquivos(pronta.ex, pronta.artefatos, pronta.png, so_diagramas=True),
            destino,
            antes,
        )


def test_the_page_goes_to_the_space_under_the_parent_with_each_diagram_attached(tmp_path, falso):
    pronta = Pronta(tmp_path)
    falso.paginas["900"] = {
        "id": "900",
        "title": "Arquitetura de pagamentos",
        "spaceId": "65537",
        "parentId": None,
        "corpo": "",
        "representacao": "storage",
        "versao": 3,
    }

    publicada = publicar(falso, pronta, destino=DestinoNoConfluence(espaco="ARQ", pai="900"))

    pagina = falso.paginas[publicada.id]
    assert pagina["parentId"] == "900" and pagina["spaceId"] == "65537"
    assert pagina["representacao"] == "storage"
    assert pagina["title"] == titulo_da_pagina(pronta.ex, pronta.artefatos)
    assert publicada == PaginaPublicada(
        id=pagina["id"],
        titulo=pagina["title"],
        url=f"{SITE}/wiki/spaces/ARQ/pages/{pagina['id']}",
        versao=1,
        espaco="ARQ",
        pai="900",
    )
    anexos = falso.anexos[publicada.id]
    assert sorted(anexos) == ["psr-482-fluxo.drawio", "psr-482-fluxo.mmd", "psr-482-fluxo.png"]
    assert anexos["psr-482-fluxo.png"]["dados"] == png()
    assert anexos["psr-482-fluxo.png"]["tipo"] == "image/png"
    envios = [p for p in falso.pedidos if p["caminho"].endswith("/child/attachment")]
    assert {p["x_atlassian_token"] for p in envios} == {"no-check"}
    assert {p["usuario"] for p in falso.pedidos} == {f"ana@acme.com:{TOKEN}"}


def test_publishing_again_updates_the_same_page_with_a_new_version(tmp_path, falso):
    pronta = Pronta(tmp_path)
    primeira = publicar(falso, pronta)

    segunda = publicar(falso, pronta, antes=primeira)

    assert segunda.id == primeira.id and segunda.versao == 2
    assert len(falso.paginas) == 1
    assert falso.chamadas("POST") == [("POST", "/wiki/api/v2/pages")]
    assert {a["versoes"] for a in falso.anexos[primeira.id].values()} == {2}


def test_publishing_again_after_the_title_changed_updates_the_same_page(tmp_path, falso):
    """O ajuste pode mudar o título do ADR, e com ele o da página: o id guardado acha a página."""
    pronta = Pronta(tmp_path)
    primeira = publicar(falso, pronta)
    adr = pronta.artefatos[1]
    novo = adr.versoes[-1].conteudo.model_copy(update={"titulo": "Conciliação com DLQ"})
    origem = Origem(tipo="execucao", id=pronta.ex.id)
    pronta.montagem.artefatos.entregar(origem, adr.versoes[-1].autor, novo, adr.id, "Título.")

    segunda = publicar(falso, pronta, antes=primeira)

    assert segunda.id == primeira.id and segunda.versao == 2
    assert segunda.titulo == f"PSR-482 · Conciliação com DLQ (execução {pronta.ex.id})"
    assert len(falso.paginas) == 1


def test_a_page_that_disappeared_is_found_by_its_title_or_created_again(tmp_path, falso):
    pronta = Pronta(tmp_path)
    primeira = publicar(falso, pronta)
    sumida = primeira.model_copy(update={"id": "424242"})

    achada = publicar(falso, pronta, antes=sumida)
    assert achada.id == primeira.id and achada.versao == 2

    falso.paginas.clear()
    criada = publicar(falso, pronta, antes=primeira)
    assert criada.id != primeira.id and criada.versao == 1


def test_an_attachment_that_fails_keeps_the_page_to_publish_again(tmp_path, falso):
    pronta = Pronta(tmp_path)
    falso.falhar("PUT", r"/wiki/rest/api/content/\d+/child/attachment", 413, {"message": "grande"})

    with pytest.raises(FalhaNaAtlassian) as erro:
        publicar(falso, pronta)

    assert erro.value.pagina is not None and erro.value.pagina.id in falso.paginas
    assert str(erro.value) == (
        "A página saiu, mas o anexo psr-482-fluxo.mmd não: o Confluence respondeu 413 ao anexar "
        "psr-482-fluxo.mmd: grande."
    )


@pytest.mark.parametrize(
    ("status", "motivo"),
    [
        (401, "O Atlassian recusou o e-mail ou o API token. Confira em Configurações, Atlassian."),
        (403, "A conta ana@acme.com não tem permissão para criar a página no espaço ARQ."),
        (500, "O Confluence respondeu 500 ao criar a página no espaço ARQ: falhou ***."),
    ],
)
def test_the_reason_is_readable_and_never_shows_the_token(tmp_path, falso, status, motivo):
    pronta = Pronta(tmp_path)
    falso.falhar("POST", "/wiki/api/v2/pages", status, {"message": f"falhou {TOKEN}"})

    with pytest.raises(FalhaNaAtlassian) as erro:
        publicar(falso, pronta)

    assert str(erro.value) == motivo
    assert TOKEN not in str(erro.value)


def test_a_space_that_does_not_exist_says_so(tmp_path, falso):
    pronta = Pronta(tmp_path)

    with pytest.raises(FalhaNaAtlassian, match="O espaço XYZ não existe no Confluence"):
        publicar(falso, pronta, destino=DestinoNoConfluence(espaco="XYZ", pai=None))


def test_an_answer_the_platform_does_not_read_is_refused_at_the_border(tmp_path, falso):
    pronta = Pronta(tmp_path)
    falso.falhar("POST", "/wiki/api/v2/pages", 200, {"id": 7})

    with pytest.raises(FalhaNaAtlassian, match="num formato que a plataforma não lê"):
        publicar(falso, pronta)


def test_the_comment_goes_once_and_is_updated_when_delivered_again(tmp_path, falso):
    pronta = Pronta(tmp_path)
    pagina = publicar(falso, pronta)
    adf = comentario(pronta.ex, pronta.artefatos, pagina)

    with ClienteAtlassian(CONTA, falso.url) as cliente:
        primeiro = comentar_no_jira(cliente, "PSR-482", adf, None)
        segundo = comentar_no_jira(cliente, "PSR-482", adf, primeiro)

    [guardado] = falso.comentarios["PSR-482"]
    assert guardado["body"] == adf and guardado["versoes"] == 2
    assert segundo == primeiro
    assert primeiro.url == f"{SITE}/browse/PSR-482?focusedCommentId={guardado['id']}"
    corpo = next(p for p in falso.pedidos if p["metodo"] == "POST" and "comment" in p["caminho"])
    assert json.dumps(corpo["json"]["body"], ensure_ascii=False).count(pagina.url) == 1
