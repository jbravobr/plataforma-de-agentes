import ast
import functools
import getpass
import json
import re
import sys
import time
from pathlib import Path

import pytest
from test_llm_evaluator import VALID

from plataforma.config import ConfigError
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import ModelOutput, OutputError, parse_json, repair_message
from plataforma.modelo import ponte_claude
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.headless import Headless
from plataforma.modelo.medidor import cobrar, medir
from plataforma.modelo.ponte_claude import (
    Erro,
    Pedido,
    Progresso,
    Resultado,
    executar,
    montar,
    raiz_padrao,
)
from plataforma.modelo.provedor import TEXTO, ErroDoProvedor, Refused, formato_json

FALSO = Path(__file__).with_name("claude_falso.py")
CLAUDE = [sys.executable, str(FALSO)]
MODELOS = {"avaliacao-padrao": "opus"}
INIT = {"type": "system", "subtype": "init", "mcp_servers": []}


def result(
    structured=None, texto=None, stop="tool_use", is_error=False, subtype="success", status=None
):
    return {
        "type": "result",
        "subtype": subtype,
        "is_error": is_error,
        "stop_reason": stop,
        "result": texto,
        "structured_output": structured,
        "total_cost_usd": 0.0125,
        "api_error_status": status,
        "usage": {
            "input_tokens": 2,
            "cache_creation_input_tokens": 1700,
            "cache_read_input_tokens": 300,
            "output_tokens": 159,
        },
    }


class Roteiro:
    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.raiz = pasta / "raiz"

    def passos(self, *passos):
        (self.pasta / "roteiro.json").write_text(json.dumps(list(passos)), encoding="utf-8")

    def chamadas(self):
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(self.pasta.glob("chamada-*.json"))
        ]

    def provedor(self, env=None):
        transporte = functools.partial(executar, CLAUDE, self.raiz)
        return Headless(transporte, MODELOS, env or {})


