"""Grava `.mmd`, `.drawio` e `.svg` de cada exemplo para revisão humana:

uv run python -m plataforma.diagrams docs/evidencias/fase-5_5/diagramas
"""

import sys
import time
from pathlib import Path

from plataforma.diagrams.drawio import to_drawio
from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.mermaid import to_mermaid
from plataforma.diagrams.svg import render_svg


def write_examples(folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    report: list[str] = []
    for kind, model in EXAMPLES.items():
        mermaid = to_mermaid(model)
        (folder / f"{kind}.mmd").write_text(mermaid, encoding="utf-8", newline="\n")
        (folder / f"{kind}.drawio").write_text(to_drawio(model), encoding="utf-8", newline="\n")
        started = time.monotonic()
        svg = render_svg(mermaid)
        elapsed = time.monotonic() - started
        if svg is None:
            report.append(f"{kind}: SVG falhou em {elapsed:.1f}s")
            continue
        (folder / f"{kind}.svg").write_bytes(svg)
        report.append(f"{kind}: SVG ok em {elapsed:.1f}s, {len(svg)} bytes")
    return report


if __name__ == "__main__":
    for line in write_examples(Path(sys.argv[1])):
        print(line)
