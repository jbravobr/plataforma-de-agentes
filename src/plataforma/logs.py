import json
import logging
import sys
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

FIELDS = (
    "request_id",
    "run_id",
    "thread_id",
    "proposal_id",
    "attempt",
    "node",
    "duration_ms",
    "result",
    "error_code",
    "error",
    "cause",
    "target",
    "method",
    "route",
    "status",
)

_context: ContextVar[dict[str, Any] | None] = ContextVar("log_context", default=None)


@contextmanager
def bound(**fields: Any) -> Iterator[None]:
    """Campos que todo log emitido dentro do bloco carrega (request_id, run_id...)."""
    token = _context.set({**(_context.get() or {}), **fields})
    try:
        yield
    finally:
        _context.reset(token)


class JsonFormatter(logging.Formatter):
    """Uma linha JSON por log, só ASCII: acentos saem escapados e não dependem da codificação
    do stderr. Erros levam tipo e pilha, nunca a mensagem da exceção, que pode trazer
    conteúdo de issue ou de prompt."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            **(_context.get() or {}),
        }
        payload.update(
            {field: getattr(record, field) for field in FIELDS if hasattr(record, field)}
        )
        if record.exc_info and record.exc_info[1] is not None:
            payload["error"] = type(record.exc_info[1]).__name__
            payload["stack"] = "".join(traceback.format_tb(record.exc_info[2]))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    # Em INFO, o httpx grava a URL de cada pedido, com a senha que a LLM_BASE_URL traga.
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