@pytest.fixture
def roteiro(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_FALSO", str(tmp_path))
    return Roteiro(tmp_path)


def ask(provedor, formato=None, message="Avalie o card.", effort="medium"):
    formato = formato or formato_json(ModelOutput)
    return provedor.responder_json(
        "Você é avaliador.", message, formato, "avaliacao-padrao", effort
    )


def test_structured_output_becomes_the_answer_with_cost_and_all_input_tokens(roteiro):
    roteiro.passos({"linhas": [INIT, result(structured=json.loads(VALID))]})

    answer, usage = ask(roteiro.provedor())

    assert isinstance(answer, ModelOutput)
    assert usage == Usage(input_tokens=2002, output_tokens=159, cost_usd=0.0125)


def test_the_command_is_fixed_and_carries_model_effort_and_strict_schema(roteiro):
    roteiro.passos({"linhas": [result(structured=json.loads(VALID))]})

    ask(roteiro.provedor(), message="Avalie o card ação.")

    chamada = roteiro.chamadas()[0]
    pasta = Path(chamada["cwd"])
    assert chamada["argv"] == [
        *ponte_claude.FIXAS,
        "--system-prompt-file",
        str(pasta / "sistema.txt"),
        "--model",
        "opus",
        "--effort",
        "medium",
        "--json-schema",
        json.dumps(esquema_estrito(ModelOutput), ensure_ascii=False),
    ]
    assert chamada["arquivos"] == {"sistema.txt": "Você é avaliador."}
    assert chamada["stdin"] == "Avalie o card ação."
    assert ponte_claude.FIXAS == (
        "-p",
        "--verbose",
        "--output-format",
        "stream-json",
        "--tools",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--setting-sources",
        "",
        "--settings",
        '{"disableAllHooks":true}',
        "--disable-slash-commands",
    )


def test_the_call_folder_lives_under_the_root_and_is_removed_afterwards(roteiro):
    roteiro.passos({"linhas": [result(structured=json.loads(VALID))]})

    ask(roteiro.provedor())

    pasta = Path(roteiro.chamadas()[0]["cwd"])
    assert pasta.parent == roteiro.raiz
    assert not pasta.exists()


def test_text_mode_sends_no_schema_and_reads_the_result_text(roteiro):
    roteiro.passos({"linhas": [result(texto="ok", stop="end_turn")]})

    answer, _ = ask(roteiro.provedor(), formato=TEXTO, effort=None)

    assert answer == "ok"
    argv = roteiro.chamadas()[0]["argv"]
    assert "--json-schema" not in argv
    assert "--effort" not in argv


def test_llm_model_wins_over_the_alias_table(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})

    ask(roteiro.provedor({"LLM_MODEL": "claude-haiku-5-5"}), formato=TEXTO)

    argv = roteiro.chamadas()[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-haiku-5-5"


def test_an_alias_outside_the_table_is_a_config_error(roteiro):
    with pytest.raises(ConfigError, match="'outro'"):
        roteiro.provedor().model("outro")


def test_a_result_with_nonzero_exit_code_still_counts(roteiro):
    roteiro.passos({"linhas": [result(structured=json.loads(VALID))], "codigo": 1})

    answer, _ = ask(roteiro.provedor())

    assert isinstance(answer, ModelOutput)


def test_an_exit_without_result_is_a_provider_error_with_stderr(roteiro):
    roteiro.passos(
        {"linhas": [INIT], "stderr": 'strict mode: unknown keyword: "discriminator"', "codigo": 1}
    )

    with pytest.raises(ErroDoProvedor, match="código 1 sem result: strict mode: unknown keyword"):
        ask(roteiro.provedor())


def test_a_refusal_stop_reason_is_a_refusal(roteiro):
    roteiro.passos({"linhas": [result(texto="Não posso ajudar.", stop="refusal")]})

    answer, usage = ask(roteiro.provedor())

    assert isinstance(answer, Refused)
    assert usage.cost_usd == 0.0125


def test_an_error_result_is_a_provider_error_and_its_usage_reaches_the_meter(roteiro):
    roteiro.passos(
        {"linhas": [result(is_error=True, subtype="error_during_execution")], "codigo": 1}
    )

    with medir(None) as medidor, pytest.raises(ErroDoProvedor, match="error_during_execution"):
        cobrar("avaliacao-padrao")
        ask(roteiro.provedor())

    assert medidor.gasto()["usage"].cost_usd == 0.0125


def test_a_result_out_of_shape_is_a_provider_error(roteiro):
    roteiro.passos({"linhas": [{"type": "result", "subtype": "success"}]})

    with pytest.raises(ErroDoProvedor, match="formato esperado"):
        ask(roteiro.provedor())


def test_the_repair_is_a_new_call_with_original_message_previous_answer_and_repair(roteiro):
    roteiro.passos(
        {"linhas": [result(structured={"findings": "nada"})]},
        {"linhas": [result(structured=json.loads(VALID))]},
    )

    answer, usage = ask(roteiro.provedor())

    assert isinstance(answer, ModelOutput)
    assert usage.cost_usd == 0.025
    primeira, segunda = roteiro.chamadas()
    assert primeira["cwd"] != segunda["cwd"]
    with pytest.raises(OutputError) as erro:
        parse_json('{"findings": "nada"}', ModelOutput)
    assert segunda["stdin"] == (
        'Mensagem original:\nAvalie o card.\n\nSua resposta anterior:\n{"findings": "nada"}\n\n'
        + repair_message(erro.value)
    )


def test_a_second_bad_answer_is_an_output_error(roteiro):
    ruim = {"linhas": [result(structured={"findings": "nada"})]}
    roteiro.passos(ruim, ruim)

    answer, _ = ask(roteiro.provedor())

    assert isinstance(answer, OutputError)


def test_lines_that_are_not_json_objects_are_skipped(roteiro):
    roteiro.passos({"linhas": ["aviso solto", "[1, 2]", result(texto="ok")]})

    answer, _ = ask(roteiro.provedor(), formato=TEXTO)

    assert answer == "ok"


def test_progress_events_come_before_the_result(roteiro, tmp_path):
    roteiro.passos({"linhas": [INIT, {"type": "assistant"}, result(texto="ok")], "codigo": 1})

    eventos = list(executar(CLAUDE, roteiro.raiz, Pedido("s", "m", "opus")))

    assert [type(e).__name__ for e in eventos] == ["Progresso", "Progresso", "Resultado"]
    assert eventos[-1].codigo == 1


def test_montar_is_the_only_place_that_builds_the_command(tmp_path):
    chamada = montar(["claude"], tmp_path, Pedido("sistema", "m", "opus"))

    assert chamada.argv[0] == "claude"
    assert chamada.arquivos == {"sistema.txt": "sistema"}


@pytest.mark.parametrize(
    ("plataforma", "esperada"),
    [
        ("win32", Path("D:/Dados/plataforma/chamadas")),
        ("linux", Path("/tmp/plataforma-chamadas")),
    ],
)
def test_the_default_root_is_outside_the_user_profile(monkeypatch, plataforma, esperada):
    monkeypatch.setattr(ponte_claude.sys, "platform", plataforma)
    monkeypatch.setenv("PROGRAMDATA", "D:/Dados")

    raiz = raiz_padrao()

    assert raiz == esperada
    assert getpass.getuser().lower() not in str(raiz).lower()


def test_the_bridge_module_imports_only_the_standard_library():
    arvore = ast.parse(Path(ponte_claude.__file__).read_text(encoding="utf-8"))
    nomes = {
        alias.name.split(".")[0]
        for no in ast.walk(arvore)
        if isinstance(no, ast.Import)
        for alias in no.names
    } | {
        no.module.split(".")[0]
        for no in ast.walk(arvore)
        if isinstance(no, ast.ImportFrom) and no.module
    }

    assert nomes <= sys.stdlib_module_names


def test_message_and_system_prompt_keep_their_line_breaks(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})

    roteiro.provedor().responder_json("linha 1\nlinha 2", "a\nb", TEXTO, "avaliacao-padrao", None)

    chamada = roteiro.chamadas()[0]
    assert chamada["stdin"] == "a\nb"
    assert chamada["arquivos"] == {"sistema.txt": "linha 1\nlinha 2"}


