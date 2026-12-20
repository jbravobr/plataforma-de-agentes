"""A revisão pela API, com o gateway falso no formato OpenAI: responder, conferir, aceitar, pedir
ajuste e ver a versão nova chegar. A migração 0006 leva as execuções da U5 para o formato novo e
volta. O que vem da web é conferido na fronteira."""

import json
import time

from alembic import command
from alembic.config import Config
from apoio_conversa import (
    SEM_ACHADOS,
    agente,
    ate_o_mandate_12,
    chamadas,
    criar,
    roteirizar,
    texto,
    usar_gateway,
)
from casos_de_diagrama import FLUXO
from casos_de_documento import ADR, CURADORIA
from sqlalchemy import create_engine, text

from plataforma.banco import ARQUIVO

CARD = "Conciliação fora da janela\nO lote passa da janela no fim do mês."


def entrega(conteudo, substitui=None):
    return {**conteudo, "substitui": substitui}


def fase(nome, agente_, artefatos):
    return {
        "nome": nome,
        "agente": agente_,
        "instrucao": f"Faça a {nome.lower()}.",
        "artefatos": artefatos,
        "portao": None,
    }


def esperar(api, id_, enquanto, prazo=30.0):
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        execucao = api.get(f"/api/execucoes/{id_}").json()
        if execucao["estado"] not in enquanto:
            return execucao
        time.sleep(0.05)
    raise AssertionError(f"a execução {id_} ficou em {enquanto} por {prazo:g} s")


def ate_a_revisao(api, fake, *depois, colado=CARD, card="PSR-482"):
    """Duas fases: a curadoria com P1 e S1, e os artefatos com P2. Chega à revisão."""
    usar_gateway(api, fake.url)
    ate_o_mandate_12(api)
    curador = criar(api, "agentes", agente("Curador", artefatos=["curadoria"]))
    redator = criar(api, "agentes", agente("Redator", artefatos=["adr", "fluxo"]))
    fases = [
        fase("Curadoria", curador, ["curadoria"]),
        fase("Artefatos", redator, ["adr", "fluxo"]),
    ]
    w = criar(api, "workflows", {"nome": "Dois passos", "descricao": "Dois.", "fases": fases})
    roteirizar(
        fake,
        chamadas(
            ("entregar_curadoria", entrega(CURADORIA)),
            ("registrar", {"tipo": "pergunta", "texto": "Quem opera a fila?"}),
            ("registrar", {"tipo": "suposicao", "texto": "Supus o pico de 1,2 milhão."}),
        ),
        texto("Curadoria feita."),
        chamadas(
            ("entregar_adr", entrega(ADR)),
            ("entregar_diagrama_fluxo", entrega(FLUXO)),
            ("registrar", {"tipo": "pergunta", "texto": "Qual a retenção da DLQ?"}),
        ),
        texto("ADR e fluxo entregues."),
        SEM_ACHADOS,
        *depois,
    )
    disparo = {"workflow": w, "card": card, "texto_do_card": colado}
    criada = api.post("/api/execucoes", json=disparo)
    assert criada.status_code == 201, criada.text
    fim = esperar(api, criada.json()["id"], ("na_fila", "em_andamento"))
    assert fim["estado"] == "esperando_revisao", fim["motivo"]
    return fim["id"]


def decidir_tudo(api, fake, id_, resposta="O time de plataforma."):
    a_revisao = f"/api/execucoes/{id_}/revisao"
    for codigo in ("P1", "P2"):
        feita = api.put(f"{a_revisao}/perguntas/{codigo}", json={"texto": resposta})
        assert feita.status_code == 200, feita.text
    atualizar_o_adr(api, fake, id_)
    for a in api.get(a_revisao).json()["artefatos"]:
        feito = api.put(f"{a_revisao}/artefatos/{a['id']}/aceite", json={"versao": a["versao"]})
        assert feito.status_code == 200, feito.text
    roteirizar(fake, SEM_ACHADOS)
    pedido = api.post(f"{a_revisao}/confronto")
    assert pedido.status_code == 200, pedido.text
    assert esperar(api, id_, ("em_confronto",))["estado"] == "pronta_para_entrega"


