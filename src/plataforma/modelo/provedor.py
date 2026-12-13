from collections.abc import Callable, Sequence
from typing import Any, Generic, NamedTuple, Protocol, TypeAlias, TypeVar

from pydantic import BaseModel

from plataforma.config import Effort
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import OutputError, parse_json, repair_message
from plataforma.modelo.medidor import registrar

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)


class Refused:
    pass


class ErroDoProvedor(Exception):
    """O texto vai para o log. O `detalhe` pode citar o pedido e fica só para quem confere. O
    `motivo` não cita o pedido e vai também para o evento de falha do run."""

    def __init__(
        self,
        texto: str,
        *,
        status: int | None = None,
        detalhe: str | None = None,
        motivo: str | None = None,
    ):
        super().__init__(texto)
        self.status = status
        self.detalhe = detalhe
        self.motivo = motivo


class LimiteEsgotado(ErroDoProvedor):
    """O espaço que resta no teto diário do agente acabou, antes ou durante a chamada."""


Answer: TypeAlias = T | OutputError | Refused
Validate: TypeAlias = Callable[[str], T]


class Formato(NamedTuple, Generic[T]):
    schema: type[BaseModel] | None
    validar: Validate[T]


def _mesmo(value: M) -> M:
    return value


def formato_json(shape: type[M], depois: Callable[[M], T] = _mesmo) -> Formato[T]:
    return Formato(shape, lambda text: depois(parse_json(text, shape)))


TEXTO = Formato(None, str)


class Entregue(NamedTuple):
    """O retorno do handler que aceita a entrega e encerra o passo."""

    valor: Any


class SemEntrega(NamedTuple):
    """O modelo parou de chamar ferramentas sem uma entrega aceita."""

    texto: str


Desfecho: TypeAlias = Entregue | SemEntrega | Refused


class Ferramenta(NamedTuple):
    """O handler recebe a `entrada` já validada. O texto que ele devolve vai para o modelo, um
    `OutputError` vai como recusa, e qualquer outra exceção derruba o passo."""

    nome: str
    descricao: str
    entrada: type[BaseModel]
    handler: Callable[[Any], str | Entregue]


class Reply(NamedTuple):
    text: str
    refused: bool
    usage: Usage
    assistant_turn: Any


Send = Callable[[list[dict[str, Any]]], Reply]


class ProvedorDeModelo(Protocol):
    def model(self, alias: str) -> str: ...

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]: ...

    def executar_agente(
        self,
        system: str,
        message: str,
        ferramentas: Sequence[Ferramenta],
        alias: str,
        effort: Effort | None,
        limite: float | None,
    ) -> tuple[Desfecho, Usage]:
        """`limite` é o espaço em USD que resta no teto do agente, ou None sem teto. Com zero ou
        menos, levanta `LimiteEsgotado` sem chamar o modelo."""
        ...


class ProvedorConfigurado(ProvedorDeModelo, Protocol):
    def destino(self) -> str: ...

    def listar(self) -> list[str] | None:
        """Os modelos que o provedor oferece, ou None quando ele não tem lista."""
        ...


def _interpret(reply: Reply, validate: Validate[T]) -> Answer[T]:
    if reply.refused:
        return Refused()
    try:
        return validate(reply.text)
    except OutputError as error:
        return error


def with_one_repair(
    send: Send, message: str, validate: Validate[T], alias: str
) -> tuple[Answer[T], Usage]:
    def sent(messages: list[dict[str, Any]]) -> Reply:
        reply = send(messages)
        registrar(alias, reply.usage)
        return reply

    question = {"role": "user", "content": message}
    first = sent([question])
    answer = _interpret(first, validate)
    if not isinstance(answer, OutputError):
        return answer, first.usage
    retry = sent(
        [
            question,
            {"role": "assistant", "content": first.assistant_turn},
            {"role": "user", "content": repair_message(answer)},
        ]
    )
    return _interpret(retry, validate), first.usage + retry.usage


class Pergunta:
    def __init__(
        self, provedor: ProvedorDeModelo, *, system: str, alias: str, effort: Effort | None
    ):
        self.provedor = provedor
        self.system = system
        self.alias = alias
        self.effort: Effort | None = effort
        self.model = provedor.model(alias)

    def ask(self, message: str, formato: Formato[T]) -> tuple[Answer[T], Usage]:
        return self.provedor.responder_json(self.system, message, formato, self.alias, self.effort)
