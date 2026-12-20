"""Os artefatos pela API: o agente que declara um artefato ganha a ferramenta de entrega, a
entrega validada vira artefato com versão, a resposta da conversa aponta para ele e os arquivos
baixam. Usa o gateway falso no formato OpenAI, que chama as ferramentas."""

import json
import struct
import zlib

import pytest
from apoio_conversa import (
    agente,
    ate_o_mandate_12,
    chamadas,
    corpos,
    criar,
    perguntar,
    retornos,
    roteirizar,
    texto,
    usar_gateway,
)
from casos_de_diagrama import FLUXO
from casos_de_documento import ADR, CURADORIA, MARKDOWN_DA_CURADORIA, MARKDOWN_DO_ADR

from plataforma.artefatos import ESPECIES, LER_CONTEUDO
from plataforma.diagramas import para_drawio, para_mermaid
from plataforma.documentos import Adr, Curadoria, markdown
from plataforma.modelo.esquema import esquema_estrito


def png(largura=4, altura=3) -> bytes:
    def pedaco(tipo: bytes, dados: bytes) -> bytes:
        return (
            struct.pack(">I", len(dados))
            + tipo
            + dados
            + struct.pack(">I", zlib.crc32(tipo + dados))
        )

    linhas = b"".join(b"\x00" + b"\xff\xff\xff" * largura for _ in range(altura))
    cabeca = struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + pedaco(b"IHDR", cabeca)
        + pedaco(b"IDAT", zlib.compress(linhas))
        + pedaco(b"IEND", b"")
    )


def entrega(conteudo, substitui=None):
    return {**conteudo, "substitui": substitui}


def ferramentas_do_pedido(corpo) -> list[str]:
    return [t["function"]["name"] for t in corpo.get("tools", [])]


def test_the_adr_and_the_flow_become_markdown_and_mermaid_exactly():
    assert markdown(Adr.model_validate(ADR), 1) == MARKDOWN_DO_ADR
    assert markdown(Curadoria.model_validate(CURADORIA), 3) == MARKDOWN_DA_CURADORIA


def test_the_answer_names_who_answered_even_when_the_architect_answers_his_own_question():
    propria = {
        "quem_perguntou": "arquiteto",
        "pergunta": "Por que não Kafka?",
        "resposta": "Eu mesmo decidi: o time não opera Kafka.",
        "quem_respondeu": "arquiteto",
    }
    do_agente = {
        "quem_perguntou": "agente",
        "pergunta": "Qual pico a fila aguenta?",
        "resposta": "O agente achou o pico no PSR-455: 1,2 milhão.",
        "quem_respondeu": "agente",
    }

    texto = markdown(Adr.model_validate({**ADR, "perguntas": [propria, do_agente]}), 1)

    assert "- **Pergunta do arquiteto:** Por que não Kafka?\n" in texto
    assert "  - **Resposta do arquiteto:** Eu mesmo decidi: o time não opera Kafka." in texto
    assert "  - **Resposta do agente:** O agente achou o pico no PSR-455" in texto
    assert texto.count("Resposta do agente") == 1


def test_a_question_stored_before_who_answered_existed_reads_as_before():
    """O ADR gravado antes do campo: quem respondeu era o outro lado de quem perguntou."""
    antigo = ADR["perguntas"][0]
    assert "quem_respondeu" not in antigo

    lida = Adr.model_validate(ADR).perguntas

    assert [p.quem_respondeu for p in lida] == ["agente", None]


def test_the_delivery_asks_the_model_who_answered_each_question():
    from plataforma.agente import entrada_da_entrega

    esquema = esquema_estrito(entrada_da_entrega("adr"))
    pergunta = esquema["$defs"]["Pergunta"]
    assert "quem_respondeu" in pergunta["required"]
    assert "ele mesmo respondeu" in pergunta["properties"]["quem_respondeu"]["description"]


