from collections.abc import Sequence
from typing import Any

from plataforma.config import Effort
from plataforma.evaluation.ports import Usage
from plataforma.modelo.passo import ChamadaDeFerramenta, Retornos, Turno, conduzir
from plataforma.modelo.provedor import (
    Answer,
    Desfecho,
    Ferramenta,
    Formato,
    Refused,
    Reply,
    T,
    with_one_repair,
)

USAGE = Usage(input_tokens=10, output_tokens=2)


def _resultados(retornos: Retornos) -> list[dict[str, Any]]:
    return [{"role": "user", "content": [retorno for _, retorno in retornos]}]


class ProvedorFake:
    """Uma resposta por turno. No `executar_agente`, uma lista de (ferramenta, argumentos) é um
    turno que chama as ferramentas."""

    def __init__(self, *replies: str | Refused | list[tuple[str, dict[str, Any]]]):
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

    def executar_agente(
        self,
        system: str,
        message: str,
        ferramentas: Sequence[Ferramenta],
        alias: str,
        effort: Effort | None,
        limite: float | None,
    ) -> tuple[Desfecho, Usage]:
        def enviar(messages: list[dict[str, Any]]) -> Turno:
            self.calls.append(
                {
                    "system": system,
                    "messages": messages,
                    "ferramentas": [f.nome for f in ferramentas],
                    "alias": alias,
                    "effort": effort,
                    "limite": limite,
                }
            )
            reply = self._replies.pop(0)
            if isinstance(reply, Refused):
                return Turno(Reply("", True, USAGE, ""), {}, [])
            if isinstance(reply, str):
                return Turno(Reply(reply, False, USAGE, reply), {}, [])
            chamadas = [ChamadaDeFerramenta(str(n), *chamada) for n, chamada in enumerate(reply)]
            turno = {"role": "assistant", "content": reply}
            return Turno(Reply("", False, USAGE, reply), turno, chamadas)

        return conduzir(enviar, _resultados, message, ferramentas, alias, limite)
