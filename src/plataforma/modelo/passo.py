import contextvars
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, TypeAlias

from pydantic import ValidationError

from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import OutputError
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

ACEITA = "Entrega aceita. O passo terminou. Responda só: fim."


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
        """`argumentos` é o objeto ou o JSON dele."""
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
                return Retorno(f"Recusado: {exc}", True)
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
    """O laço de ferramentas dos gateways. `devolver` põe os retornos no formato do gateway."""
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
