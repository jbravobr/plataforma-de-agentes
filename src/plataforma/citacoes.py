"""A conferência das citações: um trecho só vale se está escrito na fonte que ele diz citar.

Uma citação é Citacao{onde, trecho}. `onde` é a chave da fonte nos textos conhecidos: card,
direcionamento, um mandate (MAN-07), o id de uma página do Confluence, a chave de um card ou o
código de um registro (P1). O trecho é contíguo: com reticências no meio, ele juntaria partes que
a fonte não põe juntas. O texto riscado na fonte foi retirado por quem escreveu e não sustenta
nada."""

import re
import unicodedata
from collections.abc import Mapping
from typing import Annotated

from pydantic import Field

from plataforma.textos import Formato, linha

MENOR_TRECHO = 6
RISCADO = re.compile(r"\[riscado: [^\]]*\]")
ASPAS = str.maketrans(dict.fromkeys("“”„«»\"'‘’`´", "'") | dict.fromkeys("–—‑−", "-"))
MARCAS = re.compile(r"[|*#]|^\s*-\s", re.MULTILINE)


class Citacao(Formato):
    onde: Annotated[str, linha(60)] = Field(
        description="De onde é o trecho: card, direcionamento, o código do mandate (MAN-07), o id "
        "da página do Confluence (70201), a chave do card ou o código do item (P1)."
    )
    trecho: Annotated[str, linha(600)] = Field(
        description="O trecho copiado da fonte, palavra por palavra e contínuo, sem reticências."
    )


def normal(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto).translate(ASPAS)
    return " ".join(MARCAS.sub(" ", texto).casefold().split())


def confere(trecho: str, texto: str) -> bool:
    procurado = normal(trecho).strip(" '.,;:")
    return len(procurado) >= MENOR_TRECHO and procurado in normal(RISCADO.sub(" ", texto))


def problema(citacao: Citacao, textos: Mapping[str, str]) -> str | None:
    """Por que a citação não vale, ou None quando ela confere."""
    texto = textos.get(citacao.onde)
    if texto is None:
        return f"“{citacao.onde}” não é uma fonte lida aqui. Fontes: {', '.join(textos)}."
    if not confere(citacao.trecho, texto):
        return (
            f"o trecho “{citacao.trecho[:120]}” não está em {citacao.onde}. Copie o trecho "
            "palavra por palavra, contínuo, com ao menos algumas palavras."
        )
    return None
