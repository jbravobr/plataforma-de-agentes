import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import anthropic
import httpx2
import pytest

from plataforma.logs import JsonFormatter
from plataforma.runs.worker import Worker
from plataforma.workflows import run as workflow_run
from plataforma.workflows.definition import Step


class _OneRunQueue:
    def __init__(self):
        run = SimpleNamespace(
            id="run-1", thread_id="t-1", job=SimpleNamespace(kind="agent"), usage=None
        )
        self._claim = SimpleNamespace(run=run, attempt=1)

    def reap_expired(self):
        return []

    def claim(self):
        return self._claim

    def finish(self, claim, outcome):
        self.outcome = outcome
        return True


def failure_line(caplog, transport=None, base_url="https://u:senha@gateway.interno:8443", key="k"):
    with httpx2.Client(transport=transport, trust_env=False) as http_client:
        client = anthropic.Anthropic(
            base_url=base_url, api_key=key, max_retries=0, http_client=http_client
        )

        def handler(claim):
            client.messages.create(
                model="m", max_tokens=1, messages=[{"role": "user", "content": "texto da issue"}]
            )

        queue = _OneRunQueue()
        with caplog.at_level("INFO"):
            Worker(queue, {"agent": handler}, heartbeat_every=60).run_once()
    assert queue.outcome.error_code == "llm_error"
    record = next(r for r in caplog.records if r.getMessage() == "execução falhou")
    return json.loads(JsonFormatter().format(record))


def raising(error):
    def respond(request):
        raise error

    return httpx2.MockTransport(respond)


@pytest.mark.parametrize(
    ("error", "cause"),
    [
        (
            httpx2.ConnectError("[Errno 11001] getaddrinfo failed"),
            "ConnectError: [Errno 11001] getaddrinfo failed",
        ),
        (
            httpx2.ProxyError("407 Proxy Authentication Required"),
            "ProxyError: 407 Proxy Authentication Required",
        ),
        (httpx2.ReadTimeout("timed out"), "ReadTimeout"),
        (ValueError("texto da issue"), "ValueError"),
    ],
)
def test_connection_failure_logs_its_cause_and_target(caplog, error, cause):
    line = failure_line(caplog, raising(error))

    assert line["cause"] == cause
    assert line["target"] == "https://gateway.interno:8443"


def test_base_url_without_scheme_shows_in_the_cause(caplog):
    line = failure_line(caplog, base_url="gateway.interno")

    assert line["cause"].startswith("UnsupportedProtocol: Request URL is missing")


def test_malformed_key_never_reaches_the_log(caplog):
    server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        line = failure_line(caplog, base_url=base_url, key="sk-segredo\nresto")
    finally:
        server.shutdown()
        server.server_close()

    assert line["cause"] == "LocalProtocolError"
    assert "sk-segredo" not in json.dumps(line)


def test_a_failed_workflow_step_logs_the_cause(caplog, monkeypatch):
    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://gateway.interno"))
    error.__cause__ = httpx2.ConnectError("[Errno 11001] getaddrinfo failed")

    def stream(payload, **kwargs):
        raise error

    monkeypatch.setattr(
        workflow_run, "build_agent_graph", lambda *args: SimpleNamespace(stream=stream)
    )
    agent = SimpleNamespace(id="definition_of_ready", flow="evaluation")
    monkeypatch.setattr(workflow_run, "agent_options", lambda *args: {})
    monkeypatch.setattr(workflow_run, "agent_input", lambda *args: {})
    child = SimpleNamespace(id=uuid4(), status="running", usage=None)
    context = MagicMock()
    context.agents.get.return_value = agent
    context.queue.start_step.return_value = child
    context.job.issue_key = "PSR-1"
    context.job.options = {}

    step = workflow_run.StepNode(Step(id="dor", agent=agent.id), context)
    with caplog.at_level("INFO"):
        step({})

    record = next(r for r in caplog.records if r.getMessage() == "execução falhou")
    line = json.loads(JsonFormatter().format(record))
    assert line["cause"] == "ConnectError: [Errno 11001] getaddrinfo failed"
    assert line["target"] == "https://gateway.interno"


def test_http_error_has_no_connection_cause(caplog):
    line = failure_line(caplog, httpx2.MockTransport(lambda request: httpx2.Response(400)))

    assert line["error"] == "BadRequestError"
    assert "cause" not in line