def atualizar_o_adr(api, fake, id_):
    a_revisao = f"/api/execucoes/{id_}/revisao"
    versao = api.get(a_revisao).json()["artefatos"][1]["versao"]
    roteirizar(
        fake, chamadas(("entregar_adr", entrega(ADR, substitui=2))), texto("ADR atualizado.")
    )
    pedido = api.post(
        f"{a_revisao}/artefatos/2/ajuste", json={"versao": versao, "comentario": None}
    )
    assert pedido.status_code == 200, pedido.text
    assert esperar(api, id_, ("em_ajuste",))["motivo"] is None


def test_the_review_shows_pending_questions_first_grouped_by_phase(plataforma, fake):
    id_ = ate_a_revisao(plataforma, fake)
    a_revisao = f"/api/execucoes/{id_}/revisao"

    resposta = plataforma.put(
        f"{a_revisao}/perguntas/P1", json={"texto": "  O time   de plataforma. "}
    )
    assert resposta.status_code == 200, resposta.text
    vista = resposta.json()

    assert [(p["codigo"], p["fase"], p["nome_da_fase"]) for p in vista["perguntas"]] == [
        ("P2", 2, "Artefatos"),
        ("P1", 1, "Curadoria"),
    ]
    assert vista["perguntas"][1]["resposta"]["texto"] == "O time de plataforma."
    assert [(a["id"], a["tipo"], a["situacao"], a["fase"]) for a in vista["artefatos"]] == [
        (1, "curadoria", "para_decidir", 1),
        (2, "adr", "para_decidir", 2),
        (3, "fluxo", "para_decidir", 2),
    ]
    assert "**Resposta do arquiteto:** O time de plataforma." in vista["artefatos"][1]["documento"]
    assert vista["artefatos"][2]["documento"] is None
    assert vista["artefatos"][2]["png_pronto"] is False
    assert vista["pendencias"][0] == "Responder P2."
    execucao = plataforma.get(f"/api/execucoes/{id_}").json()
    assert execucao["linha_do_tempo"][-1] == {
        **execucao["linha_do_tempo"][-1],
        "quem": "Arquiteto",
        "texto": "Respondeu P1: O time de plataforma.",
        "tipo": "revisao",
    }


def test_what_comes_from_the_web_is_checked_at_the_border(plataforma, fake):
    id_ = ate_a_revisao(plataforma, fake)
    a_revisao = f"/api/execucoes/{id_}/revisao"

    vazia = plataforma.put(f"{a_revisao}/perguntas/P1", json={"texto": "   "})
    longa = plataforma.put(f"{a_revisao}/perguntas/P1", json={"texto": "x" * 1001})
    surrogate = plataforma.put(
        f"{a_revisao}/perguntas/P1",
        content='{"texto": "\\ud800"}',
        headers={"content-type": "application/json"},
    )
    codigo = plataforma.put(f"{a_revisao}/perguntas/X1", json={"texto": "Oi."})
    sem_pergunta = plataforma.put(f"{a_revisao}/perguntas/P9", json={"texto": "Oi."})
    sem_ajuste = plataforma.post(
        f"{a_revisao}/artefatos/3/ajuste", json={"versao": 1, "comentario": ""}
    )
    outra = plataforma.put("/api/execucoes/99/revisao/perguntas/P1", json={"texto": "Oi."})

    assert vazia.status_code == 422 and vazia.json()["campos"] == {"texto": "Escreva a resposta."}
    assert longa.json()["campos"] == {"texto": "Use até 1000 caracteres."}
    assert surrogate.json()["campos"] == {"texto": "Este texto tem um caractere inválido."}
    assert codigo.status_code == 422
    assert sem_pergunta.status_code == 404
    assert sem_pergunta.json() == {"erro": f"A execução {id_} não tem o item P9."}
    assert sem_ajuste.json()["campos"] == {"comentario": "Escreva o que ajustar."}
    assert outra.status_code == 404


