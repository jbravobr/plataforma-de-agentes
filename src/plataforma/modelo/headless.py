import json
from collections.abc import Iterator, Mapping
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from plataforma.config import ConfigError, Effort
from plataforma.evaluation.ports import Usage
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.medidor import registrar
from plataforma.modelo.ponte_claude import Erro, Evento, Pedido, Resultado
from plataforma.modelo.provedor import Answer, ErroDoProvedor, Formato, Reply, T, with_one_repair


class Transporte(Protocol):
    def __call__(self, pedido: Pedido) -> Iterator[Evento]: ...

    def destino(self) -> str: ...


class _Uso(BaseModel):
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0


class _Result(BaseModel):
    is_error: bool
    subtype: str
    stop_reason: str | None = None
    result: str | None = None
    structured_output: Any = None
    total_cost_usd: float | None = None
    api_error_status: int | None = None
    errors: list[str] = []
    usage: _Uso


def _ler(evento: dict[str, Any]) -> _Result:
    try:
        return _Result.model_validate(evento)
    except ValidationError as exc:
        raise ErroDoProvedor("o result do claude não está no formato esperado") from exc


def _uso(result: _Result) -> Usage:
    uso = result.usage
    entrada = uso.input_tokens + uso.cache_creation_input_tokens + uso.cache_read_input_tokens
    return Usage(
        input_tokens=entrada, output_tokens=uso.output_tokens, cost_usd=result.total_cost_usd
    )


def _texto(result: _Result) -> str:
    if result.structured_output is not None:
        return json.dumps(result.structured_output, ensure_ascii=False)
    return result.result or ""


def _mensagem(messages: list[dict[str, Any]]) -> str:
    if len(messages) == 1:
        texto = messages[0]["content"]
        # O claude trata a mensagem que começa com barra como um comando dele e não chama o modelo.
        return f"Mensagem:\n{texto}" if texto.lstrip().startswith("/") else texto
    original, anterior, reparo = (m["content"] for m in messages)
    return f"Mensagem original:\n{original}\n\nSua resposta anterior:\n{anterior}\n\n{reparo}"


class Headless:
    def __init__(self, transporte: Transporte, modelos: Mapping[str, str], env: Mapping[str, str]):
        self._transporte = transporte
        self._modelos = dict(modelos)
        self._env = dict(env)

    def model(self, alias: str) -> str:
        if model := self._env.get("LLM_MODEL", "").strip():
            return model
        try:
            return self._modelos[alias]
        except KeyError as exc:
            raise ConfigError(f"o alias {alias!r} não está em [models.headless]") from exc

    def destino(self) -> str:
        return self._transporte.destino()

    def listar(self) -> None:
        return None

    def responder_json(
        self, system: str, message: str, formato: Formato[T], alias: str, effort: Effort | None
    ) -> tuple[Answer[T], Usage]:
        schema = None if formato.schema is None else esquema_estrito(formato.schema)
        modelo = self.model(alias)

        def send(messages: list[dict[str, Any]]) -> Reply:
            pedido = Pedido(system, _mensagem(messages), modelo, effort, schema)
            for evento in self._transporte(pedido):
                if isinstance(evento, Erro):
                    raise ErroDoProvedor(evento.texto)
                if isinstance(evento, Resultado):
                    return self._reply(_ler(evento.evento), alias)
            raise ErroDoProvedor("o transporte terminou sem result nem erro")

        return with_one_repair(send, message, formato.validar, alias)

    @staticmethod
    def _reply(result: _Result, alias: str) -> Reply:
        usage = _uso(result)
        if result.is_error:
            registrar(alias, usage)
            status = f", status {result.api_error_status}" if result.api_error_status else ""
            texto = (result.result or "").strip() or "; ".join(result.errors).strip()
            motivo = f": {texto[:500]}" if texto else ""
            raise ErroDoProvedor(f"o claude terminou com erro ({result.subtype}{status}){motivo}")
        text = _texto(result)
        return Reply(text, result.stop_reason == "refusal", usage, text)
