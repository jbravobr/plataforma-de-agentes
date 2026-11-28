import base64
import binascii
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from plataforma.api.errors import ApiError

T = TypeVar("T")
Item = TypeVar("Item")


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    next_cursor: str | None


def encode_cursor(position: Any) -> str:
    raw = TypeAdapter(type(position)).dump_json(position)
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str | None, shape: type[T]) -> T | None:
    """O cursor é opaco para o cliente; um cursor adulterado vira 400 invalid_cursor."""
    if cursor is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        return TypeAdapter(shape).validate_json(raw)
    except (binascii.Error, ValueError, ValidationError) as exc:
        raise ApiError(400, "invalid_cursor", "cursor inválido") from exc
