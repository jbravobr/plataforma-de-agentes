from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal, Protocol

import yaml
from pydantic import Field, ValidationError

from plataforma.config import ConfigError
from plataforma.domain import DomainError, Frozen
from plataforma.evaluation.types import ClaimedFinding, IssueSnapshot, Mandate


class IssueNotFoundError(DomainError):
    pass


class Usage(Frozen):
    input_tokens: int
    output_tokens: int

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )


class Claims(Frozen):
    kind: Literal["claims"] = "claims"
    findings: list[ClaimedFinding]
    usage: Usage | None = None


class EvaluatorFailure(Frozen):
    kind: Literal["failure"] = "failure"
    reason: Literal["invalid_llm_output", "llm_refusal"]
    detail: str
    usage: Usage | None = None


EvaluatorResult = Annotated[Claims | EvaluatorFailure, Field(discriminator="kind")]


class IssueSource(Protocol):
    def load(self, issue_key: str) -> IssueSnapshot: ...


class Evaluator(Protocol):
    model_alias: str
    prompt_version: str

    def evaluate(self, snapshot: IssueSnapshot, mandates: list[Mandate]) -> EvaluatorResult: ...


class SnapshotIssueSource:
    def __init__(self, snapshots: Iterable[IssueSnapshot]):
        self._by_key = {snapshot.issue_key: snapshot for snapshot in snapshots}

    def load(self, issue_key: str) -> IssueSnapshot:
        try:
            return self._by_key[issue_key]
        except KeyError as exc:
            raise IssueNotFoundError(f"issue {issue_key} não está nos snapshots") from exc


def load_snapshot(path: Path) -> IssueSnapshot:
    try:
        return IssueSnapshot.model_validate(yaml.safe_load(path.read_text("utf-8")))
    except FileNotFoundError as exc:
        raise ConfigError(f"snapshot não encontrado: {path}") from exc
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"{path}: snapshot inválido: {exc}") from exc
