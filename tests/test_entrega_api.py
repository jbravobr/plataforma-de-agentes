"""A entrega pela API: a execução sobre um card do Jira chega à revisão pelo gateway falso, o
arquiteto responde e aceita, e a entrega vai ao Atlassian falso local, que guarda a página, os
anexos e o comentário. Nada sai para um Atlassian real."""

import io
import logging
import threading
import zipfile

import pytest
from apoio_conversa import EMAIL, SITE, card
from atlassian_falso import AtlassianFalso
from fastapi.testclient import TestClient
from test_artefatos import png
from test_revisao_api import ate_a_revisao

from plataforma.app import criar_app

TOKEN = "token-atlassian-secreto"


@pytest.fixture
def falso():
    servidor = AtlassianFalso()
    servidor.conta()
    servidor.respostas["/rest/api/3/issue/PSR-482"] = (200, card())
    threading.Thread(target=servidor.servidor.serve_forever, daemon=True).start()
    yield servidor
    servidor.servidor.shutdown()
    servidor.servidor.server_close()


@pytest.fixture
def api(tmp_path, falso):
    app = criar_app(tmp_path / "dados", None, lambda site: falso.url)
    with TestClient(app, base_url="http://127.0.0.1") as cliente:
        corpo = {"site": SITE, "email": EMAIL, "token": TOKEN}
        assert cliente.put("/api/configuracoes/atlassian", json=corpo).status_code == 200
        yield cliente


def revisada(api, fake, colado=None):
    """A execução com tudo respondido e aceito, e o PNG do fluxo gerado como a tela faz."""
    id_ = ate_a_revisao(api, fake, colado=colado)
    a_revisao = f"/api/execucoes/{id_}/revisao"
    for codigo in ("P1", "P2"):
        api.put(f"{a_revisao}/perguntas/{codigo}", json={"texto": "O time de plataforma."})
    vista = api.get(a_revisao).json()
    for a in vista["artefatos"]:
        api.put(f"{a_revisao}/artefatos/{a['id']}/aceite", json={"versao": a["versao"]})
    return id_


def gerar_png(api):
    resposta = api.put(
        "/api/artefatos/3/versoes/1/png", content=png(), headers={"Content-Type": "image/png"}
    )
    assert resposta.status_code == 204, resposta.text


def test_the_delivery_goes_to_confluence_jira_and_the_zip_and_again_to_the_same_places(
    api, fake, falso
):
    id_ = revisada(api, fake)
    a_entrega = f"/api/execucoes/{id_}/entrega"
    vista = api.get(a_entrega).json()
    assert vista["estado"] == "pronta_para_entrega"
    assert vista["destinos"] == ["confluence", "jira", "download"]
    assert vista["anexos"] == ["psr-482-fluxo.mmd", "psr-482-fluxo.drawio", "psr-482-fluxo.png"]
    assert vista["zip"] == "psr-482-artefatos.zip"

    sem_png = api.post(f"{a_entrega}/confluence", json={"espaco": "ARQ", "pai": None})
    assert sem_png.status_code == 409
    assert sem_png.json()["erro"].startswith("Falta gerar o PNG de: diagrama de fluxo")
    cedo = api.post(f"{a_entrega}/jira")
    assert cedo.json() == {
        "erro": "Publique no Confluence primeiro: o comentário leva o link da página."
    }
    gerar_png(api)

    publicada = api.post(f"{a_entrega}/confluence", json={"espaco": "ARQ", "pai": None}).json()
    assert publicada["confluence"]["estado"] == "feito"
    assert publicada["estado"] == "pronta_para_entrega"
    [pagina] = falso.paginas.values()
    assert publicada["pagina"]["id"] == pagina["id"]
    assert publicada["pagina"]["url"].startswith(f"{SITE}/wiki/")
    assert sorted(falso.anexos[pagina["id"]]) == sorted(vista["anexos"])
    assert "Resposta do arquiteto:</strong> O time de plataforma." in pagina["corpo"]

    comentada = api.post(f"{a_entrega}/jira").json()
    assert comentada["estado"] == "entregue" and comentada["jira"]["estado"] == "feito"
    [guardado] = falso.comentarios["PSR-482"]
    assert publicada["pagina"]["url"] in str(guardado["body"])

    baixado = api.post(f"{a_entrega}/zip")
    assert baixado.headers["content-disposition"] == 'attachment; filename="psr-482-artefatos.zip"'
    with zipfile.ZipFile(io.BytesIO(baixado.content)) as pacote:
        assert pacote.namelist() == api.get(a_entrega).json()["arquivos"]

    resposta = api.put(
        f"/api/execucoes/{id_}/revisao/perguntas/P2", json={"texto": "Trinta dias de DLQ."}
    ).json()
    assert resposta["estado"] == "esperando_revisao"
    pendente = api.get(a_entrega).json()
    assert pendente["confluence"]["estado"] == "pendente" and pendente["pagina"] is not None
    api.put(f"/api/execucoes/{id_}/revisao/artefatos/2/aceite", json={"versao": 1})
    de_novo = api.post(f"{a_entrega}/confluence", json={"espaco": "ARQ", "pai": None}).json()
    api.post(f"{a_entrega}/jira")

    assert de_novo["pagina"]["id"] == pagina["id"] and de_novo["pagina"]["versao"] == 2
    assert len(falso.paginas) == 1 and len(falso.comentarios["PSR-482"]) == 1
    assert "Trinta dias de DLQ." in pagina["corpo"]
    assert falso.comentarios["PSR-482"][0]["versoes"] == 2
    assert api.get(a_entrega).json()["estado"] == "entregue"
    assert {p["usuario"] for p in falso.pedidos} == {f"{EMAIL}:{TOKEN}"}


