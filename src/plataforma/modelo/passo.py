import contextvars
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, TypeAlias

from pydantic import ValidationError

from plataforma.modelo.medidor import registrar
from plataforma.modelo.ponte_claude import PRAZO
from plataforma.modelo.provedor import (
    Desfecho,
    Entregue,
    ErroDoProvedor,
    Ferramenta,
    LimiteEsgotado,
    Refused,
    Reply,
    SemEntrega,
)
from plataforma.modelo.tipos import OutputError, Usage

ACEITA = "Entrega aceita. O passo terminou. Responda só: fim."
PROBLEMAS = 6


def _itens(n: int) -> str:
    return f"{n} item" if n == 1 else f"{n} itens"


# O problema de cada tipo de erro do pydantic, numa frase curta que o modelo entende.
FRASES: dict[str, Callable[[dict[str, Any]], str]] = {
    "missing": lambda _: "falta este campo",
    "string_type": lambda _: "use texto",
    "int_type": lambda _: "use um número inteiro",
    "int_parsing": lambda _: "use um número inteiro",
    "int_from_float": lambda _: "use um número inteiro",
    "bool_type": lambda _: "use true ou false",
    "bool_parsing": lambda _: "use true ou false",
    "list_type": lambda _: "use uma lista",
    "model_type": lambda _: "use um objeto",
    "model_attributes_type": lambda _: "use um objeto",
    "dict_type": lambda _: "use um objeto",
    "extra_forbidden": lambda _: "este campo não existe; tire-o",
    "string_too_short": lambda c: f"use ao menos {c['min_length']} caracteres",
    "string_too_long": lambda c: f"use até {c['max_length']} caracteres",
    "too_short": lambda c: f"use ao menos {_itens(c['min_length'])}",
    "too_long": lambda c: f"use até {_itens(c['max_length'])}",
    "string_pattern_mismatch": lambda c: f"não segue o formato {c['pattern']}",
    "literal_error": lambda c: f"use um destes valores: {c['expected'].replace(' or ', ' ou ')}",
    "greater_than_equal": lambda c: f"use um número a partir de {c['ge']}",
    "greater_than": lambda c: f"use um número maior que {c['gt']}",
    "less_than_equal": lambda c: f"use um número até {c['le']}",
    "less_than": lambda c: f"use um número menor que {c['lt']}",
    "union_tag_invalid": lambda c: f"use um destes tipos: {c['expected_tags']}",
    "union_tag_not_found": lambda c: f"falta o campo {c['discriminator']}",
    "string_unicode": lambda _: "o texto tem um caractere que o UTF-8 não guarda",
}


def _problema(erro: dict[str, Any]) -> str:
    tipo = erro["type"]
    if tipo in FRASES:
        return FRASES[tipo](erro.get("ctx", {}))
    if tipo in ("value_error", "assertion_error"):
        # O texto é nosso, do validador do modelo: só tira o prefixo do pydantic.
        return str(erro.get("ctx", {}).get("error", erro["msg"]))
    if tipo == "campo":
        return erro["msg"]
    return "valor recusado"


def recusa_da_validacao(exc: ValidationError) -> str:
    """A recusa que volta ao modelo: o campo e o problema de cada erro, sem o texto do pydantic."""
    erros = exc.errors(include_url=False, include_input=False)
    if erros[0]["type"] == "json_invalid":
        return "Recusado: a entrada não é um JSON válido."
    if not erros[0]["loc"] and erros[0]["type"] in ("model_type", "model_attributes_type"):
        return "Recusado: a entrada precisa ser um objeto JSON."
    partes = []
    for erro in erros[:PROBLEMAS]:
        campo = ".".join(str(p) for p in erro["loc"])
        problema = _problema(erro).rstrip(".")
        partes.append(f"{campo}: {problema}" if campo else problema)
    if len(erros) > PROBLEMAS:
        partes.append(f"e mais {len(erros) - PROBLEMAS} problemas")
    return f"Recusado: {'; '.join(partes)}."


class Falha(NamedTuple):
    causa: Exception


class Retorno(NamedTuple):
    texto: str
    erro: bool = False


