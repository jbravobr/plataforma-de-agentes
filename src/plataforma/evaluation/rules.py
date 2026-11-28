from plataforma.evaluation.types import (
    Absent,
    ClaimedFinding,
    Evidence,
    Finding,
    FindingStatus,
    InconclusiveReason,
    IssueSnapshot,
    Mandate,
    Quote,
)


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def evidence_is_valid(evidence: Evidence, snapshot: IssueSnapshot) -> bool:
    value = snapshot.fields.get(evidence.field)
    match evidence:
        case Quote(excerpt=excerpt):
            needle = normalize(excerpt)
            return bool(needle) and value is not None and needle in normalize(value)
        case Absent():
            return evidence.field in snapshot.fields and not (value or "").strip()


def check_evidence(finding: Finding, snapshot: IssueSnapshot) -> Finding:
    if finding.status == "inconclusive":
        return finding
    valid = [item for item in finding.evidence if evidence_is_valid(item, snapshot)]
    if valid or (finding.status == "pass" and not finding.evidence):
        return finding.model_copy(update={"evidence": valid})
    return Finding(
        mandate_id=finding.mandate_id,
        mandate_version=finding.mandate_version,
        status="inconclusive",
        rationale=finding.rationale,
        evidence=finding.evidence,
        reason="invalid_evidence",
    )


def inconclusive(mandate: Mandate, reason: InconclusiveReason, rationale: str) -> Finding:
    return Finding(
        mandate_id=mandate.id,
        mandate_version=mandate.version,
        status="inconclusive",
        rationale=rationale,
        reason=reason,
    )


def split_unmapped(
    mandates: list[Mandate], snapshot: IssueSnapshot
) -> tuple[list[Mandate], list[Finding]]:
    sendable: list[Mandate] = []
    unmapped: list[Finding] = []
    for mandate in mandates:
        missing = [name for name in mandate.fields if name not in snapshot.fields]
        if missing:
            rationale = (
                f"campo(s) sem mapeamento para {snapshot.project}/{snapshot.issue_type}: "
                + ", ".join(missing)
            )
            unmapped.append(inconclusive(mandate, "field_unmapped", rationale))
        else:
            sendable.append(mandate)
    return sendable, unmapped


def _from_claim(mandate: Mandate, claim: ClaimedFinding) -> Finding:
    return Finding(
        mandate_id=mandate.id,
        mandate_version=mandate.version,
        status=claim.status,
        rationale=claim.rationale,
        evidence=claim.evidence,
        reason="model_inconclusive" if claim.status == "inconclusive" else None,
    )


def reconcile(
    mandates: list[Mandate], claims: list[ClaimedFinding]
) -> tuple[list[Finding], list[str]]:
    """Um finding por mandate; devolve também os mandate_id descartados (extras e repetidos)."""
    first_claim: dict[str, ClaimedFinding] = {}
    discarded: list[str] = []
    expected = {mandate.id for mandate in mandates}
    for claim in claims:
        if claim.mandate_id in expected and claim.mandate_id not in first_claim:
            first_claim[claim.mandate_id] = claim
        else:
            discarded.append(claim.mandate_id)
    findings = [
        _from_claim(mandate, first_claim[mandate.id])
        if mandate.id in first_claim
        else inconclusive(mandate, "missing_finding", "o avaliador não devolveu finding")
        for mandate in mandates
    ]
    return findings, discarded


def overall(
    findings: list[Finding], mandates: list[Mandate]
) -> tuple[FindingStatus, InconclusiveReason | None]:
    mandatory = [mandate for mandate in mandates if mandate.severity == "mandatory"]
    if not mandatory:
        return "inconclusive", "no_applicable_mandates"
    by_id = {finding.mandate_id: finding for finding in findings}
    decisive = [
        by_id.get(mandate.id)
        or inconclusive(mandate, "missing_finding", "o avaliador não devolveu finding")
        for mandate in mandatory
    ]
    if any(finding.status == "fail" for finding in decisive):
        return "fail", None
    pending = [finding for finding in decisive if finding.status == "inconclusive"]
    if pending:
        return "inconclusive", pending[0].reason
    return "pass", None
