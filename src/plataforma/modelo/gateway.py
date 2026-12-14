from collections.abc import Mapping, Sequence
from typing import Any

import anthropic
import httpx2

from plataforma.modelo.conexao import cause_text, origin
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.passo import ChamadaDeFerramenta, Retornos, Turno, conduzir
from plataforma.modelo.provedor import (
    Answer,
    Desfecho,
    ErroDoProvedor,
    Ferramenta,
    Formato,
    Reply,
    T,
    with_one_repair,
)
from plataforma.modelo.tipos import ConfigError, Effort, Usage


def resolve_model(modelos: Mapping[str, str], alias: str) -> str:
    try:
        return modelos[alias]
    except KeyError as exc:
        raise ConfigError(f"o nível {alias!r} não está no mapa de modelos") from exc


FORA_DO_FORMATO = "a resposta do gateway não está no formato anthropic"


def _reply(response: Any) -> Reply:
    try:
        usage = Usage(
            input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens
        )
        if response.stop_reason == "refusal":
            return Reply("", True, usage, response.content)
        text = "".join(block.text for block in response.content if block.type == "text")
    except (AttributeError, TypeError) as exc:
        raise ErroDoProvedor(FORA_DO_FORMATO) from exc
    return Reply(text, False, usage, response.content)


def _chamadas(response: Any) -> list[ChamadaDeFerramenta]:
    """O SDK monta a resposta sem validar: um tool_use sem id ou nome chega com None."""
    try:
        blocos = [block for block in response.content if block.type == "tool_use"]
    except (AttributeError, TypeError) as exc:
        raise ErroDoProvedor(FORA_DO_FORMATO) from exc
    chamadas = [ChamadaDeFerramenta(b.id, b.name, b.input) for b in blocos]
    for id_, nome, argumentos in chamadas:
        if not (isinstance(id_, str) and isinstance(nome, str) and isinstance(argumentos, dict)):
            raise ErroDoProvedor(FORA_DO_FORMATO)
    return chamadas


def _resultados(retornos: Retornos) -> list[dict[str, Any]]:
    blocos = [
        {
            "type": "tool_result",
            "tool_use_id": chamada.id,
            "content": retorno.texto,
            "is_error": retorno.erro,
        }
        for chamada, retorno in retornos
    ]
    return [{"role": "user", "content": blocos}]


class GatewayAnthropic:
    def __init__(self, client: Any, modelos: Mapping[str, str], *, max_tokens: int):
        self.client = client
        self._modelos = dict(modelos)
        self._max_tokens = max_tokens

    def model(self, alias: str) -> str:
        return resolve_model(self._modelos, alias)

    def destino(self) -> str:
        return origin(self.client.base_url)

    def listar(self) -> list[str]:
        return [model.id for model in self.client.models.list()]

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]:
        fixos = self._fixos(system, alias, effort)

        def send(messages: list[dict[str, Any]]) -> Reply:
            try:
                resposta = self.client.messages.create(messages=messages, **fixos)
            except ValueError as exc:
                raise ErroDoProvedor(FORA_DO_FORMATO) from exc
            return _reply(resposta)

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
        tools = [
            {
                "name": f.nome,
                "description": f.descricao,
                "input_schema": esquema_estrito(f.entrada),
            }
            for f in ferramentas
        ]
        # Sem ferramenta, o pedido não leva a lista: o gateway pode recusar uma lista vazia.
        fixos = {**self._fixos(system, alias, effort), **({"tools": tools} if tools else {})}

        def enviar(messages: list[dict[str, Any]]) -> Turno:
            try:
                response = self.client.messages.create(messages=messages, **fixos)
            except ValueError as exc:
                raise ErroDoProvedor(FORA_DO_FORMATO) from exc
            turno = {"role": "assistant", "content": response.content}
            return Turno(_reply(response), turno, _chamadas(response))

        return conduzir(enviar, _resultados, message, ferramentas, alias, limite)

    def _fixos(self, system: str, alias: str, effort: Effort | None) -> dict[str, Any]:
        return {
            "model": self.model(alias),
            "max_tokens": self._max_tokens,
            "system": system,
            **({"output_config": {"effort": effort}} if effort else {}),
        }


def connection_log_fields(exc: Exception) -> dict[str, str]:
    if not isinstance(exc, anthropic.APIConnectionError):
        return {}
    return {"cause": cause_text(exc.__cause__ or exc), "target": origin(exc.request.url)}


def failure_log_fields(exc: Exception) -> dict[str, str]:
    """Só o texto do ErroDoProvedor entra no log: o do SDK pode trazer a resposta do gateway."""
    fields = {"error": type(exc).__name__, **connection_log_fields(exc)}
    if isinstance(exc, ErroDoProvedor):
        fields["cause"] = str(exc)
    return fields


def url_do_gateway(texto: str) -> str:
    """A URL conferida. O erro não repete a URL, que pode trazer credencial."""
    texto = texto.strip()
    try:
        url = httpx2.URL(texto)
    except httpx2.InvalidURL:
        url = httpx2.URL("")
    if url.scheme not in ("http", "https") or not url.host:
        raise ConfigError("a URL do gateway precisa começar com http:// ou https://")
    if url.userinfo:
        # O httpx troca o Bearer pela credencial da URL, e a chave não chegaria ao destino.
        raise ConfigError("a URL do gateway não pode trazer usuário e senha")
    if url.path.rstrip("/").endswith("/v1"):
        raise ConfigError("tire o /v1 do fim da URL do gateway: a plataforma põe o /v1")
    return texto


def chave_do_gateway(texto: str) -> str:
    """A chave vai num cabeçalho HTTP, que só aceita ASCII imprimível."""
    chave = texto.strip()
    if not chave:
        raise ConfigError("a chave do gateway está vazia")
    if not (chave.isascii() and chave.isprintable()):
        raise ConfigError("a chave do gateway tem caractere fora do ASCII imprimível")
    return chave


def anthropic_client(url: str, chave: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(base_url=url_do_gateway(url), api_key=chave_do_gateway(chave))