Fim: TypeAlias = Entregue | Falha


def exigir_espaco(limite: float | None) -> None:
    if limite is not None and not limite > 0:
        raise LimiteEsgotado("não há espaço no teto diário do agente para a chamada")


class Passo:
    """As ferramentas de um `executar_agente` e o fim dele: uma entrega aceita ou a exceção de
    um handler. Roda um handler por vez, no contexto de quem abriu o passo, e recusa toda
    chamada depois do fim."""

    def __init__(
        self, ferramentas: Sequence[Ferramenta], ao_terminar: Callable[[Fim], None] | None = None
    ):
        self.ferramentas = tuple(ferramentas)
        self._por_nome = {ferramenta.nome: ferramenta for ferramenta in ferramentas}
        self._ao_terminar = ao_terminar
        self._contexto = contextvars.copy_context()
        self._trava = threading.Lock()
        self._fim: Fim | None = None
        self._encerrado = False

    @property
    def fim(self) -> Fim | None:
        return self._fim

    def chamar(self, nome: str, argumentos: dict[str, Any] | str) -> Retorno:
        with self._trava:
            if self._fim is not None or self._encerrado:
                return Retorno("O passo já terminou.", True)
            if (ferramenta := self._por_nome.get(nome)) is None:
                return Retorno(f"A ferramenta {nome!r} não existe.", True)
            try:
                if isinstance(argumentos, str):
                    entrada = ferramenta.entrada.model_validate_json(argumentos)
                else:
                    entrada = ferramenta.entrada.model_validate(argumentos)
            except ValidationError as exc:
                return Retorno(recusa_da_validacao(exc), True)
            try:
                saida = self._contexto.run(ferramenta.handler, entrada)
            except OutputError as exc:
                return Retorno(f"Recusado: {exc}", True)
            except Exception as exc:
                return self._terminar(Falha(exc), Retorno("O passo falhou.", True))
            if isinstance(saida, Entregue):
                return self._terminar(saida, Retorno(ACEITA))
            return Retorno(saida)

    def _terminar(self, fim: Fim, retorno: Retorno) -> Retorno:
        self._fim = fim
        if self._ao_terminar is not None:
            self._ao_terminar(fim)
        return retorno

    def encerrar(self) -> Fim | None:
        """Espera o handler em curso e devolve o fim. A marca vem antes da trava, para que as
        chamadas na fila dela não rodem."""
        self._encerrado = True
        with self._trava:
            return self._fim


class ChamadaDeFerramenta(NamedTuple):
    id: str
    nome: str
    argumentos: dict[str, Any] | str


class Turno(NamedTuple):
    resposta: Reply
    mensagem: dict[str, Any]
    chamadas: list[ChamadaDeFerramenta]


Retornos: TypeAlias = list[tuple[ChamadaDeFerramenta, Retorno]]


def conduzir(
    enviar: Callable[[list[dict[str, Any]]], Turno],
    devolver: Callable[[Retornos], list[dict[str, Any]]],
    mensagem: str,
    ferramentas: Sequence[Ferramenta],
    alias: str,
    limite: float | None,
) -> tuple[Desfecho, Usage]:
    exigir_espaco(limite)
    passo = Passo(ferramentas)
    mensagens = [{"role": "user", "content": mensagem}]
    usage = Usage(input_tokens=0, output_tokens=0)
    prazo = time.monotonic() + PRAZO
    while time.monotonic() < prazo:
        resposta, turno, chamadas = enviar(mensagens)
        registrar(alias, resposta.usage)
        usage = usage + resposta.usage
        if resposta.refused:
            return Refused(), usage
        if not chamadas:
            return SemEntrega(resposta.text), usage
        retornos = [(c, passo.chamar(c.nome, c.argumentos)) for c in chamadas]
        if isinstance(passo.fim, Falha):
            raise passo.fim.causa
        if passo.fim is not None:
            return passo.fim, usage
        mensagens = [*mensagens, turno, *devolver(retornos)]
    raise ErroDoProvedor(f"o passo não terminou em {PRAZO:g} s")
