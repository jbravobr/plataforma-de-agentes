from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from plataforma.evaluation.ports import Usage


class Medidor:
    def __init__(self, prior: Usage | None):
        self.alias: str | None = None
        self._usage = prior

    def registrar(self, alias: str, usage: Usage) -> None:
        if alias == self.alias:
            self._usage = usage if self._usage is None else self._usage + usage

    def gasto(self) -> dict[str, Any]:
        if self.alias is None or self._usage is None:
            return {}
        return {"model_alias": self.alias, "usage": self._usage}


_atual: ContextVar[Medidor | None] = ContextVar("medidor", default=None)


@contextmanager
def medir(prior: Usage | None) -> Iterator[Medidor]:
    medidor = Medidor(prior)
    token = _atual.set(medidor)
    try:
        yield medidor
    finally:
        _atual.reset(token)


def cobrar(alias: str) -> None:
    if (medidor := _atual.get()) is not None:
        medidor.alias = alias


def registrar(alias: str, usage: Usage) -> None:
    if (medidor := _atual.get()) is not None:
        medidor.registrar(alias, usage)