REAL_404 = (
    "There's an issue with the selected model (modelo-que-nao-existe). It may not exist "
    "or you may not have access to it. Run --model to pick a different model."
)


def test_an_api_error_keeps_the_reason_and_status_the_claude_gave(roteiro):
    roteiro.passos(
        {"linhas": [result(is_error=True, texto=REAL_404, stop=None, status=404)], "codigo": 1}
    )

    with pytest.raises(ErroDoProvedor) as erro:
        ask(roteiro.provedor(), formato=TEXTO)

    assert str(erro.value) == f"o claude terminou com erro (success, status 404): {REAL_404}"


def test_a_claude_that_does_not_start_is_a_provider_error(tmp_path):
    transporte = functools.partial(executar, [str(tmp_path / "nao-existe.exe")], tmp_path / "raiz")

    with pytest.raises(ErroDoProvedor) as erro:
        ask(Headless(transporte, MODELOS, {}), formato=TEXTO)

    motivo = re.fullmatch(r"o claude não iniciou: FileNotFoundError: (.+)", str(erro.value))
    assert motivo and motivo[1] != "None"
    assert tmp_path.name not in str(erro.value)
    assert list((tmp_path / "raiz").iterdir()) == []


def test_a_claude_that_does_not_start_ends_the_events_after_the_error(tmp_path):
    claude = [str(tmp_path / "nao-existe.exe")]

    eventos = list(executar(claude, tmp_path / "raiz", Pedido("s", "m", "opus")))

    assert [type(e) for e in eventos] == [Erro]


def test_a_root_that_cannot_be_created_is_a_provider_error_without_the_path(tmp_path):
    (tmp_path / "arquivo").write_text("x", encoding="utf-8")
    transporte = functools.partial(executar, CLAUDE, tmp_path / "arquivo" / "raiz")

    with pytest.raises(ErroDoProvedor) as erro:
        ask(Headless(transporte, MODELOS, {}), formato=TEXTO)

    assert re.match(r"a pasta da chamada não foi criada: \w+Error: (?!None)", str(erro.value))
    assert tmp_path.name not in str(erro.value)


def test_an_error_without_status_or_reason_shows_neither(roteiro):
    roteiro.passos(
        {"linhas": [result(is_error=True, subtype="error_during_execution")], "codigo": 1}
    )

    with pytest.raises(ErroDoProvedor) as erro:
        ask(roteiro.provedor(), formato=TEXTO)

    assert str(erro.value) == "o claude terminou com erro (error_during_execution)"


def test_the_error_keeps_only_the_first_500_characters_of_the_reason(roteiro):
    roteiro.passos(
        {"linhas": [result(is_error=True, texto="a" * 500 + "b" * 500, status=404)], "codigo": 1}
    )

    with pytest.raises(ErroDoProvedor) as erro:
        ask(roteiro.provedor(), formato=TEXTO)

    assert str(erro.value) == "o claude terminou com erro (success, status 404): " + "a" * 500


