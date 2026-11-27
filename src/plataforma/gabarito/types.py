from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, JsonValue, model_validator

from plataforma.domain import Frozen
from plataforma.evaluation.types import Finding, FindingStatus, IssueSnapshot
from plataforma.generation.types import ContextPage

SuiteStatus = Literal["draft", "active", "archived"]
CaseStatus = Literal["proposed", "accepted", "retired", "rejected"]
CaseEvent = Literal["accept", "reject", "retire", "reopen"]
CaseSourceKind = Literal["manual", "run_feedback", "import"]
CritiqueTarget = Literal["suite", "case", "label", "mandate"]
CritiqueKind = Literal[
    "label_wrong",
    "snapshot_insufficient",
    "mandate_ambiguous",
    "case_irrelevant",
    "threshold_wrong",
    "other",
]
CritiqueStatus = Literal["open", "accepted", "rejected"]
Outcome = Literal[
    "correct", "false_fail", "false_pass", "inconclusive", "invalid_evidence", "excluded"
]
OUTCOMES: tuple[Outcome, ...] = (
    "correct",
    "false_fail",
    "false_pass",
    "inconclusive",
    "invalid_evidence",
    "excluded",
)

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]*$", max_length=100)]
Rate = Annotated[float, Field(ge=0.0, le=1.0)]


class Thresholds(Frozen):
    max_false_fail_rate: Rate
    max_false_pass_rate: Rate
    max_inconclusive_rate: Rate
    max_invalid_evidence_rate: Rate = 0.0
    min_cases: int = Field(ge=0)


class Suite(Frozen):
    id: Slug
    name: str
    agent_id: str
    description: str = ""
    owners: list[str] = Field(min_length=1)
    mandate_ids: list[str] = Field(min_length=1)
    thresholds: Thresholds
    status: SuiteStatus = "draft"


class CaseSource(Frozen):
    kind: CaseSourceKind
    ref: str | None = None


class GenerationCase(Frozen):
    """O resto da entrada de um agente gerador: as páginas do Confluence em texto e as
    opções. Os rótulos do caso são sobre o artefato gerado a partir disso e da issue."""

    pages: list[ContextPage] = Field(default_factory=list)
    options: dict[str, JsonValue] = Field(default_factory=dict)


class Case(Frozen):
    id: str
    suite_id: str
    snapshot: IssueSnapshot
    generation: GenerationCase | None = None
    source: CaseSource
    tags: list[str] = Field(default_factory=list)
    status: CaseStatus
    created_by: str
    created_at: datetime


class Label(Frozen):
    id: str
    case_id: str
    mandate_id: str
    mandate_version: int
    verdict: FindingStatus
    rationale: str
    author: str
    created_at: datetime
    supersedes: str | None = None


class Critique(Frozen):
    id: str
    suite_id: str
    target: CritiqueTarget
    target_id: str
    kind: CritiqueKind
    body: str
    proposed_verdict: FindingStatus | None = None
    author: str
    status: CritiqueStatus = "open"
    resolution_note: str | None = None
    resolved_by: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None

    @model_validator(mode="after")
    def _resolution_matches_status(self) -> "Critique":
        resolution = (self.resolution_note, self.resolved_by, self.resolved_at)
        if (self.status == "open") != all(value is None for value in resolution):
            raise ValueError("crítica aberta não tem resolução; resolvida exige nota, autor e data")
        return self


class Agreed(Frozen):
    kind: Literal["agreed"] = "agreed"
    verdict: FindingStatus


class Disputed(Frozen):
    kind: Literal["disputed"] = "disputed"
    votes: dict[str, FindingStatus]


class Unlabeled(Frozen):
    kind: Literal["unlabeled"] = "unlabeled"


class Stale(Frozen):
    """Os rótulos vigentes são de outras versões do Mandate: o caso pede rotular de novo."""

    kind: Literal["stale"] = "stale"
    versions: list[int]


Consensus = Annotated[Agreed | Disputed | Unlabeled | Stale, Field(discriminator="kind")]


class CaseResult(Frozen):
    case_id: str
    mandate_id: str
    expected: Consensus
    predicted: Finding
    outcome: Outcome


class OutcomeStats(Frozen):
    total: int
    scored: int
    counts: dict[Outcome, int]
    rates: dict[Outcome, float]


class GateCheck(Frozen):
    name: str
    value: float
    operator: Literal["<=", ">="]
    limit: float
    passed: bool


class Gate(Frozen):
    passed: bool
    checks: list[GateCheck]


class Regression(Frozen):
    case_id: str
    mandate_id: str
    before: Outcome
    after: Outcome


class Metrics(Frozen):
    suite: OutcomeStats
    by_mandate: dict[str, OutcomeStats]
    cases_scored: int
    gate: Gate
    regressions: list[Regression]


class EvalRun(Frozen):
    id: str
    suite_id: str
    started_at: datetime
    model_alias: str
    prompt_version: str
    mandate_versions: dict[str, int]
    git_sha: str | None = None
    results: list[CaseResult]
    metrics: Metrics


class MandateAgreement(Frozen):
    mandate_id: str
    cases_with_multiple_authors: int
    agreement_rate: float | None
    disputed: list[str]


class AgreementReport(Frozen):
    suite_id: str
    mandates: list[MandateAgreement]
