"""Pacotes pela API: exportar agentes e skills, importar em outra instalação e escolher o que
fazer com cada conflito de nome. O arquivo importado é dado externo e é conferido na fronteira."""

import json

import pytest
from apoio import LOCAL
from fastapi.testclient import TestClient

from plataforma.app import criar_app

SEGREDO = "segredo-que-nao-pode-vazar"
SKILL = {
    "nome": "Checagem de mandates",
    "descricao": "Use quando a proposta cruzar domínios.",
    "instrucoes": "Liste os mandates que se aplicam.",
}
OUTRA = {"nome": "Estimativa de volume", "descricao": "Use com volume.", "instrucoes": "Calcule."}


def agente(nome="Curador de cards", skills=()):
    return {
        "nome": nome,
        "descricao": "Lê o card e diz se está pronto.",
        "instrucoes": "Você é o curador de cards.",
        "fontes": {"mandates": True, "jira": True, "confluence": ["ARQ"]},
        "skills": list(skills),
        "escolher_skills": False,
        "artefatos": ["curadoria", "adr"],
        "nivel": "forte",
    }


def criar(api, rota, conteudo):
    resposta = api.post(f"/api/{rota}", json={"conteudo": conteudo})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def exportar(api, agentes=(), skills=(), workflows=()):
    busca = [("agentes", n) for n in agentes] + [("skills", n) for n in skills]
    busca += [("workflows", n) for n in workflows]
    return api.get("/api/pacotes/exportacao", params=busca)


def workflow(*agentes, nome="Curadoria → Artefatos → Revisão"):
    fases = [
        {
            "nome": f"Fase {n}",
            "agente": a,
            "instrucao": "Faça a fase.",
            "artefatos": ["curadoria"],
            "portao": {"criterio": "O card está pronto."} if n == 1 else None,
        }
        for n, a in enumerate(agentes, 1)
    ]
    return {"nome": nome, "descricao": "O caminho padrão.", "fases": fases}


@pytest.fixture
def outra(tmp_path):
    """Uma segunda instalação, com o banco limpo."""
    with TestClient(criar_app(tmp_path / "outra", None), base_url=LOCAL) as cliente:
        yield cliente


@pytest.fixture
def com_curador(plataforma):
    skill = criar(plataforma, "skills", SKILL)
    criar(plataforma, "skills", OUTRA)
    curador = criar(plataforma, "agentes", agente(skills=[skill["numero"]]))
    return plataforma, curador


def test_exporting_an_agent_takes_the_skills_it_uses_and_is_a_real_file(com_curador):
    api, curador = com_curador

    resposta = exportar(api, agentes=[curador["numero"]])
    pacote = json.loads(resposta.content)

    assert resposta.headers["content-disposition"].startswith(
        'attachment; filename="pacote-agentes-'
    )
    assert resposta.headers["content-disposition"].endswith('.json"')
    assert pacote["formato"] == "plataforma-de-agentes/pacote"
    assert pacote["versao_do_formato"] == 1
    assert [a["nome"] for a in pacote["agentes"]] == ["Curador de cards"]
    assert pacote["agentes"][0]["skills"] == ["Checagem de mandates"]
    assert [s["nome"] for s in pacote["skills"]] == ["Checagem de mandates"]
    assert pacote["workflows"] == []


def test_the_package_never_takes_mandates_settings_or_secrets(com_curador, atlassian):
    api, curador = com_curador
    mandate = {"titulo": "Regra secreta da casa", "categoria": "Dados", "texto": "MAN interno."}
    criar(api, "mandates", mandate)
    conta = {"site": "https://acme.atlassian.net", "email": "ana@acme.com", "token": SEGREDO}
    api.put("/api/configuracoes/atlassian", json=conta)
    ponte = {"modo": "headless", "url_da_ponte": "http://192.168.80.1:8765", "token": SEGREDO}
    api.put("/api/configuracoes/modelo", json=ponte)

    texto = exportar(api, agentes=[curador["numero"]], skills=[1, 2]).text

    assert set(json.loads(texto)) == {
        "formato",
        "versao_do_formato",
        "exportado_em",
        "agentes",
        "skills",
        "workflows",
    }
    for proibido in (SEGREDO, "Regra secreta", "MAN-01", "acme.atlassian.net", "192.168.80.1"):
        assert proibido not in texto


