"""Os limites escritos nas regras e o que acontece no valor exato de cada um, sem modelo.

"Até R$ 500 mil, o gerente" e "de R$ 500 mil a R$ 5 milhões, o comitê" valem as duas em
R$ 500 mil: ninguém sabe quem decide. "Abaixo de" com "acima de" deixa o valor sem regra. O
detector lê cada limite com o lado dele:
- ate (inclui o valor, para baixo), abaixo (não inclui);
- desde (inclui o valor, para cima), acima (não inclui).
Num mesmo valor e unidade, só dois pares se completam: ate com acima, e abaixo com desde.
Qualquer outra mistura de lados é um ponto que alguém precisa decidir. O detector não sabe se os
trechos falam do mesmo assunto: quem confronta as regras diz, com citação."""

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Literal, NamedTuple

from plataforma.citacoes import RISCADO, Citacao

Lado = Literal["ate", "abaixo", "desde", "acima"]
SE_COMPLETAM: tuple[frozenset[Lado], ...] = (
    frozenset({"ate", "acima"}),
    frozenset({"abaixo", "desde"}),
)
CONTRARIO: dict[Lado, Lado] = {"ate": "acima", "acima": "ate", "abaixo": "desde", "desde": "abaixo"}

ANTES: tuple[tuple[Lado, str], ...] = (
    ("ate", r"até(?:\s+o\s+(?:valor|limite|teto)\s+de)?|(?:no\s+)?máximo(?:\s+de)?|≤|<="),
    (
        "ate",
        r"(?:menor(?:es)?|inferior(?:es)?)\s+ou\s+igua(?:l|is)\s+a|igua(?:l|is)\s+ou\s+inferior(?:es)?\s+a",
    ),
    ("desde", r"a\s+partir\s+d[eo]|desde|(?:no\s+)?mínimo(?:\s+de)?|(?:pelo|ao)\s+menos|≥|>="),
    (
        "desde",
        r"(?:maior(?:es)?|superior(?:es)?)\s+ou\s+igua(?:l|is)\s+a|igua(?:l|is)\s+ou\s+superior(?:es)?\s+a",
    ),
    (
        "abaixo",
        r"abaixo\s+d[eo]|menos\s+d[eo]|menor(?:es)?\s+(?:do\s+)?que|inferior(?:es)?\s+a|antes\s+d[eo]|<",
    ),
    (
        "acima",
        r"acima\s+d[eo]|mais\s+d[eo]|maior(?:es)?\s+(?:do\s+)?que|superior(?:es)?\s+a|depois\s+d[eo]|após|>",
    ),
    (
        "acima",
        r"exced(?:e|er|em|erem|a|am)|ultrapass(?:a|ar|am|arem|e|em)|pass(?:a|ar|am|arem)\s+d[eo]",
    ),
)
ANTES_JUNTOS = "|".join(f"(?P<antes{i}>{padrao})" for i, (_, padrao) in enumerate(ANTES))
MULTIPLICADORES = {"mil": 1_000, "mi": 1_000_000, "milh": 1_000_000, "bi": 10**9, "bilh": 10**9}
DATA = r"(?P<{0}iso>\d{{4}}-\d{{2}}-\d{{2}})|(?P<{0}data>\d{{1,2}}/\d{{1,2}}/\d{{4}})"
NUMERO = (
    r"(?:(?P<{0}moeda>R\$|US\$|€)\s*)?(?P<{0}inteiro>\d{{1,3}}(?:\.\d{{3}})+|\d+)"
    r"(?:,(?P<{0}fracao>\d+))?(?:\s*(?P<{0}vezes>mil|milh(?:ão|ões)|mi|bilh(?:ão|ões)|bi)\b)?"
    r"(?:\s+de)?(?:\s*(?P<{0}unidade>%|por\s+cento|[a-zà-ú]{{1,20}}))?"
)
VALOR = rf"(?:{DATA}|{NUMERO})"
EXPRESSAO = re.compile(
    r"(?P<nao>\bnão\s+(?:\w+\s+)?)?(?<!\w)(?:"
    + ANTES_JUNTOS
    + r")\s*(?:o\s+|os\s+|a\s+|as\s+)?"
    + VALOR.format("u")
    + r"(?P<depois>\s*,?\s*\(?(?:inclusive|exclusive)\b)?",
    re.IGNORECASE,
)
FAIXA = re.compile(
    r"(?<!\w)(?:d[eo]|entre)\s+"
    + VALOR.format("x")
    + r"\s*,?\s+(?:a|e|até)\s+"
    + VALOR.format("y"),
    re.IGNORECASE,
)
DEPOIS = re.compile(
    VALOR.format("u").replace("[a-zà-ú]{1,20}", "(?!ou\\b)[a-zà-ú]{1,20}")
    + r"\s+ou\s+(?P<lado>mais|menos)\b",
    re.IGNORECASE,
)
CITADO = re.compile(r"(?<![\w.,])" + VALOR.format("u"), re.IGNORECASE)
FRASES = re.compile(r"\n|;|(?<=[.!?])\s+(?=[A-ZÀ-Ú\-])")
NAO_E_UNIDADE = frozenset(
    {"a", "o", "e", "as", "os", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas"}
    | {"ou", "por", "para", "com", "sem", "até", "vai", "vão", "é", "são", "fica", "ficam"}
    | {"tem", "têm", "decide", "decidem", "que", "se", "como", "mais", "menos"}
    | {"inclusive", "exclusive"}
)
SINONIMOS = {
    "reais": "R$",
    "real": "R$",
    "cento": "%",
    "por cento": "%",
    "h": "hora",
    "hs": "hora",
    "min": "minuto",
    "mins": "minuto",
    "s": "segundo",
    "seg": "segundo",
    "meses": "mês",
    "mês": "mês",
    "itens": "item",
    "ms": "milissegundo",
}


class Limite(NamedTuple):
    valor: Decimal
    unidade: str
    lado: Lado
    onde: str
    trecho: str


class LimiteEmConflito(NamedTuple):
    valor: str
    valem: Literal["mais de uma regra", "nenhuma regra", "regras que se contradizem"]
    trechos: tuple[Citacao, ...]


def _unidade(texto: str | None) -> str:
    palavra = " ".join((texto or "").casefold().split())
    if palavra in NAO_E_UNIDADE:
        return ""
    if palavra in SINONIMOS:
        return SINONIMOS[palavra]
    return palavra.removesuffix("s")


def _valor(m: re.Match[str], p: str, unidade: str = "", moeda: str = "") -> tuple[Decimal, str]:
    if iso := m[f"{p}iso"]:
        return Decimal(iso.replace("-", "")), "data"
    if data := m[f"{p}data"]:
        dia, mes, ano = data.split("/")
        return Decimal(f"{ano}{mes:0>2}{dia:0>2}"), "data"
    numero = Decimal(f"{m[f'{p}inteiro'].replace('.', '')}.{m[f'{p}fracao'] or 0}")
    vezes = (m[f"{p}vezes"] or "").casefold()
    vezes = vezes.removesuffix("ão").removesuffix("ões")
    numero *= MULTIPLICADORES.get(vezes, 1)
    propria = m[f"{p}moeda"] or _unidade(m[f"{p}unidade"])
    return numero.normalize(), propria or moeda or unidade


def ler(onde: str, texto: str) -> list[Limite]:
    achados: list[Limite] = []
    for frase in FRASES.split(RISCADO.sub(" ", texto)):
        trecho = " ".join(frase.split())[:600]

        def achar(valor: Decimal, unidade: str, lado: Lado, trecho: str = trecho) -> None:
            achados.append(Limite(valor, unidade, lado, onde, trecho))

        for m in FAIXA.finditer(frase):
            fim, unidade = _valor(m, "y")
            comeco, dela = _valor(m, "x", unidade)
            achar(comeco, dela, "desde")
            achar(fim, unidade or dela, "ate")
        for m in DEPOIS.finditer(frase):
            achar(*_valor(m, "u"), "desde" if m["lado"].casefold() == "mais" else "ate")
        faixas = [m.span() for m in FAIXA.finditer(frase)]
        for m in EXPRESSAO.finditer(frase):
            if any(a <= m.start() < b for a, b in faixas):
                continue
            lado = next(lado for i, (lado, _) in enumerate(ANTES) if m[f"antes{i}"])
            if m["nao"] and lado in ("acima", "abaixo"):
                lado = CONTRARIO[lado]
            depois = (m["depois"] or "").casefold()
            if "inclusive" in depois:
                lado = {"acima": "desde", "abaixo": "ate"}.get(lado, lado)
            elif "exclusive" in depois:
                lado = {"desde": "acima", "ate": "abaixo"}.get(lado, lado)
            achar(*_valor(m, "u"), lado)
    return achados


def escrito(valor: Decimal, unidade: str) -> str:
    if unidade == "data":
        texto = str(int(valor))
        return f"{texto[6:]}/{texto[4:6]}/{texto[:4]}"
    inteiro, _, fracao = f"{valor:f}".partition(".")
    numero = f"{int(inteiro):,}".replace(",", ".") + (f",{fracao}" if fracao else "")
    if unidade in ("R$", "US$", "€"):
        return f"{unidade} {numero}"
    return f"{numero}%" if unidade == "%" else f"{numero} {unidade}".strip()


def valores(texto: str) -> set[str]:
    """Todo valor que um texto cita, limite ou não, como LimiteEmConflito o escreve."""
    return {escrito(*_valor(m, "u")) for m in CITADO.finditer(texto)}


def em_conflito(textos: Mapping[str, str]) -> list[LimiteEmConflito]:
    por_valor: dict[tuple[Decimal, str], list[Limite]] = {}
    for onde, texto in textos.items():
        for limite in ler(onde, texto):
            por_valor.setdefault((limite.valor, limite.unidade), []).append(limite)
    conflitos: list[LimiteEmConflito] = []
    for (valor, unidade), limites in por_valor.items():
        lados = {limite.lado for limite in limites}
        if any(lados <= par for par in SE_COMPLETAM):
            continue
        if {"ate", "desde"} <= lados:
            valem = "mais de uma regra"
        elif lados == {"abaixo", "acima"}:
            valem = "nenhuma regra"
        else:
            valem = "regras que se contradizem"
        trechos = dict.fromkeys(Citacao(onde=x.onde, trecho=x.trecho) for x in limites)
        conflitos.append(LimiteEmConflito(escrito(valor, unidade), valem, tuple(trechos)))
    return conflitos
