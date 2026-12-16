"""Mandates, skills e agentes pela API: criar, editar com versões, excluir e as regras entre eles.

Os três cadastros usam o mesmo mecanismo de versões; os testes parametrizados provam isso."""

import json

import pytest
from apoio import LOCAL
from fastapi.testclient import TestClient

from plataforma.app import criar_app

MANDATE = {
    "titulo": "Comunicação entre domínios só por eventos",
    "categoria": "Integração",
    "texto": "Domínios diferentes não chamam as APIs internas uns dos outros.",
}
SKILL = {
    "nome": "Checagem de mandates",
    "descricao": "Use quando a proposta cruzar domínios.",
    "instrucoes": "Liste os mandates que se aplicam.",
}


def agente(nome="Curador de cards", skills=(), confluence=None):
    return {
        "nome": nome,
        "descricao": "Lê o card e diz se está pronto.",
        "instrucoes": "Você é o curador de cards.",
        "fontes": {"mandates": True, "jira": True, "confluence": confluence},
        "skills": list(skills),
        "escolher_skills": True,
        "artefatos": ["curadoria"],
        "nivel": "padrao",
    }


def criar(api, rota, conteudo, nota=""):
    resposta = api.post(f"/api/{rota}", json={"conteudo": conteudo, "nota": nota})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def editar(api, rota, numero, conteudo, nota=""):
    return api.put(f"/api/{rota}/{numero}", json={"conteudo": conteudo, "nota": nota})


EXEMPLOS = {
    "mandates": (MANDATE, {**MANDATE, "texto": MANDATE["texto"] + " Só por eventos no Kafka."}),
    "skills": (SKILL, {**SKILL, "instrucoes": "Liste os mandates e diga se atendem."}),
    "agentes": (agente(), {**agente(), "nivel": "forte"}),
}


def test_a_new_installation_starts_with_no_mandates_skills_or_agents(plataforma):
    for rota in EXEMPLOS:
        assert plataforma.get(f"/api/{rota}").json() == []


@pytest.mark.parametrize("rota", EXEMPLOS)
def test_each_edit_makes_a_new_version_and_the_history_keeps_every_one(plataforma, rota):
    primeira, segunda = EXEMPLOS[rota]
    criado = criar(plataforma, rota, primeira)

    editado = editar(plataforma, rota, criado["numero"], segunda, "Mudou o texto")
    historico = plataforma.get(f"/api/{rota}/{criado['numero']}/versoes").json()

    assert criado["versao"] == 1 and editado.json()["versao"] == 2
    assert editado.json()["conteudo"] == segunda
    assert [(v["versao"], v["nota"], v["conteudo"]) for v in historico] == [
        (1, "", primeira),
        (2, "Mudou o texto", segunda),
    ]
    assert plataforma.get(f"/api/{rota}").json() == [editado.json()]


@pytest.mark.parametrize("rota", EXEMPLOS)
def test_saving_the_same_content_makes_no_new_version(plataforma, rota):
    primeira, _ = EXEMPLOS[rota]
    criado = criar(plataforma, rota, primeira)

    igual = editar(plataforma, rota, criado["numero"], primeira, "nada")

    assert igual.json()["versao"] == 1
    assert len(plataforma.get(f"/api/{rota}/{criado['numero']}/versoes").json()) == 1


def test_mandate_codes_are_sequential_from_man_01_and_never_come_back(plataforma):
    um = criar(plataforma, "mandates", MANDATE)
    dois = criar(plataforma, "mandates", {**MANDATE, "titulo": "Outro"})
    assert plataforma.delete(f"/api/mandates/{dois['numero']}").status_code == 204

    tres = criar(plataforma, "mandates", {**MANDATE, "titulo": "Mais um"})

    assert [um["codigo"], dois["codigo"], tres["codigo"]] == ["MAN-01", "MAN-02", "MAN-03"]
    codigos = [m["codigo"] for m in plataforma.get("/api/mandates").json()]
    assert codigos == ["MAN-01", "MAN-03"]


@pytest.mark.parametrize("rota", EXEMPLOS)
def test_deleting_removes_the_item_and_its_history(plataforma, rota):
    criado = criar(plataforma, rota, EXEMPLOS[rota][0])

    excluido = plataforma.delete(f"/api/{rota}/{criado['numero']}")

    assert excluido.status_code == 204
    assert plataforma.get(f"/api/{rota}").json() == []
    perdido = plataforma.get(f"/api/{rota}/{criado['numero']}/versoes")
    assert perdido.status_code == 404 and "Não achei" in perdido.json()["erro"]


def test_an_empty_mandate_says_which_field_is_missing(plataforma):
    resposta = plataforma.post(
        "/api/mandates",
        json={"conteudo": {"titulo": "  ", "categoria": "Outra", "texto": ""}, "nota": ""},
    )

    assert resposta.status_code == 422
    assert resposta.json() == {
        "erro": "Confira os campos marcados.",
        "campos": {
            "titulo": "Dê um título ao mandate.",
            "categoria": "Escolha uma das opções.",
            "texto": "Escreva o texto do mandate.",
        },
    }


