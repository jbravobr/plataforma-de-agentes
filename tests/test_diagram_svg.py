import json
import logging
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.mermaid import to_mermaid
from plataforma.diagrams.svg import (
    MERMAID_CLI,
    MERMAID_CONFIG,
    find_browser,
    mermaid_cli,
    render_svg,
)

AVAILABLE = mermaid_cli() is not None and find_browser() is not None
needs_mmdc = pytest.mark.skipif(
    not AVAILABLE, reason="mermaid-cli (mmdc ou npx) ou navegador Chrome/Chromium indisponível"
)
FLOW = "flowchart LR\n  a --> b"
SECRETS = {
    "ANTHROPIC_API_KEY": "sk-ant-teste-mermaid",
    "DATABASE_URL": "postgresql://plataforma:senha-teste@db/plataforma",
    "PLATAFORMA_SECRET_KEY": "chave-fernet-teste-mermaid",
    "GITHUB_TOKEN": "ghp_teste_mermaid",
    "ATLASSIAN_CLIENT_SECRET": "segredo-atlassian-teste-mermaid",
    "JIRA_API_TOKEN": "token-jira-teste-mermaid",
    "PLATAFORMA_METRICS_TOKEN": "token-metricas-teste-mermaid",
}
ALLOWED_ENV = {"PATH", "HOME", "SYSTEMROOT", "TEMP", "TMP", "LOCALAPPDATA"}
"""O que o mermaid-cli e o Chrome recebem do ambiente, além das PUPPETEER_*."""


class Spawned:
    """O subprocess.run falso: guarda os argumentos, o ambiente e a config do puppeteer que o
    render_svg gravou, e escreve um SVG no destino."""

    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, args, **kwargs):
        puppeteer = json.loads(Path(args[args.index("-p") + 1]).read_text("utf-8"))
        self.calls.append({"args": args, "env": kwargs["env"], "puppeteer": puppeteer})
        Path(args[args.index("-o") + 1]).write_text("<svg/>", "utf-8")
        return subprocess.CompletedProcess(args, 0, b"", b"")


@pytest.fixture
def spawned(monkeypatch):
    fake = Spawned()
    monkeypatch.setattr("plataforma.diagrams.svg.subprocess.run", fake)
    return fake


@needs_mmdc
@pytest.mark.parametrize("kind", list(EXAMPLES))
def test_mermaid_of_each_example_renders_to_svg(kind):
    svg = render_svg(to_mermaid(EXAMPLES[kind]), timeout=120)

    assert svg is not None
    assert b"<svg" in svg[:2000]
    assert EXAMPLES[kind].title.split(" ")[0].encode() in svg


@needs_mmdc
def test_broken_mermaid_returns_none_and_logs(caplog):
    with caplog.at_level(logging.WARNING):
        assert render_svg("flowchart LR\n  a -->", timeout=120) is None

    assert "SVG não gerado" in caplog.text


def test_missing_cli_returns_none_and_logs(caplog, monkeypatch):
    monkeypatch.setattr("plataforma.diagrams.svg.shutil.which", lambda name: None)

    with caplog.at_level(logging.WARNING):
        assert render_svg("flowchart LR\n  a --> b") is None

    assert "sem mmdc nem npx" in caplog.text


def test_command_that_cannot_start_returns_none(caplog, tmp_path):
    with caplog.at_level(logging.WARNING):
        result = render_svg(
            "flowchart LR\n  a --> b",
            command=[str(tmp_path / "nao-existe")],
            browser=str(tmp_path / "chrome"),
        )

    assert result is None
    assert "mermaid-cli falhou" in caplog.text


@needs_mmdc
@pytest.mark.parametrize("kind", ["c4_container", "workflow"])
def test_svg_uses_a_system_font_and_renders_the_same_every_time(kind):
    mermaid = to_mermaid(EXAMPLES[kind])

    first, second = render_svg(mermaid, timeout=120), render_svg(mermaid, timeout=120)

    assert first is not None and first == second
    assert b"@font-face" not in first
    assert len(first) < 200_000


@pytest.mark.xfail(strict=True, reason="M-d: o mermaid-cli recebe o ambiente inteiro do processo")
def test_the_mermaid_cli_gets_no_secret_from_the_environment(monkeypatch, spawned):
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PUPPETEER_CACHE_DIR", "/cache/puppeteer")

    render_svg(FLOW, command=["mmdc"], browser="chrome")

    [call] = spawned.calls
    names = {name.upper() for name in call["env"]}
    assert not names & SECRETS.keys()
    assert not set(call["env"].values()) & set(SECRETS.values())
    assert {name for name in names if not name.startswith("PUPPETEER_")} <= ALLOWED_ENV
    assert call["env"]["PUPPETEER_CACHE_DIR"] == "/cache/puppeteer"
    assert call["env"]["PUPPETEER_SKIP_DOWNLOAD"] == "true"


@pytest.mark.xfail(strict=True, reason="M-d: fora do local o mermaid-cli cai no npx -y")
def test_outside_local_only_an_installed_mmdc_renders(monkeypatch, spawned, caplog):
    installed = {"npx": "/usr/bin/npx"}
    monkeypatch.setattr("plataforma.diagrams.svg.shutil.which", installed.get)

    with caplog.at_level(logging.WARNING):
        assert render_svg(FLOW, browser="chrome") is None
    installed["mmdc"] = "/usr/bin/mmdc"
    render_svg(FLOW, browser="chrome")

    assert "instale o mmdc" in caplog.text
    [call] = spawned.calls
    assert call["args"][0] == "/usr/bin/mmdc"


@pytest.mark.xfail(strict=True, reason="M-d: render_svg ainda não recebe o flag local")
def test_in_local_npx_runs_the_pinned_mermaid_cli_when_there_is_no_mmdc(monkeypatch, spawned):
    monkeypatch.setattr("plataforma.diagrams.svg.shutil.which", {"npx": "/usr/bin/npx"}.get)

    render_svg(FLOW, browser="chrome", local=True)

    [call] = spawned.calls
    assert call["args"][:3] == ["/usr/bin/npx", "-y", MERMAID_CLI]


@pytest.mark.xfail(strict=True, reason="M-d: o Chrome do mermaid-cli acessa a rede")
def test_the_puppeteer_config_blocks_the_network(spawned):
    render_svg(FLOW, command=["mmdc"], browser="chrome")

    [call] = spawned.calls
    assert call["puppeteer"] == {
        "executablePath": "chrome",
        "args": ["--host-rules=MAP * ~NOTFOUND"],
    }


class Requests(BaseHTTPRequestHandler):
    seen: list[str]

    def do_GET(self):
        self.seen.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def listening():
    """Um servidor HTTP em 127.0.0.1 que anota o caminho de cada pedido."""
    handler = type("Seen", (Requests,), {"seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", handler.seen
    server.shutdown()
    server.server_close()


@needs_mmdc
@pytest.mark.xfail(strict=True, reason="M-d: o Chrome do mermaid-cli acessa a rede")
@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_the_css_of_the_svg_reaches_no_server(monkeypatch, listening, host):
    url, seen = listening
    url = url.replace("127.0.0.1", host)
    config = {**MERMAID_CONFIG, "themeCSS": f".node rect {{ fill: url({url}/fill.png); }}"}
    monkeypatch.setattr("plataforma.diagrams.svg.MERMAID_CONFIG", config)

    rendered = render_svg(FLOW, timeout=120)

    assert rendered is not None and b"/fill.png" in rendered
    assert seen == []
