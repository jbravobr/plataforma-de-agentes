"""As telas de Configurações vistas pela API: salvar, ler de volta e testar a conexão de verdade
contra a ponte com o claude falso, um gateway falso e uma Atlassian falsa."""

import json
import sqlite3

import pytest
from apoio import completion, porta_fechada
from test_headless import INIT, result

from plataforma.banco import ARQUIVO

SITE = "https://acme.atlassian.net"
MAPA = {"rapido": "claude-haiku", "padrao": "claude-sonnet", "forte": "claude-opus"}


def mensagem(texto="ok", stop_reason="end_turn"):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku",
        "content": [{"type": "text", "text": texto}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 2},
    }


def headless(url, token="segredo"):
    return {"modo": "headless", "url_da_ponte": url, "token": token}


def gateway(url, formato="anthropic", chave="sk-virtual-1"):
    return {"modo": "gateway", "url": url, "chave": chave, "formato": formato, "modelos": MAPA}


def conta(token="token-atlassian"):
    return {"site": SITE, "email": "ana@acme.com", "token": token}


# Salvar e ler de volta


def test_the_saved_model_comes_back_without_the_secret(plataforma, tmp_path):
    salvo = plataforma.put("/api/configuracoes/modelo", json=headless("http://192.168.80.1:8765"))
    lido = plataforma.get("/api/configuracoes/modelo")

    visto = {"modo": "headless", "url_da_ponte": "http://192.168.80.1:8765", "token_guardado": True}
    assert salvo.json() == visto and lido.json() == visto
    with sqlite3.connect(tmp_path / "dados" / ARQUIVO) as banco:
        (dados,) = banco.execute("select dados from configuracoes where nome='modelo'").fetchone()
    assert set(json.loads(dados)["token"]) == {"cifrado"}
    assert "segredo" not in dados


def test_nothing_is_configured_on_a_new_installation(plataforma):
    assert plataforma.get("/api/configuracoes/modelo").json() is None
    assert plataforma.get("/api/configuracoes/atlassian").json() is None


def test_a_secret_left_out_keeps_the_saved_one(plataforma):
    plataforma.put("/api/configuracoes/atlassian", json=conta("primeiro"))
    plataforma.put("/api/configuracoes/atlassian", json={**conta(None), "email": "bia@acme.com"})

    lido = plataforma.get("/api/configuracoes/atlassian").json()

    assert lido == {"site": SITE, "email": "bia@acme.com", "token_guardado": True}


def test_the_saved_gateway_shows_the_format_and_the_model_map(plataforma):
    plataforma.put("/api/configuracoes/modelo", json=gateway("https://llm.acme.com", "openai"))

    assert plataforma.get("/api/configuracoes/modelo").json() == {
        "modo": "gateway",
        "url": "https://llm.acme.com",
        "chave_guardada": True,
        "formato": "openai",
        "modelos": MAPA,
    }


# Validação na fronteira


@pytest.mark.parametrize(
    ("corpo", "campo", "trecho"),
    [
        (headless("192.168.80.1:8765"), "url_da_ponte", "http://192.168.80.1:8765"),
        (headless("http://192.168.80.1:8765", ""), "token", "Cole o token"),
        (headless("http://192.168.80.1:8765", None), "token", "Cole o token"),
        (gateway("https://llm.acme.com/v1"), "url", "/v1"),
        (gateway("https://llm.acme.com", chave=None), "chave", "chave"),
        (
            {**gateway("https://llm.acme.com"), "modelos": {**MAPA, "rapido": " "}},
            "modelos.rapido",
            "nome deste nível",
        ),
        ({**gateway("https://llm.acme.com"), "formato": "gemini"}, "formato", "opções"),
        ({"url_da_ponte": "http://192.168.80.1:8765"}, "modo", "Claude Code (headless)"),
    ],
)
def test_an_invalid_model_names_the_field_and_says_what_to_fix(plataforma, corpo, campo, trecho):
    resposta = plataforma.put("/api/configuracoes/modelo", json=corpo)

    assert resposta.status_code == 422
    assert resposta.json()["erro"] == "Confira os campos marcados."
    assert trecho in resposta.json()["campos"][campo]
    assert plataforma.get("/api/configuracoes/modelo").json() is None


@pytest.mark.parametrize(
    ("campo", "valor", "trecho"),
    [
        ("site", "https://acme.example.com", "https://<nome>.atlassian.net"),
        ("site", "http://acme.atlassian.net", "https://<nome>.atlassian.net"),
        ("site", "", "https://<nome>.atlassian.net"),
        ("email", "ana", "e-mail"),
        ("token", "", "id.atlassian.com"),
    ],
)
def test_an_invalid_atlassian_account_names_the_field(plataforma, campo, valor, trecho):
    resposta = plataforma.put("/api/configuracoes/atlassian", json={**conta(), campo: valor})

    assert resposta.status_code == 422
    assert trecho in resposta.json()["campos"][campo]


