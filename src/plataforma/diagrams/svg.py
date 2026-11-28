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
MERMAID_SECURE = (
    "secure", "securityLevel", "startOnLoad", "maxTextSize", "suppressErrorRendering", "maxEdges",
    "themeCSS", "themeVariables", "fontFamily", "altFontFamily",
)  # fmt: skip
"""O que a diretiva e o frontmatter do diagrama não mudam: o padrão do mermaid 12.4 e o tema,
por onde o texto poria CSS e fonte no SVG."""
MERMAID_CONFIG = {
    "theme": "default",
    "look": "classic",
    "handDrawnSeed": 1,
    "fontFamily": SYSTEM_FONT,
    "themeVariables": {"fontFamily": SYSTEM_FONT},
    "c4": {f"{key}FontFamily": SYSTEM_FONT for key in C4_FONT_KEYS},
    "secure": MERMAID_SECURE,
}
"""Com a fonte padrão o mermaid 12 embute Recursive (ou Open Sans no C4) em base64, 200 a
400 KB por SVG; com fonte de sistema, 35 a 150 KB nos seis exemplos. A semente fixa os
traços que o mermaid sorteia: mesmo Mermaid, mesmo SVG."""
SUBPROCESS_ENV = ("PATH", "HOME", "SystemRoot", "TEMP", "TMP", "LOCALAPPDATA")
"""Sem PATH o npx não acha o mmdc, e sem SystemRoot o Chrome do Windows não sobe. TEMP, TMP e
LOCALAPPDATA deixam o perfil do Chrome e o cache do npx na pasta do usuário."""
CHROME_ARGS = ("--host-rules=MAP * ~NOTFOUND",)
"""Todo nome e todo IP viram endereço inexistente: o CSS do SVG não busca nada na rede."""


def mermaid_cli(local: bool) -> list[str] | None:
    """O mmdc instalado. Sem ele, só com PLATAFORMA_ENV=local, o npx baixa o MERMAID_CLI."""
    if mmdc := shutil.which("mmdc"):
        return [mmdc]
    if local and (npx := shutil.which("npx")):
        return [npx, "-y", MERMAID_CLI]
    return None


def mermaid_env() -> dict[str, str]:
    """O ambiente do mermaid-cli: SUBPROCESS_ENV e as PUPPETEER_*, sem nenhum segredo."""
    env = {name: os.environ[name] for name in SUBPROCESS_ENV if name in os.environ}
    env |= {name: value for name, value in os.environ.items() if name.startswith("PUPPETEER_")}
    return env | {"PUPPETEER_SKIP_DOWNLOAD": "true"}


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
    local: bool = False,
    command: Sequence[str] | None = None,
    browser: str | None = None,
    timeout: float = 60.0,
) -> bytes | None:
    command = command or mermaid_cli(local)
    browser = browser or find_browser()
    if command is None or browser is None:
        missing = "ausente (sem mmdc nem npx)" if local else "ausente (instale o mmdc)"
        log.warning(
            "SVG não gerado: mermaid-cli %s, navegador %s",
            "ok" if command else missing,
            browser or "ausente",
        )
        return None
    with tempfile.TemporaryDirectory(prefix="mermaid-") as folder:
        work = Path(folder)
        source, target = work / "in.mmd", work / "out.svg"
        puppeteer, config = work / "puppeteer.json", work / "mermaid.json"
        source.write_text(mermaid, encoding="utf-8")
        launch = {"executablePath": browser, "args": CHROME_ARGS}
        puppeteer.write_text(json.dumps(launch), encoding="utf-8")
        config.write_text(json.dumps(MERMAID_CONFIG), encoding="utf-8")
        args = [*command, "-q", "-i", str(source), "-o", str(target)]
        args += ["-p", str(puppeteer), "-c", str(config)]
        started = time.monotonic()
        try:
            result = subprocess.run(args, capture_output=True, timeout=timeout, env=mermaid_env())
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
