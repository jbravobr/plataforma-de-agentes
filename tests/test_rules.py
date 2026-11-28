import pytest
from builders import mandate, snapshot
from pydantic import ValidationError

from plataforma.evaluation.rules import (
    check_evidence,
    normalize,
    overall,
    reconcile,
    split_unmapped,
)
from plataforma.evaluation.types import Absent, ClaimedFinding, Finding, Quote


def finding(status="fail", evidence=(), reason=None, mandate_id="ARQ-014"):
    return Finding(
        mandate_id=mandate_id,
        mandate_version=3,
        status=status,
        rationale="r",
        evidence=list(evidence),
        reason=reason,
    )


SNAP = snapshot(description="Precisamos   MIGRAR o banco.\nPorque o atual sai de suporte.",
                acceptance_criteria=None, summary="   ")


def test_normalize_casefolds_and_collapses_whitespace():
    assert normalize("  Olá\n\tMUNDO  ") == "olá mundo"


class TestCheckEvidence:
    def test_quote_inside_field_is_kept_ignoring_case_and_spaces(self):
        quote = Quote(field="description", excerpt="precisamos migrar o BANCO.")

        result = check_evidence(finding("fail", [quote]), SNAP)

        assert result.status == "fail"
        assert result.evidence == [quote]

    def test_fail_with_quote_not_in_field_becomes_invalid_evidence(self):
        quote = Quote(field="description", excerpt="trecho inventado")

        result = check_evidence(finding("fail", [quote]), SNAP)

        assert (result.status, result.reason) == ("inconclusive", "invalid_evidence")
        assert result.evidence == [quote]

    def test_quote_on_none_field_is_invalid(self):
        quote = Quote(field="acceptance_criteria", excerpt="x")

        result = check_evidence(finding("fail", [quote]), SNAP)

        assert result.reason == "invalid_evidence"

    def test_empty_excerpt_is_invalid(self):
        result = check_evidence(finding("fail", [Quote(field="description", excerpt="  ")]), SNAP)

        assert result.reason == "invalid_evidence"

    def test_absent_valid_when_field_none_or_blank(self):
        evidence = [Absent(field="acceptance_criteria"), Absent(field="summary")]

        result = check_evidence(finding("fail", evidence), SNAP)

        assert result.status == "fail"
        assert result.evidence == evidence

    def test_absent_invalid_when_field_has_text(self):
        result = check_evidence(finding("fail", [Absent(field="description")]), SNAP)

        assert result.reason == "invalid_evidence"

    def test_absent_invalid_when_field_unmapped(self):
        result = check_evidence(finding("fail", [Absent(field="nao_mapeado")]), SNAP)

        assert result.reason == "invalid_evidence"

    def test_fail_without_evidence_becomes_invalid_evidence(self):
        result = check_evidence(finding("fail", []), SNAP)

        assert (result.status, result.reason) == ("inconclusive", "invalid_evidence")

    def test_pass_without_evidence_stays_pass(self):
        result = check_evidence(finding("pass", []), SNAP)

        assert result.status == "pass"

    def test_pass_with_only_invalid_evidence_becomes_invalid_evidence(self):
        bad = Quote(field="description", excerpt="não está lá")

        result = check_evidence(finding("pass", [bad]), SNAP)

        assert result.reason == "invalid_evidence"

    def test_mixed_evidence_keeps_only_valid_items(self):
        good = Quote(field="description", excerpt="porque o atual sai de suporte")
        bad = Quote(field="description", excerpt="não está lá")

        result = check_evidence(finding("pass", [bad, good]), SNAP)

        assert result.status == "pass"
        assert result.evidence == [good]

    def test_inconclusive_is_untouched(self):
        original = finding("inconclusive", [], reason="model_inconclusive")

        assert check_evidence(original, SNAP) is original


def test_finding_rejects_reason_on_pass_and_missing_reason_on_inconclusive():
    with pytest.raises(ValidationError):
        finding("pass", reason="invalid_evidence")
    with pytest.raises(ValidationError):
        finding("inconclusive", reason=None)


