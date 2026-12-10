from collections.abc import Callable
from typing import Any, NamedTuple, Protocol, TypeAlias, TypeVar

from plataforma.config import Effort
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import OutputError, repair_message
from plataforma.modelo.medidor import registrar

T = TypeVar("T")


class Refused:
    pass


Answer: TypeAlias = T | OutputError | Refused
Validate: TypeAlias = Callable[[str], T]


class Reply(NamedTuple):
    text: str
    refused: bool
    usage: Usage
    assistant_turn: Any


Send = Callable[[list[dict[str, Any]]], Reply]


class ProvedorDeModelo(Protocol):
    def model(self, alias: str) -> str: ...

    def responder_json(
        self, system: str, message: str, validate: Validate[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]: ...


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

    def ask(self, message: str, validate: Validate[T]) -> tuple[Answer[T], Usage]:
        return self.provedor.responder_json(self.system, message, validate, self.alias, self.effort)
