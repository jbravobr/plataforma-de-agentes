import json
from functools import partial

import anthropic
import httpx2
import pytest
from typer.testing import CliRunner
from workers import ROOT

from plataforma.cli import app
from plataforma.cli import llm as cli_llm
from plataforma.config import load_platform_config

KEY = "sk-segredo-1234"
MODEL = "claude-haiku-5-5"
ENV = {
    "LLM_BASE_URL": "https://u:senha@gateway.interno:8443",
    "LLM_API_KEY": KEY,
    "LLM_MODEL": MODEL,
}


def answered(call, stop_reason="end_turn"):
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": "sem JSON"}],
        "stop_reason": stop_reason,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    return httpx2.Response(200, json=body)


def refused(status, message="detalhe do gateway"):
    body = {"error": {"type": "x", "message": message}}
    return lambda call: httpx2.Response(status, json=body)


def listed(*models):
    body = {"data": [{"id": model, "object": "model"} for model in models]}
    return lambda request: httpx2.Response(200, json=body)


def login_page(call):
    return httpx2.Response(200, html="<html>login</html>")


def openai_answer(call):
    return httpx2.Response(200, json={"object": "chat.completion", "choices": []})


LISTED = listed(MODEL)


def sent(calls):
    return [(c["model"], c.get("output_config")) for c in calls]


@pytest.fixture
def check(monkeypatch):
    def run(answer=answered, models=LISTED, **env):
        calls = []

        def gateway(request):
            if request.url.path == "/v1/models":
                return models(request)
            calls.append(json.loads(request.content))
            return answer(calls[-1])

        with httpx2.Client(transport=httpx2.MockTransport(gateway), trust_env=False) as http_client:
            fake = partial(anthropic.Anthropic, max_retries=0, http_client=http_client)
            monkeypatch.setattr(anthropic, "Anthropic", fake)
            result = CliRunner().invoke(app, ["llm", "check"], env=ENV | env)
        assert KEY not in result.output
        assert "senha" not in result.output
        return result, calls

    monkeypatch.chdir(ROOT)
    return run


def test_success_prints_the_target_and_the_model_and_sends_what_the_worker_sends(check):
    result, calls = check()

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "destino: https://gateway.interno:8443",
        f"modelo: {MODEL} (esforço medium)",
        f"{MODEL} (esforço medium): ok",
    ]
    [call] = calls
    assert call["model"] == MODEL
    assert call["max_tokens"] == 16000
    assert call["output_config"] == {"effort": "medium"}


def test_each_model_and_effort_the_app_uses_is_called_once(check, monkeypatch):
    config = load_platform_config(ROOT / "config" / "platform.toml")
    models = config.models.model_copy(update={"proposal": "proposta", "effort": "high"})
    builder = config.builder.model_copy(update={"model": "assistente"})
    changed = config.model_copy(update={"models": models, "builder": builder})
    monkeypatch.setattr(cli_llm, "load_platform_config", lambda: changed)

    result, calls = check(LLM_MODEL="")

    assert result.exit_code == 0, result.output
    assert sorted(sent(calls), key=str) == [
        ("assistente", {"effort": "high"}),
        ("avaliacao-padrao", {"effort": "high"}),
        ("avaliacao-padrao", {"effort": "medium"}),
        ("proposta", {"effort": "high"}),
    ]


def test_alias_the_gateway_lacks_shows_the_available_names_and_llm_model(check):
    message = "Invalid model name passed in model=avaliacao-padrao"

    result, calls = check(refused(400, message), listed(MODEL, "claude-sonnet-5"), LLM_MODEL="")

    assert result.exit_code == 2
    warning, error = result.stderr.splitlines()
    assert warning.startswith("aviso: avaliacao-padrao ")
    assert f"{MODEL}, claude-sonnet-5" in warning and "LLM_MODEL" in warning
    assert error.startswith("erro: avaliacao-padrao ")
    assert message in error and "LLM_MODEL" in error
    assert sent(calls) == [("avaliacao-padrao", {"effort": "medium"}), ("avaliacao-padrao", None)]


def test_model_outside_the_list_that_answers_is_only_a_warning(check):
    result, _ = check(models=listed("outro"))

    assert result.exit_code == 0
    assert f"aviso: {MODEL}" in result.stderr


def test_refused_effort_is_named_after_the_call_without_it_passes(check):
    def answer(call):
        return refused(400)(call) if "output_config" in call else answered(call)

    result, calls = check(answer)

    assert result.exit_code == 2
    assert "output_config.effort" in result.stderr
    assert sent(calls) == [(MODEL, {"effort": "medium"}), (MODEL, None)]


@pytest.mark.parametrize("status", [401, 403])
def test_refused_key_names_llm_api_key_without_the_body(check, status):
    denied = refused(status, "Received API Key = sk-...1234")

    result, _ = check(denied, denied)

    assert result.exit_code == 2
    assert "LLM_API_KEY" in result.stderr
    assert "1234" not in result.output and "Received" not in result.output


def test_400_that_repeats_the_key_is_printed_without_it(check):
    result, _ = check(refused(400, f"chave {KEY} sem acesso"))

    assert result.exit_code == 2
    assert "sem acesso" in result.stderr


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (refused(404), ["LLM_MODEL", "LLM_BASE_URL", "/v1"]),
        (refused(429), ["429"]),
        (login_page, ["LLM_BASE_URL"]),
        (openai_answer, ["LLM_BASE_URL"]),
    ],
)
def test_other_failures_say_what_to_check(check, answer, expected):
    result, _ = check(answer)

    assert result.exit_code == 2
    assert all(text in result.stderr for text in expected), result.stderr


def drop(request):
    raise httpx2.ConnectError("[Errno 10061] conexão recusada")


@pytest.mark.parametrize(
    ("answer", "models"), [(answered, drop), (drop, LISTED)], ids=["listagem", "chamada"]
)
def test_connection_failure_shows_its_cause_and_target(check, answer, models):
    result, calls = check(answer, models)

    assert result.exit_code == 2
    assert "ConnectError: [Errno 10061] conexão recusada" in result.stderr
    assert "https://gateway.interno:8443" in result.stderr
    assert "LLM_BASE_URL" in result.stderr
    assert len(calls) == (0 if models is drop else 1)


@pytest.mark.parametrize("models", [refused(500), login_page])
def test_failed_listing_is_only_a_warning(check, models):
    result, calls = check(models=models)

    assert result.exit_code == 0, result.output
    assert result.stderr.startswith("aviso: ")
    assert len(calls) == 1


def test_model_refusal_counts_as_an_answer(check):
    result, _ = check(partial(answered, stop_reason="refusal"))

    assert result.exit_code == 0, result.output
    assert f"{MODEL} (esforço medium): ok" in result.stdout