@pytest.mark.parametrize("tipo", list(ESPECIES))
def test_each_delivery_tool_has_a_strict_schema(tipo):
    from plataforma.agente import entrada_da_entrega

    esquema = esquema_estrito(entrada_da_entrega(tipo))
    assert esquema["properties"]["tipo"]["const"] == tipo
    assert "substitui" in esquema["required"]


def test_an_agent_that_declares_adr_and_flow_delivers_both_and_the_answer_points_to_them(
    plataforma, fake
):
    usar_gateway(plataforma, fake.url)
    ate_o_mandate_12(plataforma)
    numero = criar(plataforma, "agentes", agente(artefatos=["adr", "fluxo"]))
    roteirizar(
        fake,
        chamadas(("entregar_adr", entrega(ADR)), ("entregar_diagrama_fluxo", entrega(FLUXO))),
        texto("Entreguei o **ADR** e o fluxo."),
    )

    conversa = perguntar(plataforma, numero, "Escreva o ADR e o fluxo do PSR-482.")

    resposta = conversa["mensagens"][-1]
    assert resposta["tipo"] == "resposta"
    assert resposta["rastro"]["artefatos"] == [
        {"id": 1, "versao": 1, "tipo": "adr", "titulo": ADR["titulo"]},
        {"id": 2, "versao": 1, "tipo": "fluxo", "titulo": FLUXO["titulo"]},
    ]
    primeiro = corpos(fake)[0]
    assert ferramentas_do_pedido(primeiro) == ["entregar_adr", "entregar_diagrama_fluxo"]
    assert "# Artefatos que você entrega" in primeiro["messages"][0]["content"]
    devolvidos = retornos(corpos(fake)[1])
    assert devolvidos[0].startswith("ADR gravado: artefato 1, versão 1.")
    assert devolvidos[1].startswith("Diagrama de fluxo gravado: artefato 2, versão 1.")

    adr = plataforma.get("/api/artefatos/1").json()
    assert adr["tipo"] == "adr"
    assert adr["origem"] == {"tipo": "conversa", "id": conversa["id"]}
    (versao,) = adr["versoes"]
    assert versao["autor"] == {"numero": numero, "versao": 1, "nome": "Curador de cards"}
    assert versao["arquivos"] == [
        {
            "formato": "md",
            "nome": "conciliacao-de-pagamentos-assincrona-por-filas-adr-v1.md",
            "texto": MARKDOWN_DO_ADR,
            "pronto": True,
        }
    ]
    fluxo = plataforma.get("/api/artefatos/2").json()["versoes"][0]
    diagrama = LER_CONTEUDO.validate_python(FLUXO)
    assert [(a["formato"], a["texto"], a["pronto"]) for a in fluxo["arquivos"]] == [
        ("mmd", para_mermaid(diagrama), True),
        ("drawio", para_drawio(diagrama), True),
        ("png", None, False),
    ]


def test_without_a_declared_artifact_the_agent_gets_no_delivery_tool(plataforma, fake):
    usar_gateway(plataforma, fake.url)
    sem = criar(plataforma, "agentes", agente("Só responde"))
    com = criar(plataforma, "agentes", agente("Curador", artefatos=["curadoria", "c4"]))
    roteirizar(fake, texto("Oi."), texto("Oi."))

    perguntar(plataforma, sem, "Oi.")
    perguntar(plataforma, com, "Oi.")

    pedidos = corpos(fake)
    assert ferramentas_do_pedido(pedidos[0]) == []
    assert "Artefatos que você entrega" not in pedidos[0]["messages"][0]["content"]
    assert ferramentas_do_pedido(pedidos[1]) == ["entregar_curadoria", "entregar_diagrama_c4"]