@pytest.mark.parametrize(
    ("caminho", "corpo", "campo"),
    [
        ("atlassian", {**conta(), "email": "ana\ud800@acme.com"}, "email"),
        ("modelo", headless("http://192.168.80.1:8765/\ud800"), "url_da_ponte"),
        ("modelo", gateway("https://gw.acme.com/\ud800"), "url"),
        (
            "modelo",
            {**gateway("https://gw.acme.com"), "modelos": {**MAPA, "rapido": "haiku\ud800"}},
            "modelos.rapido",
        ),
    ],
)
def test_a_setting_utf8_cannot_hold_is_refused_and_the_screen_still_loads(
    plataforma, caminho, corpo, campo
):
    resposta = plataforma.put(
        f"/api/configuracoes/{caminho}",
        content=json.dumps(corpo),
        headers={"Content-Type": "application/json"},
    )

    assert resposta.status_code == 422
    assert resposta.json()["campos"][campo] == "Este texto tem um caractere inválido."
    assert plataforma.get(f"/api/configuracoes/{caminho}").status_code == 200


def test_the_site_is_kept_in_one_form(plataforma):
    corpo = {**conta(), "site": " https://ACME.atlassian.net/ "}

    assert plataforma.put("/api/configuracoes/atlassian", json=corpo).json()["site"] == SITE


def test_switching_to_the_gateway_asks_for_its_key(plataforma):
    plataforma.put("/api/configuracoes/modelo", json=headless("http://192.168.80.1:8765"))

    resposta = plataforma.put("/api/configuracoes/modelo", json=gateway("https://x.io", chave=None))

    assert resposta.status_code == 422 and "chave" in resposta.json()["campos"]


# Testar conexão: headless pela ponte real, com o claude falso


def test_the_headless_test_reaches_the_bridge_and_asks_haiku(plataforma, roteiro, subir):
    roteiro.passos({"linhas": [INIT, result(texto="ok", stop="end_turn")]})
    ponte = subir()

    resposta = plataforma.post(
        "/api/configuracoes/modelo/teste", json=headless(ponte.servidor.url, ponte.ponte.token)
    ).json()

    assert resposta["ok"] is True
    assert resposta["titulo"] == "Ponte encontrada e Claude Code respondendo"
    assert "9.9.9 (Claude Falso)" in resposta["linhas"][0]
    assert resposta["linhas"][1].startswith("Nível rápido (haiku): “ok”")
    argv = roteiro.chamadas()[0]["argv"]
    assert argv[argv.index("--model") + 1] == "haiku"


def test_the_headless_test_uses_the_saved_token(plataforma, roteiro, subir):
    roteiro.passos({"linhas": [INIT, result(texto="ok", stop="end_turn")]})
    ponte = subir()
    plataforma.put(
        "/api/configuracoes/modelo", json=headless(ponte.servidor.url, ponte.ponte.token)
    )

    resposta = plataforma.post(
        "/api/configuracoes/modelo/teste", json=headless(ponte.servidor.url, None)
    ).json()

    assert resposta["ok"] is True


def test_the_headless_test_says_how_to_start_the_bridge_when_it_is_down(plataforma):
    url = porta_fechada()

    resposta = plataforma.post("/api/configuracoes/modelo/teste", json=headless(url)).json()

    assert resposta["ok"] is False and resposta["titulo"] == "A ponte não respondeu"
    assert (
        f"A ponte não respondeu em {url}: suba a ponte no host com uv run" in resposta["linhas"][0]
    )
    assert "ponte_claude.py --endereco" in resposta["linhas"][0]


def test_the_headless_test_says_the_token_is_wrong(plataforma, subir):
    ponte = subir()

    resposta = plataforma.post(
        "/api/configuracoes/modelo/teste", json=headless(ponte.servidor.url, "outro")
    ).json()

    assert resposta["ok"] is False and resposta["titulo"] == "A ponte recusou o token"
    assert "muda toda vez que a ponte sobe" in resposta["linhas"][0]


def test_the_headless_test_says_when_the_claude_fails(plataforma, roteiro, subir):
    roteiro.passos({"linhas": [], "stderr": "Invalid API key · Please run /login", "codigo": 1})
    ponte = subir()

    resposta = plataforma.post(
        "/api/configuracoes/modelo/teste", json=headless(ponte.servidor.url, ponte.ponte.token)
    ).json()

    assert resposta["ok"] is False
    assert resposta["titulo"] == "A ponte respondeu, mas o Claude Code falhou"
    assert any("Please run /login" in linha for linha in resposta["linhas"])
    assert "confira se ele está logado" in resposta["linhas"][-1]


# Testar conexão: gateway falso nos dois formatos