def test_exporting_nothing_or_a_missing_item_is_refused_with_a_sentence(plataforma):
    vazio = exportar(plataforma)
    perdido = exportar(plataforma, agentes=[9])

    assert vazio.status_code == 422
    assert vazio.json()["campos"] == {
        "itens": "Marque ao menos um agente, uma skill ou um workflow."
    }
    assert perdido.status_code == 404
    assert perdido.json() == {"erro": "Não achei o agente 9 nesta instalação."}


def test_a_package_moves_between_two_clean_installations(com_curador, outra):
    api, curador = com_curador
    arquivo = exportar(api, agentes=[curador["numero"]]).content
    criar(outra, "skills", OUTRA)

    previa = outra.post("/api/pacotes/previa", content=arquivo)
    importado = outra.post(
        "/api/pacotes/importacao", json={"pacote": json.loads(arquivo), "escolhas": []}
    )

    assert previa.json() == {
        "itens": [
            {"tipo": "agente", "nome": "Curador de cards", "existe": False},
            {"tipo": "skill", "nome": "Checagem de mandates", "existe": False},
        ]
    }
    assert [(i["tipo"], i["desfecho"], i["codigo"]) for i in importado.json()["itens"]] == [
        ("agente", "novo", "1"),
        ("skill", "novo", "S2"),
    ]
    trazido = outra.get("/api/agentes/1").json()["conteudo"]
    assert trazido == {**agente(), "skills": [2]}
    historico = outra.get("/api/agentes/1/versoes").json()
    assert historico[0]["nota"] == "Importada de um pacote"


def test_each_name_conflict_follows_the_architects_choice(com_curador, outra):
    api, curador = com_curador
    arquivo = json.loads(exportar(api, agentes=[curador["numero"]], skills=[2]).content)
    skill_dela = criar(outra, "skills", {**SKILL, "instrucoes": "Versão da outra instalação."})
    criar(outra, "skills", {**OUTRA, "instrucoes": "Outra versão."})
    criar(outra, "agentes", agente(skills=[skill_dela["numero"]]))
    escolhas = [
        {"tipo": "agente", "nome": "curador de cards", "escolha": "manter_os_dois"},
        {"tipo": "skill", "nome": "Checagem de mandates", "escolha": "substituir"},
        {"tipo": "skill", "nome": "Estimativa de volume", "escolha": "pular"},
    ]

    previa = outra.post("/api/pacotes/previa", content=json.dumps(arquivo)).json()
    importado = outra.post(
        "/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": escolhas}
    ).json()["itens"]

    assert all(item["existe"] for item in previa["itens"])
    assert [(i["nome"], i["desfecho"], i["nome_final"], i["codigo"]) for i in importado] == [
        ("Curador de cards", "copia", "Curador de cards (importado)", "2"),
        ("Checagem de mandates", "substituido", "Checagem de mandates", "S1"),
        ("Estimativa de volume", "pulado", "Estimativa de volume", "S2"),
    ]
    substituida = outra.get("/api/skills/1/versoes").json()
    assert [v["conteudo"]["instrucoes"] for v in substituida] == [
        "Versão da outra instalação.",
        SKILL["instrucoes"],
    ]
    assert outra.get("/api/skills/2").json()["conteudo"]["instrucoes"] == "Outra versão."
    assert outra.get("/api/agentes/2").json()["conteudo"]["skills"] == [1]


