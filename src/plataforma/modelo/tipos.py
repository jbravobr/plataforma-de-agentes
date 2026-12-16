import re
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

Effort = Literal["low", "medium", "high", "xhigh", "max"]
M = TypeVar("M", bound=BaseModel)


class ConfigError(Exception):
    pass


class OutputError(Exception):
    pass


class Usage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_tokens: int
    output_tokens: int
    cost_usd: float | None = None

    def __add__(self, other: "Usage") -> "Usage":
        costs = [cost for cost in (self.cost_usd, other.cost_usd) if cost is not None]
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost_usd=sum(costs) if costs else None,
        )


def repair_message(error: OutputError) -> str:
    return (
        f"A resposta anterior não seguiu o contrato: {error}. "
        "Responda de novo somente com o objeto JSON no formato pedido."
    )


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse_json(text: str, shape: type[M]) -> M:
    """O primeiro objeto JSON da resposta, com ou sem cerca de código, validado no formato."""
    stripped = _FENCE.sub("", text.strip())
    start, end = stripped.find("{"), stripped.rfind("}")
    if start == -1 or end < start:
        raise OutputError("nenhum objeto JSON na resposta")
    try:
        return shape.model_validate_json(stripped[start : end + 1])
    except ValidationError as exc:
        raise OutputError(str(exc)) from exc