@pytest.mark.parametrize(
    ("formato", "caminho", "resposta_ok", "teto"),
    [
        ("anthropic", "/v1/messages", mensagem(), "max_tokens"),
        ("openai", "/v1/chat/completions", completion("ok"), "max_completion_tokens"),
    ],
)
def test_the_gateway_test_calls_the_fast_model_in_the_chosen_format(
    plataforma, fake, formato, caminho, resposta_ok, teto
):
    fake.reply(body=resposta_ok)

    resposta = plataforma.post(
        "/api/configuracoes/modelo/teste", json=gateway(fake.url, formato)
    ).json()

    assert resposta["ok"] is True
    assert resposta["titulo"] == "Conexão com o gateway funcionando"
    assert resposta["linhas"][0].startswith("Rápido → claude-haiku: “ok”")
    [pedido] = fake.requests
    assert pedido["path"] == caminho
    assert pedido["body"]["model"] == "claude-haiku" and pedido["body"][teto] == 32


@pytest.mark.parametrize("formato", ["anthropic", "openai"])
@pytest.mark.parametrize(
    ("status", "titulo"),
    [
        (401, "O gateway recusou a chave"),
        (404, "O gateway não achou o caminho ou o modelo"),
        (400, "O gateway respondeu 400"),
    ],
)
def test_the_gateway_test_explains_a_refusal(plataforma, fake, formato, status, titulo):
    fake.reply(status, {"error": {"message": "modelo claude-haiku não liberado"}})

    resposta = plataforma.post(
        "/api/configuracoes/modelo/teste", json=gateway(fake.url, formato)
    ).json()

    assert resposta["ok"] is False and resposta["titulo"] == titulo
    assert resposta["linhas"][-1] == "O gateway disse: modelo claude-haiku não liberado"
    assert len(fake.requests) == 1


@pytest.mark.parametrize("formato", ["anthropic", "openai"])
@pytest.mark.parametrize(
    "resposta_200", [{"raw": b"<html>login</html>"}, {"body": {}}], ids=["html", "json-vazio"]
)
def test_a_gateway_answering_outside_the_contract_is_reported(
    plataforma, fake, formato, resposta_200
):
    fake.reply(**resposta_200)

    pedido = plataforma.post("/api/configuracoes/modelo/teste", json=gateway(fake.url, formato))

    assert pedido.status_code == 200
    assert pedido.json()["ok"] is False
    assert pedido.json()["titulo"] == "O gateway respondeu fora do formato"


@pytest.mark.parametrize("formato", ["anthropic", "openai"])
def test_the_gateway_test_says_when_the_gateway_is_unreachable(plataforma, formato):
    url = porta_fechada()

    resposta = plataforma.post("/api/configuracoes/modelo/teste", json=gateway(url, formato)).json()

    assert resposta["ok"] is False and resposta["titulo"] == "O gateway não respondeu"
    assert url in resposta["linhas"][0]


# Testar conexão: Atlassian falsa


def test_the_atlassian_test_reads_the_account_and_searches_confluence(plataforma, atlassian):
    atlassian.conta()

    resposta = plataforma.post("/api/configuracoes/atlassian/teste", json=conta()).json()

    assert resposta == {
        "ok": True,
        "titulo": f"Conectado a {SITE}",
        "linhas": [
            "Jira: conta de Ana Arquiteta (ana@acme.com).",
            "Confluence: a busca respondeu e você enxerga 42 páginas.",
        ],
    }
    myself, busca = atlassian.pedidos
    assert myself["caminho"] == "/rest/api/3/myself"
    assert myself["usuario"] == "ana@acme.com:token-atlassian"
    assert busca["caminho"] == "/wiki/rest/api/search"
    assert busca["busca"] == {"cql": ["type=page"], "limit": ["1"]}


def test_the_atlassian_test_says_the_token_is_wrong(plataforma, atlassian):
    atlassian.respostas["/rest/api/3/myself"] = (401, {"message": "Unauthorized"})

    resposta = plataforma.post("/api/configuracoes/atlassian/teste", json=conta()).json()

    assert resposta["ok"] is False
    assert resposta["titulo"] == "O Atlassian recusou o e-mail ou o API token"
    assert "id.atlassian.com" in resposta["linhas"][0]


def test_the_atlassian_test_says_when_confluence_fails(plataforma, atlassian):
    atlassian.conta()
    atlassian.respostas["/wiki/rest/api/search"] = (404, {"message": "sem Confluence"})

    resposta = plataforma.post("/api/configuracoes/atlassian/teste", json=conta()).json()

    assert resposta["ok"] is False
    assert resposta["titulo"] == "Jira conectado, mas a busca no Confluence falhou"
    assert resposta["linhas"][0] == "Jira: conta de Ana Arquiteta (ana@acme.com)."
    assert "respondeu 404" in resposta["linhas"][1]


def test_the_atlassian_test_uses_the_saved_token(plataforma, atlassian):
    atlassian.conta()
    plataforma.put("/api/configuracoes/atlassian", json=conta("guardado"))

    plataforma.post("/api/configuracoes/atlassian/teste", json=conta(None))

    assert atlassian.pedidos[0]["usuario"] == "ana@acme.com:guardado"
