import logging

import pytest
from builders import TODAY, mandate, snapshot

from plataforma.evaluation.graph import build_graph, run_evaluation
from plataforma.evaluation.ports import (
    Claims,
    EvaluatorFailure,
    IssueNotFoundError,
    SnapshotIssueSource,
)
from plataforma.evaluation.types import (
    Absent,
    ClaimedFinding,
    Evaluation,
    IssueSnapshot,
    Mandate,
    Quote,
)

ARQ_014 = mandate("ARQ-014", version=3, projects=["PSR"], issue_types=["Story"])
ARQ_021 = mandate(
    "ARQ-021",
    version=2,
    fields=("acceptance_criteria",),
    projects=["PSR"],
    issue_types=["Story"],
)
CATALOG = [ARQ_014, ARQ_021]


class ScriptedEvaluator:
    model_alias = "roteiro"
    prompt_version = "roteiro-v1"

    def __init__(self, result):
        self.result = result
        self.calls: list[list[str]] = []

    def evaluate(self, snap: IssueSnapshot, mandates: list[Mandate]):
        self.calls.append([m.id for m in mandates])
        return self.result


def run(snap, evaluator):
    return run_evaluation(
        snap.issue_key,
        source=SnapshotIssueSource([snap]),
        evaluator=evaluator,
        catalog=CATALOG,
        today=TODAY,
    )


PSR_431 = snapshot(
    "PSR-431",
    summary="Precisamos migrar o banco.",
    description="Precisamos migrar o banco.",
    acceptance_criteria=None,
)


def claim(mandate_id, status, *evidence):
    return ClaimedFinding(
        mandate_id=mandate_id, status=status, rationale="r", evidence=list(evidence)
    )


def test_pdf_example_fails_with_verified_evidence():
    evaluator = ScriptedEvaluator(
        Claims(
            findings=[
                claim("ARQ-014", "fail", Quote(field="description", excerpt="Precisamos migrar")),
                claim("ARQ-021", "fail", Absent(field="acceptance_criteria")),
            ]
        )
    )

    evaluation = run(PSR_431, evaluator)

    assert (evaluation.overall, evaluation.overall_reason) == ("fail", None)
    assert [(f.mandate_id, f.status) for f in evaluation.findings] == [
        ("ARQ-014", "fail"),
        ("ARQ-021", "fail"),
    ]
    assert evaluation.mandates_used == [("ARQ-014", 3), ("ARQ-021", 2)]
    assert (evaluation.model_alias, evaluation.prompt_version) == ("roteiro", "roteiro-v1")
    assert evaluation.snapshot_hash == PSR_431.content_hash()
    assert evaluator.calls == [["ARQ-014", "ARQ-021"]]


def test_invented_quote_becomes_invalid_evidence_and_overall_inconclusive():
    evaluator = ScriptedEvaluator(
        Claims(
            findings=[
                claim("ARQ-014", "pass", Quote(field="description", excerpt="porque o custo")),
                claim("ARQ-021", "pass"),
            ]
        )
    )

    evaluation = run(PSR_431, evaluator)

    assert evaluation.findings[0].reason == "invalid_evidence"
    assert (evaluation.overall, evaluation.overall_reason) == ("inconclusive", "invalid_evidence")


def test_unmapped_field_is_not_sent_and_becomes_field_unmapped():
    snap = snapshot("PSR-7", description="Migrar porque o suporte acaba.")
    evaluator = ScriptedEvaluator(
        Claims(findings=[claim("ARQ-014", "pass", Quote(field="description", excerpt="porque"))])
    )

    evaluation = run(snap, evaluator)

    assert evaluator.calls == [["ARQ-014"]]
    assert [(f.mandate_id, f.status, f.reason) for f in evaluation.findings] == [
        ("ARQ-014", "pass", None),
        ("ARQ-021", "inconclusive", "field_unmapped"),
    ]
    assert evaluation.overall_reason == "field_unmapped"


def test_no_applicable_mandate_skips_evaluator():
    snap = snapshot("PSR-8", issue_type="Epic", description="x", acceptance_criteria="y")
    evaluator = ScriptedEvaluator(Claims(findings=[]))

    evaluation = run(snap, evaluator)

    assert evaluator.calls == []
    assert evaluation.findings == []
    assert (evaluation.overall, evaluation.overall_reason) == (
        "inconclusive",
        "no_applicable_mandates",
    )


@pytest.mark.parametrize("reason", ["invalid_llm_output", "llm_refusal"])
def test_evaluator_failure_marks_every_sent_mandate(reason):
    evaluator = ScriptedEvaluator(EvaluatorFailure(reason=reason, detail="d"))

    evaluation = run(PSR_431, evaluator)

    assert {(f.status, f.reason) for f in evaluation.findings} == {("inconclusive", reason)}
    assert evaluation.overall_reason == reason


def test_extra_claims_are_discarded_and_logged(caplog):
    evaluator = ScriptedEvaluator(
        Claims(
            findings=[
                claim("ARQ-014", "fail", Quote(field="description", excerpt="migrar o banco")),
                claim("ARQ-999", "fail", Quote(field="description", excerpt="migrar")),
            ]
        )
    )

    with caplog.at_level(logging.WARNING):
        evaluation = run(PSR_431, evaluator)

    assert "ARQ-999" in caplog.text
    assert evaluation.findings[1].reason == "missing_finding"


def test_unknown_issue_raises_domain_error():
    with pytest.raises(IssueNotFoundError):
        run_evaluation(
            "PSR-404",
            source=SnapshotIssueSource([PSR_431]),
            evaluator=ScriptedEvaluator(Claims(findings=[])),
            catalog=CATALOG,
            today=TODAY,
        )


def test_checkpoint_restores_typed_state():
    graph = build_graph(
        SnapshotIssueSource([PSR_431]), ScriptedEvaluator(Claims(findings=[])), CATALOG, TODAY
    )
    config = {"configurable": {"thread_id": "t-1"}}
    graph.invoke({"issue_key": "PSR-431"}, config=config)

    values = graph.get_state(config).values

    assert isinstance(values["snapshot"], IssueSnapshot)
    assert isinstance(values["applicable"][0], Mandate)
    assert isinstance(values["evaluation"], Evaluation)
