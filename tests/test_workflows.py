"""Workflows pela API: fases livres com agente, instrução, artefatos esperados e portão, com o
mesmo mecanismo de versões dos outros cadastros, e o modelo pronto Curadoria → Artefatos →
Revisão como ponto de partida."""

import pytest

AGENTE = {
    "nome": "Curador de cards",
    "descricao": "Lê o card e diz se está pronto.",
    "instrucoes": "Você é o curador de cards.",
    "fontes": {"mandates": True, "jira": True, "confluence": None},
    "skills": [],
    "escolher_skills": False,
    "artefatos": ["curadoria"],
    "nivel": "rapido",
}


def agente(nome, artefatos=(), mandates=True):
    return {
        **AGENTE,
        "nome": nome,
        "artefatos": list(artefatos),
        "fontes": {**AGENTE["fontes"], "mandates": mandates},
    }


def criar(api, rota, conteudo, nota=""):
    resposta = api.post(f"/api/{rota}", json={"conteudo": conteudo, "nota": nota})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def fase(nome, agente, artefatos=(), criterio=None):
    return {
        "nome": nome,
        "agente": agente,
        "instrucao": f"Faça a {nome.lower()}.",
        "artefatos": list(artefatos),
        "portao": None if criterio is None else {"criterio": criterio},
    }


def workflow(*fases, nome="Curadoria rápida"):
    return {"nome": nome, "descricao": "Cura o card.", "fases": list(fases)}


@pytest.fixture
def curador(plataforma):
    return criar(plataforma, "agentes", agente("Curador de cards", ["curadoria"]))["numero"]


def test_a_workflow_keeps_its_phases_in_order_and_gets_versions(plataforma, curador):
    redator = criar(plataforma, "agentes", agente("Redator", ["adr"]))["numero"]
    primeiro = workflow(
        fase("Curadoria", curador, ["curadoria"], "O card tem critérios de aceite."),
        fase("Artefatos", redator, ["adr"]),
    )

    criado = criar(plataforma, "workflows", primeiro)
    trocado = {**primeiro, "fases": primeiro["fases"][::-1]}
    editado = plataforma.put(
        f"/api/workflows/{criado['numero']}", json={"conteudo": trocado, "nota": "Inverti"}
    )
    igual = plataforma.put(f"/api/workflows/{criado['numero']}", json={"conteudo": trocado})

    assert criado["codigo"] == "W1" and criado["versao"] == 1
    assert [f["nome"] for f in criado["conteudo"]["fases"]] == ["Curadoria", "Artefatos"]
    assert criado["conteudo"]["fases"][0]["portao"] == {
        "criterio": "O card tem critérios de aceite."
    }
    assert editado.json()["versao"] == 2
    assert [f["nome"] for f in editado.json()["conteudo"]["fases"]] == ["Artefatos", "Curadoria"]
    assert igual.json()["versao"] == 2
    versoes = plataforma.get(f"/api/workflows/{criado['numero']}/versoes").json()
    assert [(v["versao"], v["nota"]) for v in versoes] == [(1, ""), (2, "Inverti")]


@pytest.mark.parametrize(
    ("mudanca", "campo", "frase"),
    [
        ({"fases": []}, "fases", "Adicione ao menos uma fase."),
        ({"nome": " "}, "nome", "Dê um nome ao workflow."),
        ({"fases": [fase("Curadoria", None)]}, "fases.0.agente", "Escolha o agente desta fase."),
        ({"fases": [{**fase("Curadoria", 1), "nome": ""}]}, "fases.0.nome", "Dê um nome à fase."),
        (
            {"fases": [{**fase("Curadoria", 1), "instrucao": "  "}]},
            "fases.0.instrucao",
            "Escreva a instrução da fase.",
        ),
        (
            {"fases": [fase("Curadoria", 1, criterio=" ")]},
            "fases.0.portao.criterio",
            "Escreva o critério do portão.",
        ),
        (
            {"fases": [fase("Curadoria", 1), fase("Artefatos", 99)]},
            "fases.1.agente",
            "O agente 99 não existe mais. Recarregue a página.",
        ),
        (
            {"fases": [fase(f"F{n}", 1) for n in range(21)]},
            "fases",
            "Use até 20 fases.",
        ),
    ],
)
def test_a_bad_workflow_is_refused_with_the_field_and_a_sentence(
    plataforma, curador, mudanca, campo, frase
):
    resposta = plataforma.post(
        "/api/workflows", json={"conteudo": {**workflow(fase("Curadoria", curador)), **mudanca}}
    )

    assert resposta.status_code == 422
    assert resposta.json()["campos"][campo] == frase
    assert plataforma.get("/api/workflows").json() == []


def test_two_workflows_cannot_share_a_name(plataforma, curador):
    criar(plataforma, "workflows", workflow(fase("Curadoria", curador)))

    resposta = plataforma.post(
        "/api/workflows",
        json={"conteudo": workflow(fase("Curadoria", curador), nome="curadoria  RÁPIDA")},
    )

    assert resposta.status_code == 422
    assert resposta.json()["campos"]["nome"] == "Já existe um workflow com este nome."


def test_an_agent_in_a_workflow_is_not_deleted_until_it_leaves_the_phases(plataforma, curador):
    outro = criar(plataforma, "agentes", agente("Revisor"))["numero"]
    criado = criar(plataforma, "workflows", workflow(fase("Curadoria", curador)))

    recusa = plataforma.delete(f"/api/agentes/{curador}")
    plataforma.put(
        f"/api/workflows/{criado['numero']}",
        json={"conteudo": workflow(fase("Curadoria", outro))},
    )
    depois = plataforma.delete(f"/api/agentes/{curador}")

    assert recusa.status_code == 409
    assert recusa.json()["erro"] == (
        "O agente “Curador de cards” está no workflow Curadoria rápida. "
        "Tire o agente das fases desse workflow antes de excluir."
    )
    assert depois.status_code == 204


def test_the_ready_model_starts_with_curation_artifacts_and_review_and_suggests_agents(
    plataforma, curador
):
    redator = criar(plataforma, "agentes", agente("Redator", ["adr", "fluxo", "c4"]))["numero"]
    revisor = criar(plataforma, "agentes", agente("Revisor"))["numero"]

    modelo = plataforma.get("/api/workflows/modelo").json()

    assert modelo["nome"] == "Curadoria → Artefatos → Revisão"
    fases = modelo["fases"]
    assert [f["nome"] for f in fases] == ["Curadoria", "Artefatos", "Revisão"]
    assert [f["agente"] for f in fases] == [curador, redator, revisor]
    assert [f["artefatos"] for f in fases] == [["curadoria"], ["adr", "fluxo"], []]
    assert [f["portao"] is not None for f in fases] == [True, False, True]
    assert all(f["instrucao"] for f in fases)

    criado = plataforma.post("/api/workflows", json={"conteudo": modelo})
    assert criado.status_code == 201, criado.text
    segundo = plataforma.get("/api/workflows/modelo").json()
    assert segundo["nome"] == "Curadoria → Artefatos → Revisão (cópia)"


def test_the_ready_model_leaves_the_agent_empty_when_none_fits(plataforma):
    criar(plataforma, "agentes", agente("Só conversa", mandates=False))

    fases = plataforma.get("/api/workflows/modelo").json()["fases"]

    assert [f["agente"] for f in fases] == [None, None, None]
