import contextlib
import json
import logging
import threading
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from plataforma.config import ConfigError, Effort
from plataforma.evaluation.ports import Usage
from plataforma.modelo.esquema import esquema_estrito
from plataforma.modelo.medidor import registrar
from plataforma.modelo.passo import Falha, Fim, Passo, exigir_espaco
from plataforma.modelo.ponte_claude import (
    SERVIDOR_MCP,
    Cancelamento,
    Erro,
    Evento,
    Pedido,
    PedidoDeAgente,
    Progresso,
    Resultado,
)
from plataforma.modelo.provedor import (
    Answer,
    Desfecho,
    Entregue,
    ErroDoProvedor,
    Ferramenta,
    Formato,
    LimiteEsgotado,
    Refused,
    Reply,
    SemEntrega,
    T,
    with_one_repair,
)
from plataforma.modelo.servidor_mcp import SO_O_HOST, Escuta, servir

logger = logging.getLogger(__name__)

ESPERA_DO_RESULT = 30.0
"""Depois da entrega aceita, o claude ainda faz um turno de texto, e o custo só vem no result."""


class Transporte(Protocol):
    def __call__(
        self, pedido: Pedido | PedidoDeAgente, cancelamento: Cancelamento | None = None
    ) -> Iterator[Evento]: ...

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


def _sem_servidor(evento: Progresso) -> bool:
    """O init diz o estado do servidor do passo. Sem ele, o claude segue sem as ferramentas e
    termina com sucesso."""
    if "mcp_servers" not in evento.evento:
        return False
    estados = {s["name"]: s["status"] for s in evento.evento["mcp_servers"]}
    return estados.get(SERVIDOR_MCP) not in ("connected", "pending")


def _erro(result: _Result) -> ErroDoProvedor:
    status = f", status {result.api_error_status}" if result.api_error_status else ""
    texto = (result.result or "").strip() or "; ".join(result.errors).strip()
    motivo = f": {texto[:500]}" if texto else ""
    tipo = LimiteEsgotado if result.subtype == "error_max_budget_usd" else ErroDoProvedor
    return tipo(f"o claude terminou com erro ({result.subtype}{status}){motivo}")


class Headless:
    def __init__(
        self,
        transporte: Transporte,
        modelos: Mapping[str, str],
        env: Mapping[str, str],
        escuta: Escuta = SO_O_HOST,
        espera_do_result: float = ESPERA_DO_RESULT,
    ):
        self._transporte = transporte
        self._modelos = dict(modelos)
        self._env = dict(env)
        self._escuta = escuta
        self._espera_do_result = espera_do_result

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
                    raise ErroDoProvedor(evento.texto, motivo=evento.motivo)
                if isinstance(evento, Resultado):
                    return self._reply(_ler(evento.evento), alias)
            raise ErroDoProvedor("o transporte terminou sem result nem erro")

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
        exigir_espaco(limite)
        modelo = self.model(alias)
        mensagem = _mensagem([{"role": "user", "content": message}])
        chamada = Cancelamento()
        espera = self._espera_do_result
        relogio = threading.Timer(espera, chamada.cancelar, (espera,))
        relogio.daemon = True

        def ao_terminar(fim: Fim) -> None:
            if isinstance(fim, Entregue):
                relogio.start()
            else:
                chamada.cancelar()

        passo = Passo(ferramentas, ao_terminar)
        try:
            with servir(passo, self._escuta) as servidor:
                pedido = PedidoDeAgente(
                    system, mensagem, modelo, servidor.url, servidor.token, effort, limite
                )
                final = self._ate_o_final(pedido, chamada)
        finally:
            fim = passo.encerrar()
            relogio.cancel()
        return self._desfecho(fim, final, alias)

    def _ate_o_final(self, pedido: PedidoDeAgente, chamada: Cancelamento) -> Resultado | Erro:
        with contextlib.closing(self._transporte(pedido, chamada)) as eventos:
            for evento in eventos:
                if not isinstance(evento, Progresso):
                    return evento
                if _sem_servidor(evento):
                    return Erro("o claude não conectou ao servidor MCP do passo")
        return Erro("o transporte terminou sem result nem erro")

    @staticmethod
    def _desfecho(fim: Fim | None, final: Resultado | Erro, alias: str) -> tuple[Desfecho, Usage]:
        usage = Usage(input_tokens=0, output_tokens=0)
        result, erro = None, None
        if isinstance(final, Erro):
            erro = ErroDoProvedor(final.texto, motivo=final.motivo)
        else:
            try:
                result = _ler(final.evento)
            except ErroDoProvedor as exc:
                erro = exc
            else:
                usage = _uso(result)
                registrar(alias, usage)
        if isinstance(fim, Falha):
            raise fim.causa
        if fim is not None:
            if erro is not None:
                logger.warning("passo entregue sem o custo da chamada", extra={"cause": str(erro)})
            return fim, usage
        if result is None:
            raise erro
        if result.is_error:
            raise _erro(result)
        if result.stop_reason == "refusal":
            return Refused(), usage
        return SemEntrega(_texto(result)), usage

    @staticmethod
    def _reply(result: _Result, alias: str) -> Reply:
        usage = _uso(result)
        if result.is_error:
            registrar(alias, usage)
            raise _erro(result)
        text = _texto(result)
        return Reply(text, result.stop_reason == "refusal", usage, text)
