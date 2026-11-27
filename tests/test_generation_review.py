"""As regras do agente gerador sobre as seções do artefato: mesmo avaliador e mesmas regras
de evidência da avaliação de issue."""

from builders import TODAY, mandate, snapshot

from plataforma.evaluation.heuristic import HEURISTICS_BY_MANDATE, Heuristic, HeuristicEvaluator
from plataforma.generation.fake import NoteArtifact
from plataforma.generation.graph import artifact_id, page_title, review

ISSUE = snapshot("PSR-431", summary="Migrar banco", description="Precisamos migrar.")
ARTIFACT = NoteArtifact(
    issue_key="PSR-431", resumo="Migrar banco", contexto="Postgres 12", fontes=[]
)


def test_rules_judge_the_sections_of_the_artifact_and_a_fail_is_only_a_finding(monkeypatch):
    monkeypatch.setitem(
        HEURISTICS_BY_MANDATE, "GEN-002", Heuristic(fail_markers=("postgres",), pass_markers=None)
    )
    rules = [
        mandate("GEN-001", fields=("resumo",), agents=("gerador_teste",)),
        mandate("GEN-002", fields=("contexto",), agents=("gerador_teste",)),
        mandate("GEN-003", fields=("decisao",), agents=("gerador_teste",)),
        mandate("GEN-004", fields=("resumo",), agents=("gerador_teste",), projects=["OUTRO"]),
    ]

    findings = review(ARTIFACT, ISSUE, HeuristicEvaluator(), rules, TODAY)

    assert [(f.mandate_id, f.status, f.reason) for f in findings] == [
        ("GEN-001", "pass", None),
        ("GEN-002", "fail", None),
        ("GEN-003", "inconclusive", "field_unmapped"),
    ]
    assert findings[1].evidence[0].excerpt == "Postgres 12"


def test_title_and_artifact_id_are_deterministic():
    assert page_title(ISSUE, "ADR") == "[PSR-431] ADR — Migrar banco"
    assert page_title(snapshot("PSR-2", summary=None), "Nota") == "[PSR-2] Nota"
    assert artifact_id("adr_writer", "PSR-2", "adr") == "adr_writer:PSR-2:adr"
