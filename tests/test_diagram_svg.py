import logging

import pytest

from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.mermaid import to_mermaid
from plataforma.diagrams.svg import find_browser, mermaid_cli, render_svg

AVAILABLE = mermaid_cli() is not None and find_browser() is not None
needs_mmdc = pytest.mark.skipif(
    not AVAILABLE, reason="mermaid-cli (mmdc ou npx) ou navegador Chrome/Chromium indisponível"
)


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
