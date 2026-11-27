from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import yaml
from pydantic import Field, ValidationError

from plataforma.config import ConfigError
from plataforma.domain import Frozen
from plataforma.evaluation.types import FindingStatus, IssueSnapshot
from plataforma.gabarito.types import (
    Case,
    CaseSource,
    CaseStatus,
    Critique,
    GenerationCase,
    Label,
    Suite,
)


class BundleLabel(Frozen):
    id: str | None = None
    mandate_id: str
    mandate_version: int
    verdict: FindingStatus
    rationale: str
    author: str
    created_at: datetime | None = None
    supersedes: str | None = None


class BundleCase(Frozen):
    id: str
    snapshot: IssueSnapshot
    generation: GenerationCase | None = None
    source: CaseSource = CaseSource(kind="import")
    tags: list[str] = Field(default_factory=list)
    status: CaseStatus = "proposed"
    created_by: str
    created_at: datetime
    labels: list[BundleLabel] = Field(default_factory=list)


class Bundle(Frozen):
    """Formato YAML de um gabarito: semente e revisão em Git."""

    suite: Suite
    cases: list[BundleCase] = Field(default_factory=list)
    critiques: list[Critique] = Field(default_factory=list)


def _label_id(case_id: str, label: BundleLabel, created_at: datetime) -> str:
    key = f"{case_id}|{label.mandate_id}|{label.author}|{created_at.isoformat()}|{label.verdict}"
    return uuid5(NAMESPACE_URL, key).hex[:12]


def unpack(bundle: Bundle) -> tuple[list[Case], list[Label]]:
    cases: list[Case] = []
    labels: list[Label] = []
    for item in bundle.cases:
        cases.append(
            Case(
                suite_id=bundle.suite.id,
                **item.model_dump(exclude={"labels", "snapshot", "source"}),
                snapshot=item.snapshot,
                source=item.source,
            )
        )
        for label in item.labels:
            created_at = label.created_at or item.created_at
            labels.append(
                Label(
                    **label.model_dump(exclude={"id", "created_at"}),
                    id=label.id or _label_id(item.id, label, created_at),
                    case_id=item.id,
                    created_at=created_at,
                )
            )
    return cases, labels


def pack(suite: Suite, cases: list[Case], labels: list[Label], critiques: list[Critique]) -> Bundle:
    by_case: dict[str, list[BundleLabel]] = {}
    for label in labels:
        by_case.setdefault(label.case_id, []).append(
            BundleLabel.model_validate(label.model_dump(exclude={"case_id"}))
        )
    return Bundle(
        suite=suite,
        cases=[
            BundleCase(
                **case.model_dump(exclude={"suite_id", "snapshot", "source"}),
                snapshot=case.snapshot,
                source=case.source,
                labels=by_case.get(case.id, []),
            )
            for case in cases
        ],
        critiques=critiques,
    )


def load_bundle(path: Path) -> Bundle:
    try:
        return Bundle.model_validate(yaml.safe_load(path.read_text("utf-8")))
    except FileNotFoundError as exc:
        raise ConfigError(f"arquivo não encontrado: {path}") from exc
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"{path}: gabarito inválido: {exc}") from exc


def dump_bundle(bundle: Bundle) -> str:
    return yaml.safe_dump(
        bundle.model_dump(mode="json"), allow_unicode=True, sort_keys=False, width=100
    )
