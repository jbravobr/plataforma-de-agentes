import json
import logging

from plataforma.logs import JsonFormatter, bound, configure_logging


def record(message: str, exc_info=None, **extra) -> logging.LogRecord:
    entry = logging.LogRecord("plataforma.x", logging.INFO, __file__, 1, message, (), exc_info)
    entry.__dict__.update(extra)
    return entry


def test_log_line_is_json_with_bound_context_and_extras():
    with bound(request_id="r1", run_id="run-1"):
        line = JsonFormatter().format(record("nó concluído", node="evaluate", duration_ms=12))

    payload = json.loads(line)
    assert line.isascii()
    assert payload["msg"] == "nó concluído"
    assert (payload["request_id"], payload["run_id"]) == ("r1", "run-1")
    assert (payload["node"], payload["duration_ms"]) == ("evaluate", 12)
    assert "run_id" not in json.loads(JsonFormatter().format(record("fora")))


def test_exception_logs_type_and_stack_but_never_the_message():
    issue_text = "".join(["descrição ", "secreta"])
    try:
        raise ValueError(issue_text)
    except ValueError as exc:
        line = JsonFormatter().format(
            record("falhou", exc_info=(type(exc), exc, exc.__traceback__))
        )

    payload = json.loads(line)
    assert payload["error"] == "ValueError"
    assert "test_logs.py" in payload["stack"]
    assert "secreta" not in line


def test_the_http_clients_do_not_log_the_request_line_with_its_credential():
    raiz = logging.getLogger()
    antes = (raiz.handlers[:], raiz.level)
    nomes = ("httpx", "httpx2", "httpcore")
    niveis = {nome: logging.getLogger(nome).level for nome in nomes}
    try:
        configure_logging("INFO")

        assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
        assert not logging.getLogger("httpx2").isEnabledFor(logging.INFO)
        assert logging.getLogger("httpx").isEnabledFor(logging.WARNING)
        assert logging.getLogger("plataforma").isEnabledFor(logging.INFO)
    finally:
        raiz.handlers[:], nivel = antes
        raiz.setLevel(nivel)
        for nome, valor in niveis.items():
            logging.getLogger(nome).setLevel(valor)
