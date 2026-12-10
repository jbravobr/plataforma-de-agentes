from typing import Any

from plataforma.config import Effort
from plataforma.evaluation.ports import Usage
from plataforma.modelo.provedor import Answer, Formato, Refused, Reply, T, with_one_repair

USAGE = Usage(input_tokens=10, output_tokens=2)


class ProvedorFake:
    def __init__(self, *replies: str | Refused):
        self._replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def model(self, alias: str) -> str:
        return f"fake-{alias}"

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]:
        def send(messages: list[dict[str, Any]]) -> Reply:
            self.calls.append(
                {
                    "system": system,
                    "messages": messages,
                    "schema": formato.schema,
                    "alias": alias,
                    "effort": effort,
                }
            )
            reply = self._replies.pop(0)
            if isinstance(reply, Refused):
                return Reply("", True, USAGE, "")
            return Reply(reply, False, USAGE, reply)

        return with_one_repair(send, message, formato.validar, alias)