def test_two_skills_cannot_share_a_name(plataforma):
    criar(plataforma, "skills", SKILL)

    repetida = plataforma.post(
        "/api/skills", json={"conteudo": {**SKILL, "nome": " checagem DE mandates "}}
    )

    assert repetida.status_code == 422
    assert repetida.json()["campos"] == {"nome": "Já existe uma skill com este nome."}


def test_an_agent_keeps_its_fixed_skills_by_number(plataforma):
    skill = criar(plataforma, "skills", SKILL)

    criado = criar(plataforma, "agentes", agente(skills=[skill["numero"], skill["numero"]]))

    assert criado["conteudo"]["skills"] == [skill["numero"]]


def test_an_agent_cannot_use_a_skill_that_does_not_exist(plataforma):
    resposta = plataforma.post("/api/agentes", json={"conteudo": agente(skills=[7])})

    assert resposta.status_code == 422
    falta = "A skill S7 não existe mais. Recarregue a página."
    assert resposta.json()["campos"] == {"skills": falta}


def test_a_number_beyond_sqlite_is_refused_not_a_500(plataforma):
    grande = 99999999999999999999

    assert plataforma.get(f"/api/skills/{grande}").status_code == 422
    resposta = plataforma.post("/api/agentes", json={"conteudo": agente(skills=[10**20])})
    assert resposta.status_code == 422
    assert list(resposta.json()["campos"]) == ["skills.0"]
    exportacao = plataforma.get("/api/pacotes/exportacao", params=[("skills", grande)])
    assert exportacao.status_code == 422


def test_confluence_needs_at_least_one_space_or_the_source_turned_off(plataforma):
    sem_espaco = plataforma.post("/api/agentes", json={"conteudo": agente(confluence=[])})
    desligado = criar(plataforma, "agentes", agente(confluence=None))
    com_espacos = criar(plataforma, "agentes", agente("Redator", confluence=["ARQ", "PAG", "ARQ"]))

    assert sem_espaco.json()["campos"] == {
        "fontes.confluence": "Marque ao menos um espaço do Confluence, ou desligue a fonte."
    }
    assert desligado["conteudo"]["fontes"]["confluence"] is None
    assert com_espacos["conteudo"]["fontes"]["confluence"] == ["ARQ", "PAG"]


# O JSON aceita um surrogate solto, que o UTF-8 não codifica. Gravado, ele derrubaria toda leitura
# do cadastro depois; por isso o texto livre o recusa na entrada.
QUEBRADO = "Liste os mandates\ud800 que se aplicam."
INVALIDO = "Este texto tem um caractere inválido."


def enviar(api, metodo, caminho, corpo):
    """O corpo com o escape ASCII (\\ud800), como um cliente qualquer mandaria."""
    return api.request(
        metodo, caminho, content=json.dumps(corpo), headers={"Content-Type": "application/json"}
    )


@pytest.mark.parametrize(
    ("rota", "conteudo", "nota", "campo", "frase"),
    [
        ("mandates", {**MANDATE, "titulo": QUEBRADO}, "", "titulo", INVALIDO),
        ("mandates", {**MANDATE, "categoria": QUEBRADO}, "", "categoria", INVALIDO),
        ("mandates", {**MANDATE, "texto": QUEBRADO}, "", "texto", INVALIDO),
        ("skills", {**SKILL, "nome": QUEBRADO}, "", "nome", INVALIDO),
        ("skills", {**SKILL, "descricao": QUEBRADO}, "", "descricao", INVALIDO),
        ("skills", {**SKILL, "instrucoes": QUEBRADO}, "", "instrucoes", INVALIDO),
        ("skills", {**SKILL, "instrucoes": "Outra."}, QUEBRADO, "nota", INVALIDO),
        ("agentes", {**agente(), "nome": QUEBRADO}, "", "nome", INVALIDO),
        ("agentes", {**agente(), "descricao": QUEBRADO}, "", "descricao", INVALIDO),
        ("agentes", {**agente(), "instrucoes": QUEBRADO}, "", "instrucoes", INVALIDO),
        ("agentes", agente(confluence=["ARQ", "P\ud800"]), "", "fontes.confluence.1", INVALIDO),
    ],
)
def test_text_utf8_cannot_hold_is_refused_and_the_list_still_loads(
    plataforma, rota, conteudo, nota, campo, frase
):
    criado = criar(plataforma, rota, EXEMPLOS[rota][0])

    editado = enviar(
        plataforma, "PUT", f"/api/{rota}/{criado['numero']}", {"conteudo": conteudo, "nota": nota}
    )
    novo = enviar(plataforma, "POST", f"/api/{rota}", {"conteudo": conteudo, "nota": nota})

    assert (editado.status_code, novo.status_code) == (422, 422)
    assert editado.json()["campos"][campo] == novo.json()["campos"][campo] == frase
    assert plataforma.get(f"/api/{rota}").json() == [criado]
    assert len(plataforma.get(f"/api/{rota}/{criado['numero']}/versoes").json()) == 1


