import os
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal, Protocol

import yaml
from pydantic import Field, TypeAdapter, ValidationError

from plataforma.config import ConfigError
from plataforma.domain import DomainError, Frozen
from plataforma.evaluation.types import ClaimedFinding, IssueSnapshot, LogicalField, Mandate


class IssueNotFoundError(DomainError):
    pass


class Usage(Frozen):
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


OverlayFields = dict[LogicalField, str | None]
_OVERLAY = TypeAdapter(OverlayFields)


class SnapshotOverlay:
    """Campos escritos por propostas aplicadas no modo local (JIRA_ACCESS=snapshot): um YAML
    por issue, lido por cima dos snapshots. Existe para a demo e os testes de ponta a ponta;
    não finge ser o Jira."""

    def __init__(self, directory: Path):
        self._directory = directory

    def _path(self, issue_key: str) -> Path:
        return self._directory / f"{issue_key}.yaml"

    def fields(self, issue_key: str) -> OverlayFields:
        path = self._path(issue_key)
        if not path.is_file():
            return {}
        try:
            return _OVERLAY.validate_python(yaml.safe_load(path.read_text("utf-8")) or {})
        except (yaml.YAMLError, ValidationError) as exc:
            raise ConfigError(f"{path}: overlay inválido: {exc}") from exc

    def write(self, issue_key: str, field: LogicalField, value: str) -> None:
        """Troca o arquivo inteiro de uma vez: quem lê nunca vê um YAML pela metade."""
        fields = {**self.fields(issue_key), field: value}
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._path(issue_key)
        partial = path.with_suffix(".tmp")
        partial.write_text(yaml.safe_dump(fields, allow_unicode=True, sort_keys=True), "utf-8")
        os.replace(partial, path)


class SnapshotIssueSource:
    def __init__(self, snapshots: Iterable[IssueSnapshot], overlay: SnapshotOverlay | None = None):
        self._by_key = {snapshot.issue_key: snapshot for snapshot in snapshots}
        self._overlay = overlay

    def load(self, issue_key: str) -> IssueSnapshot:
        try:
            snapshot = self._by_key[issue_key]
        except KeyError as exc:
            raise IssueNotFoundError(f"issue {issue_key} não está nos snapshots") from exc
        written = self._overlay.fields(issue_key) if self._overlay else {}
        if not written:
            return snapshot
        return snapshot.model_copy(update={"fields": {**snapshot.fields, **written}})


def load_snapshot(path: Path) -> IssueSnapshot:
    try:
        return IssueSnapshot.model_validate(yaml.safe_load(path.read_text("utf-8")))
    except FileNotFoundError as exc:
        raise ConfigError(f"snapshot não encontrado: {path}") from exc
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"{path}: snapshot inválido: {exc}") from exc
