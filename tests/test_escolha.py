import os
import sys
import threading
from pathlib import Path

import pytest
from roteiro_claude import CLAUDE
from test_headless import ask, result
from workers import ROOT, worker_settings

from plataforma.api.routes.health import integrations
from plataforma.config import ConfigError, load_platform_config
from plataforma.modelo import ponte_claude
from plataforma.modelo.escolha import build_provedor
from plataforma.modelo.gateway import GatewayAnthropic
from plataforma.modelo.gateway_openai import GatewayOpenAI
from plataforma.modelo.headless import Headless
from plataforma.modelo.ponte_claude import Ponte, ServidorDaPonte
from plataforma.modelo.provedor import TEXTO
from plataforma.modelo.transporte_local import TransporteLocal

CONFIG = load_platform_config(ROOT / "config" / "platform.toml")
GATEWAY = {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "chave"}
PONTE = {"LLM_PONTE_URL": "http://192.168.80.1:8765", "LLM_PONTE_TOKEN": "segredo"}
ALIAS = "avaliacao-padrao"


@pytest.mark.parametrize(
    ("env", "tipo", "modelo"),
    [
        ({**GATEWAY}, GatewayAnthropic, ALIAS),
        ({"LLM_API_KEY": "chave"}, GatewayAnthropic, "claude-opus-5-5"),
        ({**GATEWAY, "LLM_PROVEDOR": " "}, GatewayAnthropic, ALIAS),
        ({**GATEWAY, "LLM_PROVEDOR": "anthropic"}, GatewayAnthropic, ALIAS),
        ({**GATEWAY, "LLM_PROVEDOR": " openai "}, GatewayOpenAI, ALIAS),
        ({"LLM_PROVEDOR": "local", "LLM_CLAUDE": sys.executable}, Headless, "claude-opus-5-5"),
        ({**PONTE, "LLM_PROVEDOR": "ponte"}, Headless, "claude-opus-5-5"),
    ],
)
def test_the_environment_picks_the_provider(env, tipo, modelo):
    provedor = build_provedor(CONFIG, env)

    assert type(provedor) is tipo
    assert provedor.model(ALIAS) == modelo
    trocado = build_provedor(CONFIG, {**env, "LLM_MODEL": "outro-modelo"})
    assert trocado.model(ALIAS) == "outro-modelo"


@pytest.mark.parametrize(
    ("env", "nomes"),
    [
        ({"LLM_PROVEDOR": "gemini"}, ["LLM_PROVEDOR", "anthropic, openai, local, ponte"]),
        ({}, ["LLM_API_KEY"]),
        ({"LLM_PROVEDOR": "openai", "LLM_API_KEY": "k"}, ["LLM_BASE_URL"]),
        ({"LLM_PROVEDOR": "local", "LLM_CLAUDE": "nao-existe"}, ["LLM_CLAUDE"]),
        ({"LLM_PROVEDOR": "ponte"}, ["LLM_PONTE_URL", "LLM_PONTE_TOKEN"]),
        ({**PONTE, "LLM_PROVEDOR": "ponte", "LLM_PONTE_TOKEN": " "}, ["LLM_PONTE_TOKEN"]),
        ({**PONTE, "LLM_PROVEDOR": "ponte", "LLM_PONTE_URL": "host:8765"}, ["LLM_PONTE_URL"]),
        ({**PONTE, "LLM_PROVEDOR": "ponte", "LLM_PONTE_TOKEN": "segredoé"}, ["LLM_PONTE_TOKEN"]),
        (
            {**PONTE, "LLM_PROVEDOR": "ponte", "LLM_PONTE_URL": "http://ana:segredo@host"},
            ["LLM_PONTE_URL"],
        ),
    ],
)
def test_an_incomplete_choice_names_the_variable(env, nomes):
    with pytest.raises(ConfigError) as caught:
        build_provedor(CONFIG, env)

    assert all(nome in str(caught.value) for nome in nomes)
    assert "segredo" not in str(caught.value)


@pytest.mark.parametrize(
    "env",
    [
        {"LLM_PROVEDOR": "local", "LLM_CLAUDE": sys.executable},
        {**PONTE, "LLM_PROVEDOR": "ponte"},
    ],
)
def test_the_host_claude_reads_its_own_table(env):
    tabelas = {"direct": {ALIAS: "da-api"}, "headless": {ALIAS: "do-claude"}}
    models = CONFIG.models.model_copy(update=tabelas)

    provedor = build_provedor(CONFIG.model_copy(update={"models": models}), env)

    assert provedor.model(ALIAS) == "do-claude"


def test_the_local_choice_uses_the_default_root_or_the_one_given(tmp_path, monkeypatch):
    usados = []
    monkeypatch.setattr(
        TransporteLocal, "__call__", lambda self, pedido: usados.append(self) or iter(())
    )
    env = {"LLM_PROVEDOR": "local", "LLM_CLAUDE": sys.executable}
    for extra in ({}, {"LLM_RAIZ": f" {tmp_path} "}):
        with pytest.raises(Exception, match="sem result"):
            ask(build_provedor(CONFIG, {**env, **extra}), formato=TEXTO)

    assert [t.claude for t in usados] == [[os.path.abspath(sys.executable)]] * 2
    assert [t.raiz for t in usados] == [ponte_claude.raiz_padrao(), Path(tmp_path)]


def test_the_bridge_choice_reaches_the_bridge_with_the_token(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})
    ponte = Ponte(CLAUDE, roteiro.raiz, "segredo", limite=1, prazo=30.0)
    servidor = ServidorDaPonte("127.0.0.1", 0, ponte)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    env = {"LLM_PROVEDOR": "ponte", "LLM_PONTE_URL": f" {servidor.url} "}
    try:
        answer, _ = ask(
            build_provedor(CONFIG, {**env, "LLM_PONTE_TOKEN": " segredo "}), formato=TEXTO
        )
    finally:
        servidor.shutdown()
        servidor.server_close()

    assert answer == "ok"


@pytest.mark.parametrize(
    ("env", "esperado"),
    [
        ({}, "not_configured"),
        ({"LLM_API_KEY": "k"}, "configured"),
        ({"LLM_PROVEDOR": "openai", "LLM_API_KEY": "k"}, "not_configured"),
        ({**GATEWAY, "LLM_PROVEDOR": "openai"}, "configured"),
        ({"LLM_PROVEDOR": "local"}, "configured"),
        ({"LLM_PROVEDOR": "ponte", "LLM_API_KEY": "k"}, "not_configured"),
        ({**PONTE, "LLM_PROVEDOR": "ponte"}, "configured"),
        ({**GATEWAY, "LLM_PROVEDOR": "gemini"}, "not_configured"),
    ],
)
def test_health_looks_at_the_variables_of_the_chosen_provider(env, esperado):
    settings = worker_settings("postgresql://u@h/b")

    assert integrations(settings, env, CONFIG).llm == esperado
