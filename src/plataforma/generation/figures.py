"""Figuras do artefato: cada diagrama vira anexos (`.mmd`, `.drawio` e, quando o mermaid-cli
renderiza, `.svg`) e um trecho da página que mostra o SVG ou, sem ele, o código Mermaid."""

import logging
from collections.abc import Mapping
from types import MappingProxyType

from plataforma.confluence.storage import attached_image, code_block, paragraphs
from plataforma.diagrams.drawio import to_drawio
from plataforma.diagrams.mermaid import to_mermaid
from plataforma.diagrams.model import DiagramModel
from plataforma.diagrams.svg import render_svg

log = logging.getLogger(__name__)

Svgs = Mapping[str, str]
"""O SVG de cada figura que renderizou, pelo nome da figura."""
NO_SVGS: Svgs = MappingProxyType({})
MAX_SVG_BYTES = 500_000
"""Acima disto a figura vai sem imagem (código Mermaid na página). Com a fonte de sistema os
seis exemplos dão 35 a 150 KB; seis diagramas no limite somam 3 MB de anexos."""
MEDIA_TYPES = {
    "mmd": "text/plain",
    "drawio": "application/vnd.jgraph.mxfile",
    "svg": "image/svg+xml",
}


def figure_files(name: str, model: DiagramModel, svg: str | None) -> dict[str, str]:
    """Nome do anexo -> conteúdo: Mermaid e draw.io sempre; o SVG quando existe."""
    files = {f"{name}.mmd": to_mermaid(model), f"{name}.drawio": to_drawio(model)}
    if svg:
        files[f"{name}.svg"] = svg
    return files


def media_type(filename: str) -> str:
    return MEDIA_TYPES[filename.rsplit(".", 1)[1]]


def figure_body(name: str, model: DiagramModel, svg: str | None) -> str:
    """A imagem do SVG anexado ou, sem ele, o Mermaid num bloco de código; depois, os anexos
    para editar."""
    if svg:
        shown = attached_image(f"{name}.svg", model.title)
    else:
        shown = code_block(to_mermaid(model), "text")
    return shown + paragraphs(
        f"Anexos: {name}.mmd (Mermaid) e {name}.drawio (abre no draw.io para editar)."
    )


def render_figures(figures: Mapping[str, DiagramModel], *, local: bool = False) -> dict[str, str]:
    """Renderiza cada figura com o mermaid-cli, uma por vez (cada chamada sobe um Chrome).
    A que falha ou passa de MAX_SVG_BYTES fica fora e a página mostra o código dela."""
    svgs: dict[str, str] = {}
    for name, model in figures.items():
        svg = render_svg(to_mermaid(model), local=local)
        if svg is None:
            continue
        if len(svg) > MAX_SVG_BYTES:
            log.warning("SVG de %s com %d bytes passa do limite; vai o código", name, len(svg))
            continue
        svgs[name] = svg.decode("utf-8")
    return svgs