class TestReconcile:
    mandates = [mandate("ARQ-014", version=3), mandate("ARQ-021", version=2)]

    def test_one_finding_per_mandate_in_mandate_order_with_versions(self):
        claims = [
            ClaimedFinding(mandate_id="ARQ-021", status="pass", rationale="ok"),
            ClaimedFinding(mandate_id="ARQ-014", status="fail", rationale="sem motivo"),
        ]

        findings, discarded = reconcile(self.mandates, claims)

        assert [(f.mandate_id, f.mandate_version, f.status) for f in findings] == [
            ("ARQ-014", 3, "fail"),
            ("ARQ-021", 2, "pass"),
        ]
        assert discarded == []

    def test_missing_mandate_becomes_missing_finding(self):
        claims = [ClaimedFinding(mandate_id="ARQ-014", status="pass", rationale="ok")]

        findings, _ = reconcile(self.mandates, claims)

        assert (findings[1].status, findings[1].reason) == ("inconclusive", "missing_finding")

    def test_extra_and_duplicate_claims_are_discarded_and_reported(self):
        claims = [
            ClaimedFinding(mandate_id="ARQ-014", status="pass", rationale="primeiro"),
            ClaimedFinding(mandate_id="ARQ-014", status="fail", rationale="repetido"),
            ClaimedFinding(mandate_id="ARQ-999", status="fail", rationale="inventado"),
            ClaimedFinding(mandate_id="ARQ-021", status="pass", rationale="ok"),
        ]

        findings, discarded = reconcile(self.mandates, claims)

        assert findings[0].rationale == "primeiro"
        assert discarded == ["ARQ-014", "ARQ-999"]

    def test_model_inconclusive_gets_reason(self):
        claims = [
            ClaimedFinding(mandate_id="ARQ-014", status="inconclusive", rationale="?"),
            ClaimedFinding(mandate_id="ARQ-021", status="pass", rationale="ok"),
        ]

        findings, _ = reconcile(self.mandates, claims)

        assert findings[0].reason == "model_inconclusive"


class TestOverall:
    mandatory = mandate("ARQ-014")
    other_mandatory = mandate("ARQ-021", fields=("acceptance_criteria",))
    guidance = mandate("GUI-001", severity="guidance")

    def test_no_mandatory_is_inconclusive_no_applicable(self):
        status = overall([finding("fail", mandate_id="GUI-001")], [self.guidance])

        assert status == ("inconclusive", "no_applicable_mandates")

    def test_no_mandates_at_all_is_inconclusive_no_applicable(self):
        assert overall([], []) == ("inconclusive", "no_applicable_mandates")

    def test_any_mandatory_fail_is_fail_even_with_inconclusive(self):
        findings = [
            finding("inconclusive", reason="field_unmapped", mandate_id="ARQ-014"),
            finding("fail", mandate_id="ARQ-021"),
        ]

        assert overall(findings, [self.mandatory, self.other_mandatory]) == ("fail", None)

    def test_mandatory_inconclusive_carries_first_reason(self):
        findings = [
            finding("pass", mandate_id="ARQ-014"),
            finding("inconclusive", reason="llm_refusal", mandate_id="ARQ-021"),
        ]

        status = overall(findings, [self.mandatory, self.other_mandatory])

        assert status == ("inconclusive", "llm_refusal")

    def test_all_mandatory_pass_is_pass_and_guidance_fail_is_ignored(self):
        findings = [finding("pass"), finding("fail", mandate_id="GUI-001")]

        assert overall(findings, [self.mandatory, self.guidance]) == ("pass", None)

    def test_mandatory_without_finding_counts_as_missing(self):
        assert overall([], [self.mandatory]) == ("inconclusive", "missing_finding")


def test_split_unmapped_sends_only_mandates_with_all_fields_mapped():
    snap = snapshot(description="texto", summary=None)
    needs_description = mandate("ARQ-014", fields=("description",), version=3)
    needs_criteria = mandate("ARQ-021", fields=("acceptance_criteria", "summary"), version=2)

    sendable, unmapped = split_unmapped([needs_description, needs_criteria], snap)

    assert sendable == [needs_description]
    assert len(unmapped) == 1
    assert unmapped[0].mandate_id == "ARQ-021"
    assert unmapped[0].mandate_version == 2
    assert (unmapped[0].status, unmapped[0].reason) == ("inconclusive", "field_unmapped")
    assert "acceptance_criteria" in unmapped[0].rationale
    assert "summary" not in unmapped[0].rationale