def test_an_invalid_diagram_goes_back_to_the_model_and_nothing_is_saved(plataforma, fake):
    usar_gateway(plataforma, fake.url)
    numero = criar(plataforma, "agentes", agente(artefatos=["fluxo"]))
    quebrado = {
        **FLUXO,
        "ligacoes": [{"de": "ADQ", "para": "SUMIU", "rotulo": None, "assincrona": False}],
    }
    roteirizar(fake, chamadas(("entregar_diagrama_fluxo", entrega(quebrado))), texto("Não deu."))

    conversa = perguntar(plataforma, numero)

    (devolvido,) = retornos(corpos(fake)[1])
    assert devolvido.startswith("Recusado:")
    assert "a ligação 1 cita o nó SUMIU, que não está em nos" in devolvido
    assert conversa["mensagens"][-1]["rastro"]["artefatos"] == []
    assert plataforma.get("/api/artefatos/1").status_code == 404


def test_delivering_again_with_substitui_makes_version_2_and_the_model_sees_the_latest(
    plataforma, fake
):
    usar_gateway(plataforma, fake.url)
    ate_o_mandate_12(plataforma)
    numero = criar(plataforma, "agentes", agente(artefatos=["adr"]))
    ajustado = {**ADR, "titulo": "Conciliação por filas no RabbitMQ"}
    roteirizar(
        fake,
        chamadas(("entregar_adr", entrega(ADR))),
        texto("Entreguei o ADR."),
        chamadas(("entregar_adr", entrega(ajustado, substitui=1))),
        texto("Ajustei o título."),
    )
    conversa = perguntar(plataforma, numero, "Escreva o ADR.")
    plataforma.post(f"/api/conversas/{conversa['id']}/mensagens", json={"texto": "Mude o título."})
    from apoio_conversa import esperar

    conversa = esperar(plataforma, conversa["id"])

    mensagem = json.loads(corpos(fake)[2]["messages"][1]["content"])
    (atual,) = mensagem["artefatos"]
    assert atual["artefato"] == 1 and atual["versao"] == 1
    assert atual["conteudo"]["titulo"] == ADR["titulo"]
    assert conversa["mensagens"][-1]["rastro"]["artefatos"] == [
        {"id": 1, "versao": 2, "tipo": "adr", "titulo": "Conciliação por filas no RabbitMQ"}
    ]
    versoes = plataforma.get("/api/artefatos/1").json()["versoes"]
    assert [v["versao"] for v in versoes] == [1, 2]
    assert [v["titulo"] for v in versoes] == [ADR["titulo"], "Conciliação por filas no RabbitMQ"]
    assert versoes[1]["arquivos"][0]["nome"] == "conciliacao-por-filas-no-rabbitmq-adr-v2.md"
    assert "versão 2" in versoes[1]["arquivos"][0]["texto"]


def test_substitui_of_another_conversation_or_of_another_type_is_refused(plataforma, fake):
    usar_gateway(plataforma, fake.url)
    ate_o_mandate_12(plataforma)
    numero = criar(plataforma, "agentes", agente(artefatos=["adr", "fluxo"]))
    roteirizar(
        fake,
        chamadas(("entregar_adr", entrega(ADR))),
        texto("Feito."),
        chamadas(
            ("entregar_adr", entrega(ADR, substitui=1)),
            ("entregar_diagrama_fluxo", entrega(FLUXO, substitui=1)),
        ),
        texto("Não deu."),
    )
    perguntar(plataforma, numero, "Escreva o ADR.")
    perguntar(plataforma, numero, "Outra conversa: ajuste o ADR 1.")

    outra, de_outro_tipo = retornos(corpos(fake)[3])
    assert outra == (
        "Recusado: Não há artefato 1 nesta conversa. Use o número de um artefato da lista "
        "artefatos, ou null para um novo."
    )
    assert de_outro_tipo.startswith("Recusado: Não há artefato 1 nesta conversa.")
    assert len(plataforma.get("/api/artefatos/1").json()["versoes"]) == 1
    assert plataforma.get("/api/artefatos/2").status_code == 404


