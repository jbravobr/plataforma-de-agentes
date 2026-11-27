"""Mermaid em SVG pelo mermaid-cli (`mmdc`), num subprocesso com timeout.

Usa o `mmdc` do PATH ou, sem ele, `npx` com a versão fixada. O navegador vem de
`PUPPETEER_EXECUTABLE_PATH` ou do Chrome/Chromium/Edge instalado; o download do Chromium do
puppeteer fica desligado. Qualquer falha devolve None e registra o motivo: a página publicada
leva então só o código Mermaid e os anexos.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

log = logging.getLogger(__name__)

MERMAID_CLI = "@mermaid-js/mermaid-cli@12.2.0"
BROWSERS = ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge")
WINDOWS_BROWSERS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)


def mermaid_cli() -> list[str] | None:
    if mmdc := shutil.which("mmdc"):
        return [mmdc]
    if npx := shutil.which("npx"):
        return [npx, "-y", MERMAID_CLI]
    return None


def find_browser() -> str | None:
    if configured := os.environ.get("PUPPETEER_EXECUTABLE_PATH"):
        return configured
    for name in BROWSERS:
        if found := shutil.which(name):
            return found
    return next((path for path in WINDOWS_BROWSERS if Path(path).is_file()), None)


def render_svg(
    mermaid: str,
    *,
    command: Sequence[str] | None = None,
    browser: str | None = None,
    timeout: float = 60.0,
) -> bytes | None:
    command = command or mermaid_cli()
    browser = browser or find_browser()
    if command is None or browser is None:
        log.warning(
            "SVG não gerado: mermaid-cli %s, navegador %s",
            "ok" if command else "ausente (sem mmdc nem npx)",
            browser or "ausente",
        )
        return None
    with tempfile.TemporaryDirectory(prefix="mermaid-") as folder:
        work = Path(folder)
        source, target, config = work / "in.mmd", work / "out.svg", work / "puppeteer.json"
        source.write_text(mermaid, encoding="utf-8")
        config.write_text(json.dumps({"executablePath": browser}), encoding="utf-8")
        args = [*command, "-q", "-i", str(source), "-o", str(target), "-p", str(config)]
        env = os.environ | {"PUPPETEER_SKIP_DOWNLOAD": "true"}
        started = time.monotonic()
        try:
            result = subprocess.run(args, capture_output=True, timeout=timeout, env=env)
        except (OSError, subprocess.TimeoutExpired) as error:
            log.warning("SVG não gerado: mermaid-cli falhou (%s)", error)
            return None
        elapsed = time.monotonic() - started
        if result.returncode != 0 or not target.is_file():
            detail = result.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
            log.warning(
                "SVG não gerado: mermaid-cli saiu com %s em %.1fs: %s",
                result.returncode,
                elapsed,
                detail[0] if detail else "sem saída",
            )
            return None
        log.info("SVG gerado em %.1fs", elapsed)
        return target.read_bytes()
