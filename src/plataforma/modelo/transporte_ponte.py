import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict

import httpx

from plataforma.modelo.conexao import cause_text, origin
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


def _recusa(resposta: httpx.Response) -> Erro:
    try:
        motivo = resposta.json()["erro"]
    except (ValueError, KeyError, TypeError):
        motivo = None
    detalhe = f": {motivo}" if isinstance(motivo, str) else ""
    return Erro(f"a ponte respondeu {resposta.status_code}{detalhe}")


class TransportePonte:
    def __init__(self, http: httpx.Client):
        self._http = http

    def __call__(self, pedido: Pedido) -> Iterator[Evento]:
        try:
            with self._http.stream("POST", "/responder_json", json=asdict(pedido)) as resposta:
                if resposta.status_code != 200:
                    resposta.read()
                    yield _recusa(resposta)
                    return
                yield from _eventos(resposta.iter_lines())
        except httpx.HTTPError as exc:
            alvo = origin(self._http.base_url)
            yield Erro(f"sem conexão com a ponte em {alvo} ({cause_text(exc)})")


def ponte_client(url: str, token: str) -> httpx.Client:
    return httpx.Client(
        base_url=url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx.Timeout(60.0, connect=5.0),
        trust_env=False,
    )