def test_a_failed_step_keeps_the_others_and_never_shows_the_token(api, fake, falso, caplog):
    id_ = revisada(api, fake)
    gerar_png(api)
    a_entrega = f"/api/execucoes/{id_}/entrega"
    api.post(f"{a_entrega}/zip")
    falso.falhar("POST", "/wiki/api/v2/pages", 500, {"message": f"quebrou com {TOKEN}"})

    with caplog.at_level(logging.DEBUG):
        falhou = api.post(f"{a_entrega}/confluence", json={"espaco": "ARQ", "pai": None})

    corpo = falhou.json()
    assert falhou.status_code == 200
    assert corpo["confluence"]["motivo"] == (
        "O Confluence não recebeu a entrega. O Confluence respondeu 500 ao criar a página no "
        "espaço ARQ: quebrou com ***."
    )
    assert corpo["motivo"] == corpo["confluence"]["motivo"]
    assert corpo["download"]["estado"] == "feito" and corpo["jira"]["estado"] == "pendente"
    assert corpo["estado"] == "pronta_para_entrega"
    execucao = api.get(f"/api/execucoes/{id_}").text
    assert TOKEN not in falhou.text and TOKEN not in execucao and TOKEN not in caplog.text

    de_novo = api.post(f"{a_entrega}/confluence", json={"espaco": "ARQ", "pai": None}).json()
    assert de_novo["confluence"]["estado"] == "feito" and de_novo["motivo"] is None


def test_the_zip_is_a_post_from_the_platform_and_a_get_or_another_site_changes_nothing(
    api, fake, falso
):
    """Baixar o zip muda o estado da entrega e pode fechá-la: é um POST, que a checagem de
    origem cobre. Uma página de outro site no navegador do arquiteto não marca o download."""
    id_ = revisada(api, fake, colado="Conciliação fora da janela\nO lote passa da janela.")
    gerar_png(api)
    a_entrega = f"/api/execucoes/{id_}/entrega"

    lido = api.get(f"{a_entrega}/zip")
    de_fora = api.post(f"{a_entrega}/zip", headers={"Origin": "http://outro-site.example"})

    assert lido.status_code == 405
    assert de_fora.status_code == 403
    intacta = api.get(a_entrega).json()
    assert intacta["download"] == {"estado": "pendente"}
    assert intacta["estado"] == "pronta_para_entrega"
    baixado = api.post(f"{a_entrega}/zip", headers={"Origin": "http://127.0.0.1"})
    assert baixado.status_code == 200
    assert api.get(a_entrega).json()["estado"] == "entregue"