def test_replacing_with_the_same_content_says_nothing_changed(com_curador):
    api, _ = com_curador
    arquivo = json.loads(exportar(api, skills=[1]).content)
    escolhas = [{"tipo": "skill", "nome": "Checagem de mandates", "escolha": "substituir"}]

    resposta = api.post("/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": escolhas})

    assert resposta.json()["itens"][0]["desfecho"] == "igual"
    assert len(api.get("/api/skills/1/versoes").json()) == 1


def test_a_conflict_without_a_choice_imports_nothing(com_curador, outra):
    api, curador = com_curador
    arquivo = json.loads(exportar(api, agentes=[curador["numero"]]).content)
    criar(outra, "agentes", agente())

    resposta = outra.post("/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": []})

    assert resposta.status_code == 422
    assert resposta.json() == {
        "erro": "Escolha o que fazer com o agente “Curador de cards”, que já existe aqui.",
        "campos": {},
    }
    assert outra.get("/api/skills").json() == []


def test_keeping_both_twice_numbers_the_copy(com_curador):
    api, curador = com_curador
    arquivo = json.loads(exportar(api, skills=[2]).content)
    escolhas = [{"tipo": "skill", "nome": "Estimativa de volume", "escolha": "manter_os_dois"}]

    for _ in range(2):
        api.post("/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": escolhas})

    nomes = [s["conteudo"]["nome"] for s in api.get("/api/skills").json()]
    assert nomes[-2:] == ["Estimativa de volume (importado)", "Estimativa de volume (importado 2)"]


def test_a_copy_never_takes_a_name_the_package_brings(plataforma, outra):
    a = criar(plataforma, "skills", {**OUTRA, "nome": "A", "instrucoes": "conteúdo de A"})
    criar(plataforma, "skills", {**OUTRA, "nome": "A (importado)", "instrucoes": "o outro"})
    criar(plataforma, "agentes", agente("Curador", skills=[a["numero"]]))
    criar(plataforma, "agentes", agente("Curador (importado)"))
    arquivo = json.loads(exportar(plataforma, agentes=[1, 2], skills=[2]).content)
    criar(outra, "skills", {**OUTRA, "nome": "A"})
    criar(outra, "agentes", agente("Curador"))
    escolhas = [
        {"tipo": "skill", "nome": "A", "escolha": "manter_os_dois"},
        {"tipo": "agente", "nome": "Curador", "escolha": "manter_os_dois"},
    ]

    resposta = outra.post("/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": escolhas})

    assert resposta.status_code == 200, resposta.text
    final = {(i["tipo"], i["nome"]): i["nome_final"] for i in resposta.json()["itens"]}
    assert final[("skill", "A")] == "A (importado 2)"
    assert final[("agente", "Curador")] == "Curador (importado 2)"
    skills = {s["numero"]: s["conteudo"] for s in outra.get("/api/skills").json()}
    agentes = {x["conteudo"]["nome"]: x["conteudo"] for x in outra.get("/api/agentes").json()}
    fixadas = agentes["Curador (importado 2)"]["skills"]
    assert [skills[n]["instrucoes"] for n in fixadas] == ["conteúdo de A"]


# A fronteira: o arquivo importado é dado externo


def pacote_valido(**mudancas):
    return {
        "formato": "plataforma-de-agentes/pacote",
        "versao_do_formato": 1,
        "exportado_em": "2026-12-13T10:00:00Z",
        "agentes": [{**agente(skills=[]), "skills": ["Checagem de mandates"]}],
        "skills": [SKILL],
        "workflows": [],
        **mudancas,
    }


