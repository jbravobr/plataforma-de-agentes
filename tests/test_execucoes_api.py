"""A execução pela API, com o gateway falso no formato OpenAI: disparar, acompanhar até a
revisão, listar e contar. O disparo é dado externo e é conferido na fronteira."""

import time

from apoio_conversa import SEM_ACHADOS, agente, chamadas, criar, roteirizar, texto, usar_gateway

ATIVOS = ("na_fila", "em_andamento")


def workflow(numero_do_agente, criterio="O card tem critérios de aceite."):
    fase = {
        "nome": "Curadoria",
        "agente": numero_do_agente,
        "instrucao": "Diga se o card está pronto.",
        "artefatos": [],
        "portao": {"criterio": criterio},
    }
    return {"nome": "Curadoria rápida", "descricao": "Só cura.", "fases": [fase]}


def esperar(api, id_, prazo=30.0):
    """A execução quando ela sai da fila e do andamento, como a tela faz."""
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        execucao = api.get(f"/api/execucoes/{id_}").json()
        if execucao["estado"] not in ATIVOS:
            return execucao
        time.sleep(0.05)
    raise AssertionError(f"a execução {id_} não terminou em {prazo:g} s")


def test_dispatching_runs_the_workflow_in_the_background_until_the_review(plataforma, fake):
    usar_gateway(plataforma, fake.url)
    numero = criar(plataforma, "agentes", agente())
    w = criar(plataforma, "workflows", workflow(numero))
    roteirizar(
        fake,
        chamadas(
            ("registrar", {"tipo": "suposicao", "texto": "Supus o pico de 1,2 milhão."}),
            ("marcar_portao", {"veredito": "nao_atende", "motivo": "Faltam critérios."}),
        ),
        texto("O card não está pronto: faltam critérios."),
        SEM_ACHADOS,
    )

    disparo = plataforma.post(
        "/api/execucoes",
        json={
            "workflow": w,
            "card": "psr-482",
            "direcionamento": "Priorize o RabbitMQ.",
            "texto_do_card": "Conciliação fora da janela\nO lote passa da janela.",
        },
    )
    assert disparo.status_code == 201, disparo.text
    criada = disparo.json()
    assert criada["estado"] == "na_fila"
    assert criada["card"] == {"chave": "PSR-482", "titulo": None, "origem": "colado"}

    fim = esperar(plataforma, criada["id"])

    assert fim["estado"] == "esperando_revisao"
    assert fim["marcada"] is True
    assert fim["card"]["titulo"] == "Conciliação fora da janela"
    assert fim["passos"][0]["portao"] == {"veredito": "nao_atende", "motivo": "Faltam critérios."}
    assert fim["passos"][0]["resumo"] == "O card não está pronto: faltam critérios."
    assert [r["codigo"] for r in fim["registros"]] == ["S1", "C1"]
    assert fim["registros"][1]["texto"] == (
        "O portão da fase Curadoria não foi atendido: Faltam critérios."
    )
    assert fim["confronto"]["passadas"] == 1
    (resumo,) = plataforma.get("/api/execucoes").json()
    assert resumo["estado"] == "esperando_revisao" and resumo["marcada"] is True
    assert resumo["workflow"] == "Curadoria rápida" and resumo["fase"] is None
    contagem = plataforma.get("/api/execucoes/contagem").json()
    assert contagem["esperando_revisao"] == 1 and contagem["em_andamento"] == 0


def test_a_bad_dispatch_is_refused_at_the_border(plataforma):
    numero = criar(plataforma, "agentes", agente())
    w = criar(plataforma, "workflows", workflow(numero))

    chave = plataforma.post("/api/execucoes", json={"workflow": w, "card": "PSR 482"})
    sem_workflow = plataforma.post("/api/execucoes", json={"workflow": 99, "card": "PSR-482"})
    sem_execucao = plataforma.get("/api/execucoes/5")

    assert chave.status_code == 422
    assert chave.json()["campos"] == {"card": "Use a chave do card, como PSR-482."}
    assert sem_workflow.status_code == 404
    assert sem_workflow.json()["erro"] == "Não achei o workflow W99 nesta instalação."
    assert sem_execucao.status_code == 404
    assert plataforma.get("/api/execucoes").json() == []


def test_without_a_model_the_execution_fails_with_a_reason_the_architect_reads(plataforma):
    numero = criar(plataforma, "agentes", agente())
    w = criar(plataforma, "workflows", workflow(numero))

    criada = plataforma.post(
        "/api/execucoes", json={"workflow": w, "card": "PSR-1", "texto_do_card": "Card."}
    ).json()
    fim = esperar(plataforma, criada["id"])

    assert fim["estado"] == "falhou"
    assert fim["motivo"] == (
        "O provedor falhou na fase Curadoria: O modelo não está configurado. Escolha o modelo em "
        "Configurações, Modelo, e teste a conexão."
    )


def test_only_an_interrupted_execution_is_resumed_through_the_api(plataforma):
    numero = criar(plataforma, "agentes", agente())
    w = criar(plataforma, "workflows", workflow(numero))
    criada = plataforma.post(
        "/api/execucoes", json={"workflow": w, "card": "PSR-1", "texto_do_card": "Card."}
    ).json()
    assert esperar(plataforma, criada["id"])["estado"] == "falhou"

    recusa = plataforma.post(f"/api/execucoes/{criada['id']}/retomada")
    ausente = plataforma.post("/api/execucoes/999/retomada")

    assert recusa.status_code == 409
    assert recusa.json() == {
        "erro": "Só uma execução interrompida é retomada. Atualize a tela para ver como esta está."
    }
    assert ausente.status_code == 404
