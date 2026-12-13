import os
import sys
import threading

import pytest
from roteiro_claude import CLAUDE
from test_gateway_openai import FakeGateway, completion
from test_headless import result
from typer.testing import CliRunner
from workers import ROOT

from plataforma.cli import app
from plataforma.modelo import escolha
from plataforma.modelo.ponte_claude import Ponte, ServidorDaPonte

KEY = "sk-segredo-1234"
MODEL = "claude-opus-5-5"
USE = f"{MODEL} (esforço medium)"
CLEAN = dict.fromkeys(
    ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_RAIZ", "LLM_CLAUDE"]
    + ["LLM_PONTE_URL", "LLM_PONTE_TOKEN"],
    "",
)


@pytest.fixture
def check(monkeypatch):
    def run(**env):
        saida = CliRunner().invoke(app, ["llm", "check"], env=CLEAN | env)
        assert KEY not in saida.output
        return saida

    monkeypatch.chdir(ROOT)
    return run


@pytest.fixture
def gateway():
    fake = FakeGateway()
    threading.Thread(target=fake.server.serve_forever, daemon=True).start()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def ponte(roteiro):
    servidor = ServidorDaPonte(
        "127.0.0.1", 0, Ponte(CLAUDE, roteiro.raiz, KEY, limite=1, prazo=30.0)
    )
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield servidor
    servidor.shutdown()
    servidor.server_close()


def openai(gateway, **env):
    chosen = {"LLM_PROVEDOR": "openai", "LLM_BASE_URL": gateway.url, "LLM_API_KEY": KEY}
    return chosen | {"LLM_MODEL": MODEL} | env


def test_the_openai_gateway_is_listed_and_asked_with_a_schema(check, gateway):
    gateway.models = {"data": [{"id": MODEL}]}
    gateway.reply(body=completion("ok"))

    saida = check(**openai(gateway))

    assert saida.exit_code == 0, saida.output
    assert saida.output.splitlines() == [
        f"destino: {gateway.url}",
        f"modelo: {USE}",
        f"{USE}: ok",
    ]
    [call] = gateway.requests
    assert call["body"]["reasoning_effort"] == "medium"
    assert call["body"]["response_format"]["type"] == "json_schema"


@pytest.mark.parametrize(
    ("models", "aviso"),
    [
        (
            {"data": [{"id": "outro"}]},
            f"aviso: {MODEL} não está entre os modelos do gateway (outro)",
        ),
        ("<html>", "aviso: o gateway não listou os modelos"),
        (None, "aviso: o gateway não listou os modelos (404)"),
    ],
)
def test_the_openai_listing_is_only_a_warning(check, gateway, models, aviso):
    gateway.models = models
    gateway.reply(body=completion("ok"))

    saida = check(**openai(gateway))

    assert saida.exit_code == 0, saida.output
    assert saida.stderr.startswith(aviso)


@pytest.mark.parametrize(
    ("status", "textos"),
    [
        (401, ["401", "LLM_API_KEY"]),
        (403, ["403", "LLM_API_KEY"]),
        (404, ["404", "LLM_MODEL", "LLM_BASE_URL"]),
        (400, ["400", "LLM_MODEL", "modelo *** inexistente"]),
    ],
)
def test_an_openai_failure_says_what_to_check_without_the_key(check, gateway, status, textos):
    gateway.models = {"data": [{"id": MODEL}]}
    body = {"error": {"message": f"modelo {KEY} inexistente"}}
    for _ in range(3):
        gateway.reply(status, body=body)

    saida = check(**openai(gateway))

    assert saida.exit_code == 2
    assert all(texto in saida.stderr for texto in textos), saida.stderr
    assert status == 400 or "inexistente" not in saida.stderr


def test_an_openai_gateway_that_refuses_the_effort_is_named(check, gateway):
    gateway.models = {"data": [{"id": MODEL}]}
    gateway.reply(400, body={"error": {"message": "reasoning_effort"}})
    gateway.reply(body=completion("ok"))

    saida = check(**openai(gateway))

    assert saida.exit_code == 2
    assert "recusa o esforço" in saida.stderr


