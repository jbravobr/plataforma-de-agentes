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
SYSTEM_FONT = "arial, sans-serif"
C4_FONT_KEYS = (
    "person", "external_person", "system", "external_system", "system_db", "external_system_db",
    "system_queue", "external_system_queue", "container", "external_container", "container_db",
    "external_container_db", "container_queue", "external_container_queue", "boundary", "message",
)  # fmt: skip
MERMAID_CONFIG = {
    "theme": "default",
    "look": "classic",
    "handDrawnSeed": 1,
    "fontFamily": SYSTEM_FONT,
    "themeVariables": {"fontFamily": SYSTEM_FONT},
    "c4": {f"{key}FontFamily": SYSTEM_FONT for key in C4_FONT_KEYS},
}
"""Com a fonte padrão o mermaid 12 embute Recursive (ou Open Sans no C4) em base64, 200 a
400 KB por SVG; com fonte de sistema, 35 a 150 KB nos seis exemplos. A semente fixa os
traços que o mermaid sorteia: mesmo Mermaid, mesmo SVG."""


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
        source, target = work / "in.mmd", work / "out.svg"
        puppeteer, config = work / "puppeteer.json", work / "mermaid.json"
        source.write_text(mermaid, encoding="utf-8")
        puppeteer.write_text(json.dumps({"executablePath": browser}), encoding="utf-8")
        config.write_text(json.dumps(MERMAID_CONFIG), encoding="utf-8")
        args = [*command, "-q", "-i", str(source), "-o", str(target)]
        args += ["-p", str(puppeteer), "-c", str(config)]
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