def test_utf8_on_stdout_reaches_the_answer_intact(roteiro, monkeypatch):
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    cru = json.dumps(result(texto="avaliação concluída", stop="end_turn"), ensure_ascii=False)
    roteiro.passos({"linhas": [cru]})

    answer, _ = ask(roteiro.provedor(), formato=TEXTO)

    assert answer == "avaliação concluída"


@pytest.mark.parametrize(
    ("codificacao", "esperado"),
    [("utf-8", "configuração inválida"), ("latin-1", "configura\ufffd\ufffdo inv\ufffdlida")],
)
def test_stderr_is_read_as_utf8_and_tolerates_invalid_bytes(
    roteiro, monkeypatch, codificacao, esperado
):
    monkeypatch.setenv("PYTHONIOENCODING", codificacao)
    roteiro.passos({"linhas": [], "stderr": "configuração inválida", "codigo": 1})

    (erro,) = list(executar(CLAUDE, roteiro.raiz, Pedido("s", "m", "opus")))

    assert erro == Erro(f"o claude saiu com código 1 sem result: {esperado}")


def test_structured_output_wins_over_the_result_text(roteiro):
    roteiro.passos({"linhas": [result(structured=json.loads(VALID), texto="Pronto, avaliei.")]})

    answer, _ = ask(roteiro.provedor())

    assert isinstance(answer, ModelOutput)


def test_text_mode_with_null_result_is_empty_text(roteiro):
    roteiro.passos({"linhas": [result(texto=None, stop="end_turn")]})

    answer, _ = ask(roteiro.provedor(), formato=TEXTO)

    assert answer == ""


def test_a_blank_llm_model_falls_back_to_the_alias_table(roteiro):
    assert roteiro.provedor({"LLM_MODEL": "  "}).model("avaliacao-padrao") == "opus"
    assert roteiro.provedor({"LLM_MODEL": " haiku "}).model("avaliacao-padrao") == "haiku"


def test_a_transport_without_result_or_error_is_a_provider_error():
    provedor = Headless(lambda pedido: iter([Progresso({"type": "system"})]), MODELOS, {})

    with pytest.raises(ErroDoProvedor, match="sem result nem erro"):
        ask(provedor, formato=TEXTO)


def test_the_root_is_created_with_its_parents(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})
    raiz = roteiro.pasta / "plataforma" / "chamadas"

    eventos = list(executar(CLAUDE, raiz, Pedido("s", "m", "opus")))

    assert isinstance(eventos[-1], Resultado)


def test_closing_the_events_kills_the_claude_and_removes_the_folder(roteiro):
    roteiro.passos({"linhas": [INIT], "dorme": 20})
    eventos = executar(CLAUDE, roteiro.raiz, Pedido("s", "m", "opus"))
    assert isinstance(next(eventos), Progresso)

    inicio = time.monotonic()
    eventos.close()

    assert time.monotonic() - inicio < 5
    assert list(roteiro.raiz.iterdir()) == []


def test_the_error_keeps_the_tail_of_a_long_stderr(roteiro):
    roteiro.passos({"linhas": [], "stderr": "INICIO" + "x" * 3000 + "FIM", "codigo": 1})

    (erro,) = list(executar(CLAUDE, roteiro.raiz, Pedido("s", "m", "opus")))

    assert isinstance(erro, Erro)
    assert erro.texto.endswith("FIM")
    assert "INICIO" not in erro.texto


def test_invalid_utf8_on_stdout_does_not_break_the_reading(roteiro):
    roteiro.passos({"bytes_invalidos": True, "linhas": [result(texto="ok")]})

    eventos = list(executar(CLAUDE, roteiro.raiz, Pedido("s", "m", "opus")))

    assert [type(e).__name__ for e in eventos] == ["Progresso", "Resultado"]


def test_a_claude_that_exits_without_reading_stdin_is_an_error_with_stderr(roteiro):
    roteiro.passos({"nao_le_stdin": True, "stderr": "schema recusado antes de ler o stdin"})

    (erro,) = list(executar(CLAUDE, roteiro.raiz, Pedido("s", "m" * 2_000_000, "opus")))

    assert isinstance(erro, Erro)
    assert "schema recusado antes de ler o stdin" in erro.texto
