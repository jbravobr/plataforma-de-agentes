import hashlib
import json
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from plataforma.domain import Frozen

LogicalField = str
Severity = Literal["mandatory", "guidance"]
MandateStatus = Literal["draft", "review", "approved", "retired"]
FindingStatus = Literal["pass", "fail", "inconclusive"]
InconclusiveReason = Literal[
    "field_unmapped",
    "invalid_evidence",
    "invalid_llm_output",
    "llm_refusal",
    "missing_finding",
    "no_applicable_mandates",
    "model_inconclusive",
]


class IssueSnapshot(Frozen):
    """Campos já convertidos para texto plano.

    Chave presente com valor None: campo mapeado, mas vazio na issue.
    Chave ausente: campo lógico não mapeado para este projeto/tipo.
    """

    issue_key: str
    project: str
    issue_type: str
    fields: dict[LogicalField, str | None]
    fetched_at: datetime

    def content_hash(self) -> str:
        content = self.model_dump(mode="json", exclude={"fetched_at"})
        canonical = json.dumps(content, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class MandateScope(Frozen):
    projects: list[str] | None = None
    issue_types: list[str] | None = None


class Mandate(Frozen):
    id: str
    version: int = Field(ge=1)
    title: str
    text: str
    severity: Severity
    scope: MandateScope
    fields: list[LogicalField] = Field(min_length=1)
    status: MandateStatus
    valid_from: date
    valid_to: date | None = None
    source: str
    owner: str
    example: bool = False


class Quote(Frozen):
    kind: Literal["quote"] = "quote"
    field: LogicalField
    excerpt: str


class Absent(Frozen):
    kind: Literal["absent"] = "absent"
    field: LogicalField


Evidence = Annotated[Quote | Absent, Field(discriminator="kind")]


class ClaimedFinding(Frozen):
    """O que o avaliador afirma, antes de o servidor conferir."""

    mandate_id: str
    status: FindingStatus
    rationale: str
    evidence: list[Evidence] = Field(default_factory=list)


class Finding(Frozen):
    mandate_id: str
    mandate_version: int
    status: FindingStatus
    rationale: str
    evidence: list[Evidence] = Field(default_factory=list)
    reason: InconclusiveReason | None = None

    @model_validator(mode="after")
    def _reason_only_when_inconclusive(self) -> "Finding":
        if (self.status == "inconclusive") != (self.reason is not None):
            raise ValueError("reason é obrigatório em inconclusive e proibido nos demais")
        return self


class Evaluation(Frozen):
    issue_key: str
    overall: FindingStatus
    overall_reason: InconclusiveReason | None
    findings: list[Finding]
    mandates_used: list[tuple[str, int]]
    model_alias: str
    prompt_version: str
    snapshot_hash: str