def test_an_openai_gateway_that_refuses_the_schema_is_named(check, gateway):
    gateway.models = {"data": [{"id": MODEL}]}
    gateway.reply(400, body={"error": {"message": "response_format"}})
    gateway.reply(400, body={"error": {"message": "response_format"}})
    gateway.reply(body=completion("ok"))

    saida = check(**openai(gateway))

    assert saida.exit_code == 2
    assert "recusa o schema da resposta" in saida.stderr
    assert "response_format" not in gateway.requests[2]["body"]


def test_an_openai_gateway_that_is_down_shows_target_and_cause(check, gateway):
    gateway.server.shutdown()
    gateway.server.server_close()

    saida = check(**openai(gateway))

    assert saida.exit_code == 2
    assert f"sem conexão com {gateway.url} (ConnectError" in saida.stderr


def test_the_local_claude_shows_its_path_and_version(check, roteiro, monkeypatch):
    real = escolha.TransporteLocal
    monkeypatch.setattr(escolha, "TransporteLocal", lambda claude, raiz: real(CLAUDE, raiz))
    roteiro.passos({"linhas": [result(texto="ok")]})

    saida = check(LLM_PROVEDOR="local", LLM_CLAUDE=sys.executable, LLM_RAIZ=str(roteiro.raiz))

    assert saida.exit_code == 0, saida.output
    assert saida.output.splitlines() == [
        f"destino: claude local em {CLAUDE[0]}, 9.9.9 (Claude Falso)",
        f"modelo: {USE}",
        f"{USE}: ok",
    ]
    argv = roteiro.chamadas()[0]["argv"]
    assert (argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1]) == (MODEL, "medium")
    assert "--json-schema" in argv


def test_a_local_program_without_a_version_fails_before_the_call(check, tmp_path):
    programa = tmp_path / ("falso.exe" if os.name == "nt" else "falso")
    programa.write_bytes(b"")

    saida = check(LLM_PROVEDOR="local", LLM_CLAUDE=str(programa), LLM_RAIZ=str(tmp_path / "raiz"))

    assert saida.exit_code == 2
    assert "não informou a versão" in saida.stderr and "LLM_CLAUDE" in saida.stderr


def test_the_bridge_shows_its_address_and_the_claude_version(check, roteiro, ponte):
    roteiro.passos({"linhas": [result(texto="ok")]})

    saida = check(LLM_PROVEDOR="ponte", LLM_PONTE_URL=ponte.url, LLM_PONTE_TOKEN=KEY)

    assert saida.exit_code == 0, saida.output
    assert saida.stdout.splitlines() == [
        f"destino: ponte em {ponte.url}, 9.9.9 (Claude Falso)",
        f"modelo: {USE}",
        f"{USE}: ok",
    ]


def test_the_wrong_bridge_token_names_the_variable(check, ponte):
    saida = check(LLM_PROVEDOR="ponte", LLM_PONTE_URL=ponte.url, LLM_PONTE_TOKEN="errado")

    assert saida.exit_code == 2
    assert "401: token errado" in saida.stderr and "LLM_PONTE_TOKEN" in saida.stderr


def test_a_bridge_that_is_down_names_the_variable(check, ponte):
    ponte.shutdown()
    ponte.server_close()

    saida = check(LLM_PROVEDOR="ponte", LLM_PONTE_URL=ponte.url, LLM_PONTE_TOKEN=KEY)

    assert saida.exit_code == 2
    assert f"sem conexão com a ponte em {ponte.url}" in saida.stderr
    assert "LLM_PONTE_URL" in saida.stderr


def test_a_headless_error_is_shown_as_the_provider_wrote_it(check, roteiro, ponte):
    erro = result(is_error=True, texto="sem login", status=401)
    roteiro.passos({"linhas": [erro], "codigo": 1})

    saida = check(LLM_PROVEDOR="ponte", LLM_PONTE_URL=ponte.url, LLM_PONTE_TOKEN=KEY)

    assert saida.exit_code == 2
    assert (
        f"erro: {USE}: o claude terminou com erro (success, status 401): sem login" in saida.stderr
    )
