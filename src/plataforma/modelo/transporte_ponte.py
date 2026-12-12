import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict

import httpx

from plataforma.modelo.ponte_claude import Erro, Evento, Pedido, Progresso, Resultado


def _evento(nome: str, dados: str) -> Evento:
    try:
        corpo = json.loads(dados)
        if nome == "progresso":
            return Progresso(corpo)
        if nome == "resultado":
            return Resultado(corpo["evento"], corpo["codigo"])
        if nome == "erro":
            return Erro(corpo["texto"])
    except (ValueError, KeyError, TypeError):
        pass
    return Erro("a resposta da ponte não está no formato esperado")


def _eventos(linhas: Iterable[str]) -> Iterator[Evento]:
    nome = ""
    for linha in linhas:
        if linha.startswith("event: "):
            nome = linha.removeprefix("event: ")
        elif linha.startswith("data: "):
            yield _evento(nome, linha.removeprefix("data: "))


class TransportePonte:
    def __init__(self, http: httpx.Client):
        self._http = http

    def __call__(self, pedido: Pedido) -> Iterator[Evento]:
        try:
            with self._http.stream("POST", "/responder_json", json=asdict(pedido)) as resposta:
                if resposta.status_code != 200:
                    yield Erro(f"a ponte respondeu {resposta.status_code}")
                    return
                yield from _eventos(resposta.iter_lines())
        except httpx.HTTPError as exc:
            yield Erro(f"sem conexão com a ponte: {type(exc).__name__}")


def ponte_client(url: str, token: str) -> httpx.Client:
    return httpx.Client(
        base_url=url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx.Timeout(60.0, connect=5.0),
        trust_env=False,
    )