def test_a_pasted_card_offers_only_the_download_and_says_why(api, fake, falso):
    id_ = revisada(api, fake, colado="Conciliação fora da janela\nO lote passa da janela.")
    gerar_png(api)
    a_entrega = f"/api/execucoes/{id_}/entrega"

    vista = api.get(a_entrega).json()
    recusa = api.post(f"{a_entrega}/confluence", json={"espaco": "ARQ", "pai": None})
    baixado = api.post(f"{a_entrega}/zip")

    assert vista["destinos"] == ["download"]
    assert vista["so_download"].startswith("O card PSR-482 foi colado no disparo")
    assert vista["comentario_previsto"] is None
    assert recusa.status_code == 409 and recusa.json()["erro"] == vista["so_download"]
    assert baixado.status_code == 200
    assert api.get(a_entrega).json()["estado"] == "entregue"
    assert not falso.paginas and not falso.comentarios


def test_the_parent_page_is_chosen_from_the_space_and_remembered(api, fake, falso):
    falso.paginas["900"] = {
        "id": "900",
        "title": "Pagamentos",
        "spaceId": "65537",
        "parentId": None,
        "corpo": "",
        "representacao": "storage",
        "versao": 1,
    }
    id_ = revisada(api, fake)
    gerar_png(api)

    paginas = api.get("/api/atlassian/paginas", params={"espaco": "ARQ"}).json()
    invalido = api.get("/api/atlassian/paginas", params={"espaco": "A R Q"})
    api.post(f"/api/execucoes/{id_}/entrega/confluence", json={"espaco": "ARQ", "pai": "900"})

    assert paginas == {"paginas": [{"id": "900", "titulo": "Pagamentos"}], "erro": None}
    assert invalido.status_code == 422
    nova = [p for p in falso.paginas.values() if p["id"] != "900"]
    assert [p["parentId"] for p in nova] == ["900"]
    assert api.get(f"/api/execucoes/{id_}/entrega").json()["destino_sugerido"] == {
        "espaco": "ARQ",
        "pai": "900",
    }


def test_a_publication_from_the_screen_reads_the_spaces_once(api, fake, falso):
    """A tela lista os espaços, as páginas do escolhido e publica: o id do espaço vem da lista,
    sem ler /wiki/api/v2/spaces de novo a cada passo."""
    id_ = revisada(api, fake)
    gerar_png(api)
    antes = len(falso.pedidos)

    espacos = api.get("/api/atlassian/espacos").json()
    paginas = api.get("/api/atlassian/paginas", params={"espaco": "ARQ"}).json()
    publicada = api.post(
        f"/api/execucoes/{id_}/entrega/confluence", json={"espaco": "ARQ", "pai": None}
    ).json()

    assert [e["chave"] for e in espacos["espacos"]] == ["ARQ"]
    assert paginas["erro"] is None
    assert publicada["confluence"]["estado"] == "feito"
    lidas = [p for p in falso.pedidos[antes:] if p["caminho"] == "/wiki/api/v2/spaces"]
    assert len(lidas) == 1


def test_a_publication_without_the_list_reads_the_space_once(api, fake, falso):
    id_ = revisada(api, fake)
    gerar_png(api)
    antes = len(falso.pedidos)

    publicada = api.post(
        f"/api/execucoes/{id_}/entrega/confluence", json={"espaco": "ARQ", "pai": None}
    ).json()
    de_novo = api.post(
        f"/api/execucoes/{id_}/entrega/confluence", json={"espaco": "ARQ", "pai": None}
    ).json()

    assert publicada["confluence"]["estado"] == de_novo["confluence"]["estado"] == "feito"
    lidas = [p for p in falso.pedidos[antes:] if p["caminho"] == "/wiki/api/v2/spaces"]
    assert len(lidas) == 1
