import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DomainError(Exception):
    pass


class InvalidTransitionError(DomainError):
    """O estado atual não aceita o evento pedido."""


def canonical_hash(value: Any) -> str:
    """sha256 do JSON canônico (chaves ordenadas, sem escapar acentos)."""
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
