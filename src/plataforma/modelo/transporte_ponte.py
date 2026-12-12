import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict

import httpx

from plataforma.modelo.conexao import cause_text, origin
from plataforma.modelo.ponte_claude import Erro, Evento, Pedido, Progresso, Resultado
from plataforma.modelo.provedor import ErroDoProvedor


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
            yield Erro(self._sem_conexao(exc))

    def _sem_conexao(self, exc: httpx.HTTPError) -> str:
        return f"sem conexão com a ponte em {origin(self._http.base_url)} ({cause_text(exc)})"

    def destino(self) -> str:
        try:
            resposta = self._http.get("/saude")
        except httpx.HTTPError as exc:
            raise ErroDoProvedor(f"{self._sem_conexao(exc)}; confira LLM_PONTE_URL") from exc
        if resposta.status_code != 200:
            dica = "; confira LLM_PONTE_TOKEN" if resposta.status_code == 401 else ""
            raise ErroDoProvedor(f"{_recusa(resposta).texto}{dica}")
        try:
            versao = resposta.json()["versao"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ErroDoProvedor("a resposta da ponte não está no formato esperado") from exc
        return f"ponte em {origin(self._http.base_url)}, {versao}"


def ponte_client(url: str, token: str) -> httpx.Client:
    return httpx.Client(
        base_url=url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx.Timeout(60.0, connect=5.0),
        trust_env=False,
    )