@pytest.mark.parametrize(
    ("arquivo", "frase"),
    [
        (b"PK\x03\x04 isto era um zip", "não é um pacote da plataforma de agentes: não é JSON"),
        (b"[" * 100_000, "não é JSON"),
        (json.dumps({"agentes": []}).encode(), "Este arquivo não é um pacote da plataforma"),
        (
            json.dumps(pacote_valido(versao_do_formato=2)).encode(),
            "usa a versão 2 do formato, e esta plataforma lê até a versão 1",
        ),
        (json.dumps(pacote_valido(versao_do_formato="1")).encode(), "não diz uma versão"),
        (
            json.dumps(pacote_valido(mandates=[{"titulo": "x"}])).encode(),
            "mandates: a plataforma não conhece este campo.",
        ),
        (
            json.dumps(pacote_valido(skills=[])).encode(),
            "fixa a skill “Checagem de mandates”, que não está no pacote.",
        ),
        (
            json.dumps(
                pacote_valido(skills=[SKILL, {**SKILL, "nome": "checagem de MANDATES"}])
            ).encode(),
            "mais de uma skill chamada “checagem de MANDATES”",
        ),
        (
            json.dumps(
                pacote_valido(workflows=[{**workflow("Curador de cards"), "fases": []}])
            ).encode(),
            "workflows › 1 › fases: Adicione ao menos uma fase.",
        ),
        (
            json.dumps(pacote_valido(workflows=[workflow("Revisor")])).encode(),
            "O workflow “Curadoria → Artefatos → Revisão” usa o agente “Revisor”, que não está "
            "no pacote.",
        ),
        (
            json.dumps(pacote_valido(skills=[{**SKILL, "nome": " "}])).encode(),
            "skills › 1 › nome: Dê um nome à skill.",
        ),
    ],
)
def test_a_bad_file_is_refused_with_a_sentence_and_nothing_changes(plataforma, arquivo, frase):
    previa = plataforma.post("/api/pacotes/previa", content=arquivo)

    assert previa.status_code == 422
    assert frase in previa.json()["erro"]
    assert plataforma.get("/api/skills").json() == []


@pytest.mark.parametrize(
    ("mudanca", "onde"),
    [
        ({"skills": [{**SKILL, "instrucoes": "Liste\ud800."}]}, "skills › 1 › instrucoes"),
        (
            {"agentes": [{**agente(skills=[]), "instrucoes": "Você\ud800.", "skills": []}]},
            "agentes › 1 › instrucoes",
        ),
    ],
)
def test_a_package_with_text_utf8_cannot_hold_is_refused_and_the_lists_still_load(
    plataforma, mudanca, onde
):
    """Um surrogate solto passa pelo JSON. Gravado, derrubaria Skills e Agentes de vez."""
    arquivo = pacote_valido(**mudanca)

    previa = plataforma.post("/api/pacotes/previa", content=json.dumps(arquivo).encode())
    importacao = plataforma.post(
        "/api/pacotes/importacao",
        content=json.dumps({"pacote": arquivo, "escolhas": []}).encode(),
    )

    assert (previa.status_code, importacao.status_code) == (422, 422)
    assert f"{onde}: Este texto tem um caractere inválido." in importacao.json()["erro"]
    assert plataforma.get("/api/skills").status_code == 200
    assert plataforma.get("/api/agentes").status_code == 200
    assert plataforma.get("/api/skills").json() == plataforma.get("/api/agentes").json() == []


def test_a_file_over_the_limit_is_refused_before_it_is_read(plataforma):
    grande = json.dumps(pacote_valido(lixo="x" * (2 * 1024 * 1024))).encode()

    previa = plataforma.post("/api/pacotes/previa", content=grande)
    importacao = plataforma.post(
        "/api/pacotes/importacao",
        content=json.dumps({"pacote": json.loads(grande), "escolhas": []}).encode(),
    )

    assert previa.status_code == 413 and importacao.status_code == 413
    assert "passa de 1 MB" in previa.json()["erro"]


def test_an_import_with_a_bad_package_inside_is_refused(plataforma):
    resposta = plataforma.post(
        "/api/pacotes/importacao",
        json={"pacote": pacote_valido(versao_do_formato=9), "escolhas": []},
    )
    sem_pacote = plataforma.post("/api/pacotes/importacao", json={"escolhas": "todas"})

    assert resposta.status_code == 422 and "versão 9" in resposta.json()["erro"]
    assert sem_pacote.status_code == 422
    assert "pedido de importação não é válido" in sem_pacote.json()["erro"]


