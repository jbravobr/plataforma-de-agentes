import json
from pathlib import Path

import pytest
from builders import mandate, snapshot
from typer.testing import CliRunner

from plataforma.cli import app
from plataforma.evaluation.heuristic import HeuristicEvaluator
from plataforma.evaluation.types import Absent, Quote

ROOT = Path(__file__).resolve().parents[1]
ARQ_014 = mandate("ARQ-014")
ARQ_021 = mandate("ARQ-021", fields=("acceptance_criteria",))


@pytest.mark.parametrize(
    ("fields", "status", "evidence"),
    [
        (
            {"description": "Migrar o banco."},
            "fail",
            Quote(field="description", excerpt="Migrar o banco."),
        ),
        (
            {"description": "Migrar o banco. Motivo: o suporte acaba."},
            "pass",
            Quote(field="description", excerpt="Motivo: o suporte acaba."),
        ),
        ({"description": None}, "fail", Absent(field="description")),
    ],
)
def test_description_heuristic(fields, status, evidence):
    result = HeuristicEvaluator().evaluate(snapshot(**fields), [ARQ_014])

    assert result.findings[0].status == status
    assert result.findings[0].evidence == [evidence]


@pytest.mark.parametrize(
    ("criteria", "status"),
    [("Deve funcionar bem.", "fail"), ("Latência p95 < 200 ms.", "pass"), ("  ", "fail")],
)
def test_acceptance_criteria_heuristic(criteria, status):
    result = HeuristicEvaluator().evaluate(snapshot(acceptance_criteria=criteria), [ARQ_021])

    assert result.findings[0].status == status


def test_cli_evaluate_with_snapshot_and_fake(tmp_path, monkeypatch):
    path = tmp_path / "psr-431.yaml"
    path.write_text(
        "issue_key: PSR-431\nproject: PSR\nissue_type: Story\n"
        "fields:\n  description: Precisamos migrar o banco.\n  acceptance_criteria: null\n"
        "fetched_at: 2026-11-27T12:00:00Z\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(ROOT)

    result = CliRunner().invoke(app, ["evaluate", "PSR-431", "--snapshot", str(path), "--fake"])

    assert result.exit_code == 0, result.output
    evaluation = json.loads(result.output)
    assert evaluation["overall"] == "fail"
    assert [f["mandate_id"] for f in evaluation["findings"]] == ["ARQ-014", "ARQ-021"]


def test_cli_evaluate_without_llm_key_exits_2(tmp_path, monkeypatch):
    path = tmp_path / "s.yaml"
    path.write_text(
        "issue_key: PSR-1\nproject: PSR\nissue_type: Story\nfields: {description: x}\n"
        "fetched_at: 2026-11-27T12:00:00Z\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    result = CliRunner().invoke(app, ["evaluate", "PSR-1", "--snapshot", str(path)])

    assert result.exit_code == 2
    assert "LLM_API_KEY" in result.output