def test_a_skill_in_use_cannot_be_deleted_and_the_message_says_who_uses_it(plataforma):
    skill = criar(plataforma, "skills", SKILL)
    curador = criar(plataforma, "agentes", agente(skills=[skill["numero"]]))
    criar(plataforma, "agentes", agente("Revisor de mandates", skills=[skill["numero"]]))

    recusada = plataforma.delete(f"/api/skills/{skill['numero']}")

    assert recusada.status_code == 409
    assert recusada.json() == {
        "erro": "A skill “Checagem de mandates” é fixa nos agentes Curador de cards e "
        "Revisor de mandates. Tire a skill desses agentes antes de excluir."
    }
    assert len(plataforma.get("/api/skills").json()) == 1

    editar(plataforma, "agentes", curador["numero"], agente())
    ainda = plataforma.delete(f"/api/skills/{skill['numero']}")
    assert "é fixa no agente Revisor de mandates. Tire a skill desse agente" in ainda.json()["erro"]


def test_a_skill_is_free_to_delete_once_no_current_agent_version_uses_it(plataforma):
    skill = criar(plataforma, "skills", SKILL)
    curador = criar(plataforma, "agentes", agente(skills=[skill["numero"]]))
    editar(plataforma, "agentes", curador["numero"], agente())

    assert plataforma.delete(f"/api/skills/{skill['numero']}").status_code == 204


@pytest.mark.parametrize("metodo", ["get", "put", "delete"])
def test_an_unknown_number_is_404_with_a_sentence(plataforma, metodo):
    corpo = {"json": {"conteudo": MANDATE}} if metodo == "put" else {}

    resposta = getattr(plataforma, metodo)("/api/mandates/9", **corpo)

    assert resposta.status_code == 404
    assert resposta.json() == {"erro": "Não achei o mandate MAN-09 nesta instalação."}


def test_a_delete_from_another_origin_is_refused(plataforma):
    criado = criar(plataforma, "mandates", MANDATE)

    resposta = plataforma.delete(
        f"/api/mandates/{criado['numero']}", headers={"Origin": "http://rebind.example"}
    )

    assert resposta.status_code == 403
    assert len(plataforma.get("/api/mandates").json()) == 1


def test_the_saved_items_survive_a_restart(tmp_path):
    with TestClient(criar_app(tmp_path / "dados", None), base_url=LOCAL) as api:
        criar(api, "mandates", MANDATE)
    with TestClient(criar_app(tmp_path / "dados", None), base_url=LOCAL) as api:
        assert [m["codigo"] for m in api.get("/api/mandates").json()] == ["MAN-01"]
        assert criar(api, "mandates", MANDATE)["codigo"] == "MAN-02"


# Os espaços do Confluence que o editor de agente oferece

SITE = "https://acme.atlassian.net"


def configurar_atlassian(api):
    corpo = {"site": SITE, "email": "ana@acme.com", "token": "token-atlassian"}
    assert api.put("/api/configuracoes/atlassian", json=corpo).status_code == 200


def test_the_spaces_come_from_confluence_across_pages_and_sorted(plataforma, atlassian):
    configurar_atlassian(plataforma)
    atlassian.espacos([("PAG", "Pagamentos"), ("ARQ", "Arquitetura")], [("PLAT", "Plataforma")])

    resposta = plataforma.get("/api/atlassian/espacos").json()

    assert resposta == {
        "espacos": [
            {"chave": "ARQ", "nome": "Arquitetura"},
            {"chave": "PAG", "nome": "Pagamentos"},
            {"chave": "PLAT", "nome": "Plataforma"},
        ],
        "erro": None,
    }
    assert {p["usuario"] for p in atlassian.pedidos} == {"ana@acme.com:token-atlassian"}


def test_without_atlassian_the_editor_is_told_to_configure_it(plataforma, atlassian):
    resposta = plataforma.get("/api/atlassian/espacos").json()

    assert resposta["espacos"] == []
    assert "Configure o Atlassian" in resposta["erro"]
    assert atlassian.pedidos == []


def test_a_refused_token_becomes_a_sentence(plataforma, atlassian):
    configurar_atlassian(plataforma)
    atlassian.respostas["/wiki/api/v2/spaces"] = (401, {"message": "Unauthorized"})

    resposta = plataforma.get("/api/atlassian/espacos").json()

    assert resposta["espacos"] == []
    assert "respondeu 401" in resposta["erro"]


def test_a_next_link_to_another_host_is_not_followed(plataforma, atlassian, escuta):
    configurar_atlassian(plataforma)
    pagina = {"results": [{"key": "ARQ", "name": "Arquitetura"}], "_links": {"next": escuta.url}}
    atlassian.respostas["/wiki/api/v2/spaces"] = (200, pagina)

    resposta = plataforma.get("/api/atlassian/espacos").json()

    assert resposta["espacos"] == [{"chave": "ARQ", "nome": "Arquitetura"}]
    assert escuta.pedidos == []