def _diagrama_entregue(plataforma, fake, caso=FLUXO, ferramenta="entregar_diagrama_fluxo"):
    usar_gateway(plataforma, fake.url)
    numero = criar(plataforma, "agentes", agente(artefatos=[caso["tipo"]]))
    roteirizar(fake, chamadas((ferramenta, entrega(caso))), texto("Feito."))
    perguntar(plataforma, numero)


def test_the_files_download_with_name_and_type(plataforma, fake):
    _diagrama_entregue(plataforma, fake)
    diagrama = LER_CONTEUDO.validate_python(FLUXO)

    mmd = plataforma.get("/api/artefatos/1/versoes/1/mmd")
    assert mmd.status_code == 200
    assert mmd.headers["content-type"] == "text/plain; charset=utf-8"
    assert (
        mmd.headers["content-disposition"]
        == 'attachment; filename="conciliacao-por-filas-fluxo-v1.mmd"'
    )
    assert mmd.text == para_mermaid(diagrama)
    drawio = plataforma.get("/api/artefatos/1/versoes/1/drawio")
    assert drawio.headers["content-type"] == "application/vnd.jgraph.mxfile"
    assert drawio.text == para_drawio(diagrama)
    assert plataforma.get("/api/artefatos/1/versoes/1/md").json() == {
        "erro": "O diagrama de fluxo não tem arquivo .md."
    }
    assert plataforma.get("/api/artefatos/1/versoes/9/mmd").status_code == 404


def test_the_png_comes_from_the_browser_once_and_then_downloads(plataforma, fake):
    _diagrama_entregue(plataforma, fake)
    url = "/api/artefatos/1/versoes/1/png"

    antes = plataforma.get(url)
    assert antes.status_code == 404
    assert "Abra o diagrama na tela" in antes.json()["erro"]
    assert plataforma.put(url, content=b"<svg/>").status_code == 422
    assert plataforma.put(url, content=png(30_000, 2)).json()["erro"] == (
        "O PNG tem 30000 por 2 pixels, fora do limite."
    )
    assert plataforma.put(url, content=png()).status_code == 204

    baixado = plataforma.get(url)
    assert baixado.status_code == 200
    assert baixado.headers["content-type"] == "image/png"
    assert baixado.content == png()
    arquivos = plataforma.get("/api/artefatos/1").json()["versoes"][0]["arquivos"]
    assert arquivos[2] == {
        "formato": "png",
        "nome": "conciliacao-por-filas-fluxo-v1.png",
        "texto": None,
        "pronto": True,
    }


def test_a_png_from_another_mermaid_text_no_longer_counts(plataforma, fake, monkeypatch):
    _diagrama_entregue(plataforma, fake)
    assert plataforma.put("/api/artefatos/1/versoes/1/png", content=png()).status_code == 204
    from plataforma import artefatos

    original = artefatos.textos
    monkeypatch.setattr(
        artefatos,
        "textos",
        lambda c, v: {**original(c, v), "mmd": original(c, v)["mmd"] + "  %% mudou\n"},
    )

    arquivos = plataforma.get("/api/artefatos/1").json()["versoes"][0]["arquivos"]
    assert arquivos[2]["pronto"] is False
    assert plataforma.get("/api/artefatos/1/versoes/1/png").status_code == 404


def test_a_document_has_no_png_and_a_png_from_another_page_is_refused(plataforma, fake):
    usar_gateway(plataforma, fake.url)
    ate_o_mandate_12(plataforma)
    numero = criar(plataforma, "agentes", agente(artefatos=["adr"]))
    roteirizar(fake, chamadas(("entregar_adr", entrega(ADR))), texto("Feito."))
    perguntar(plataforma, numero)

    assert plataforma.put("/api/artefatos/1/versoes/1/png", content=png()).status_code == 404
    de_fora = plataforma.put(
        "/api/artefatos/1/versoes/1/png", content=png(), headers={"Origin": "https://mal.example"}
    )
    assert de_fora.status_code == 403