def test_the_architect_asks_an_adjustment_and_the_new_version_comes_back_to_the_review(
    plataforma, fake
):
    ajustado = {**FLUXO, "titulo": "Conciliação por filas com DLQ"}
    id_ = ate_a_revisao(
        plataforma,
        fake,
        chamadas(("entregar_diagrama_fluxo", entrega(ajustado, substitui=3))),
        texto("Mostrei a DLQ."),
    )
    a_revisao = f"/api/execucoes/{id_}/revisao"
    fake.atraso = 0.3

    pedido = plataforma.post(
        f"{a_revisao}/artefatos/3/ajuste", json={"versao": 1, "comentario": "Mostre a DLQ."}
    )

    assert pedido.status_code == 200, pedido.text
    assert pedido.json()["estado"] == "em_ajuste"
    assert pedido.json()["artefatos"][2]["situacao"] == "refazendo"
    durante = plataforma.put(f"{a_revisao}/perguntas/P1", json={"texto": "O time."})
    assert durante.status_code == 409
    assert durante.json() == {
        "erro": "Um agente está refazendo um artefato. Espere a nova versão chegar."
    }
    fim = esperar(plataforma, id_, ("em_ajuste",))
    assert fim["estado"] == "esperando_revisao" and fim["motivo"] is None
    vista = plataforma.get(a_revisao).json()
    fluxo = vista["artefatos"][2]
    assert (fluxo["versao"], fluxo["titulo"], fluxo["nota"], fluxo["situacao"]) == (
        2,
        "Conciliação por filas com DLQ",
        "Mostre a DLQ.",
        "para_decidir",
    )
    velho = plataforma.put(f"{a_revisao}/artefatos/3/aceite", json={"versao": 1})
    assert velho.status_code == 409

    decidir_tudo(plataforma, fake, id_, "Resposta.")
    pronta = plataforma.get(a_revisao).json()
    assert pronta["estado"] == "pronta_para_entrega" and pronta["pendencias"] == []
    assert "Pediu ajuste no diagrama de fluxo" in pronta["artefatos"][1]["documento"]

    desfeito = plataforma.delete(f"{a_revisao}/artefatos/1/aceite")
    assert desfeito.json()["estado"] == "esperando_revisao"


def test_the_assumption_is_confirmed_or_corrected(plataforma, fake):
    id_ = ate_a_revisao(plataforma, fake)
    a_revisao = f"/api/execucoes/{id_}/revisao"

    confirmada = plataforma.put(f"{a_revisao}/suposicoes/S1", json={"correcao": None}).json()
    corrigida = plataforma.put(f"{a_revisao}/suposicoes/S1", json={"correcao": "Três milhões."})

    assert confirmada["suposicoes"][0]["conferencia"]["tipo"] == "confirmada"
    assert corrigida.json()["suposicoes"][0]["conferencia"]["correcao"] == "Três milhões."
    assert "Corrigiu a suposição S1" in corrigida.json()["artefatos"][1]["documento"]


def test_migration_0006_brings_u5_executions_to_the_review_and_back(tmp_path):
    dados = tmp_path / "dados"
    dados.mkdir()
    url = f"sqlite:///{(dados / ARQUIVO).as_posix()}"
    config = Config()
    config.set_main_option("script_location", "plataforma:migracoes")
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "0005")
    banco = create_engine(url)
    da_u5 = (
        '{"id": 1, "workflow": {"numero": 1, "versao": 1, "nome": "W"}, "card": {"chave": '
        '"PSR-482", "titulo": "T", "origem": "colado"}, "direcionamento": "", "estado": '
        '"esperando_revisao", "motivo": null, "criada_em": "2026-12-15T10:00:00Z", '
        '"atualizada_em": "2026-12-15T10:00:00Z", "passos": [], "registros": [], '
        '"linha_do_tempo": []}'
    )
    with banco.begin() as c:
        c.execute(
            text("insert into execucoes (id, criada_em, dados) values (1, :em, :dados)"),
            {"em": "2026-12-15 10:00:00", "dados": da_u5},
        )

    command.upgrade(config, "head")

    from plataforma.execucoes import _ler

    with banco.connect() as c:
        lida = _ler(json.loads(c.scalar(text("select dados from execucoes"))))
    assert lida.revisao.respostas == {} and lida.entrega.confluence.estado == "pendente"

    entregue = lida.model_copy(update={"estado": "entregue"}).model_dump(
        mode="json", exclude={"marcada"}
    )
    entregue["linha_do_tempo"] = [
        {"em": "2026-12-15T10:00:00Z", "quem": "Arquiteto", "texto": "Aceitou.", "tipo": "revisao"}
    ]
    with banco.begin() as c:
        c.execute(text("update execucoes set dados = :d"), {"d": json.dumps(entregue)})

    command.downgrade(config, "0005")

    with banco.connect() as c:
        volta = json.loads(c.scalar(text("select dados from execucoes")))
    assert "revisao" not in volta and "entrega" not in volta
    assert volta["estado"] == "esperando_revisao"
    assert volta["linha_do_tempo"][0]["tipo"] == "plataforma"