def test_an_import_from_another_origin_is_refused(plataforma):
    resposta = plataforma.post(
        "/api/pacotes/importacao",
        json={"pacote": pacote_valido(), "escolhas": []},
        headers={"Origin": "http://rebind.example"},
    )

    assert resposta.status_code == 403
    assert plataforma.get("/api/skills").json() == []


# Workflows no pacote


def test_exporting_a_workflow_takes_its_agents_and_their_skills(com_curador):
    api, curador = com_curador
    criado = criar(api, "workflows", workflow(curador["numero"], curador["numero"]))

    pacote = json.loads(exportar(api, workflows=[criado["numero"]]).content)

    assert [a["nome"] for a in pacote["agentes"]] == ["Curador de cards"]
    assert [s["nome"] for s in pacote["skills"]] == ["Checagem de mandates"]
    (levado,) = pacote["workflows"]
    assert levado["nome"] == "Curadoria → Artefatos → Revisão"
    assert [f["agente"] for f in levado["fases"]] == ["Curador de cards", "Curador de cards"]
    assert levado["fases"][0]["portao"] == {"criterio": "O card está pronto."}


def test_a_workflow_moves_to_another_installation_pointing_at_the_new_agents(com_curador, outra):
    api, curador = com_curador
    revisor = criar(api, "agentes", agente("Revisor"))
    criado = criar(api, "workflows", workflow(curador["numero"], revisor["numero"]))
    arquivo = json.loads(exportar(api, workflows=[criado["numero"]]).content)
    criar(outra, "agentes", agente("Outro que já existia"))

    previa = outra.post("/api/pacotes/previa", content=json.dumps(arquivo)).json()
    importado = outra.post("/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": []})

    assert [(i["tipo"], i["nome"]) for i in previa["itens"]] == [
        ("agente", "Curador de cards"),
        ("agente", "Revisor"),
        ("skill", "Checagem de mandates"),
        ("workflow", "Curadoria → Artefatos → Revisão"),
    ]
    assert importado.status_code == 200, importado.text
    itens = [(i["tipo"], i["desfecho"], i["codigo"]) for i in importado.json()["itens"]]
    assert itens[-1] == ("workflow", "novo", "W1")
    trazido = outra.get("/api/workflows/1").json()["conteudo"]
    nomes = {a["numero"]: a["conteudo"]["nome"] for a in outra.get("/api/agentes").json()}
    assert [nomes[f["agente"]] for f in trazido["fases"]] == ["Curador de cards", "Revisor"]


def test_a_workflow_follows_the_choice_made_for_its_agent(com_curador, outra):
    api, curador = com_curador
    criado = criar(api, "workflows", workflow(curador["numero"]))
    arquivo = json.loads(exportar(api, workflows=[criado["numero"]]).content)
    existente = criar(outra, "agentes", agente("Curador de cards"))
    criar(outra, "workflows", workflow(existente["numero"]))
    escolhas = [
        {"tipo": "agente", "nome": "Curador de cards", "escolha": "manter_os_dois"},
        {
            "tipo": "workflow",
            "nome": "Curadoria → Artefatos → Revisão",
            "escolha": "substituir",
        },
    ]

    importado = outra.post(
        "/api/pacotes/importacao", json={"pacote": arquivo, "escolhas": escolhas}
    )

    assert importado.status_code == 200, importado.text
    desfechos = {i["tipo"]: i["desfecho"] for i in importado.json()["itens"]}
    assert desfechos["workflow"] == "substituido"
    copia = next(
        a["numero"]
        for a in outra.get("/api/agentes").json()
        if a["conteudo"]["nome"] == "Curador de cards (importado)"
    )
    assert outra.get("/api/workflows/1").json()["conteudo"]["fases"][0]["agente"] == copia
