import re
from typing import NamedTuple

from plataforma.evaluation.ports import Claims
from plataforma.evaluation.rules import normalize
from plataforma.evaluation.types import (
    Absent,
    ClaimedFinding,
    IssueSnapshot,
    LogicalField,
    Mandate,
    Quote,
)


class Heuristic(NamedTuple):
    fail_markers: tuple[str, ...]
    pass_markers: tuple[str, ...] | None


HEURISTICS: dict[LogicalField, Heuristic] = {
    "description": Heuristic(
        fail_markers=(),
        pass_markers=(
            "porque",
            "motivação",
            "motivo",
            "para que",
            "objetivo",
            "because",
            "so that",
            "in order to",
        ),
    ),
    "acceptance_criteria": Heuristic(
        fail_markers=("funcionar bem", "rápido", "adequad", "fácil", "intuitiv", "melhor"),
        pass_markers=None,
    ),
}
DEFAULT = Heuristic(fail_markers=(), pass_markers=None)
HEURISTICS_BY_MANDATE: dict[str, Heuristic] = {
    "DOR-002": Heuristic(
        fail_markers=(), pass_markers=("para que", "so that", "benefici", "valor esperado")
    ),
    "DOR-003": Heuristic(fail_markers=(), pass_markers=("depend", "bloquead", "blocked by")),
    "DOR-004": Heuristic(
        fail_markers=("refatorar", "implementar", "endpoint", "tabela", "biblioteca", "script"),
        pass_markers=None,
    ),
    "DIA-003": Heuristic(
        fail_markers=(), pass_markers=("região", "region", "vpc", "sub-rede", "subnet")
    ),
    "DIA-004": Heuristic(
        fail_markers=(),
        pass_markers=("produção", "homologação", "desenvolvimento", "staging", "ambiente"),
    ),
    "ADR-001": Heuristic(
        fail_markers=(),
        pass_markers=(
            "porque", "motivo", "motivação", "problema", "precisa", "objetivo", "para que",
            "sai de suporte",
        ),  # fmt: skip
    ),
    "ADR-003": Heuristic(fail_markers=(), pass_markers=("custo", "risco", "esforço")),
    "DRP-001": Heuristic(
        fail_markers=(),
        pass_markers=("produção", "homologação", "ambiente", "região", "datacenter"),
    ),
    "DRP-004": Heuristic(fail_markers=(), pass_markers=("failover parcial", "failover completo")),
}
"""Pistas por regra, para duas regras no mesmo campo terem veredito próprio; regra sem
entrada usa as pistas do campo. As das regras dos agentes geradores (DIA, ADR, DRP) leem as
seções do artefato."""

_SEGMENT = re.compile(r"(?<=[.!?])\s+|\n+")


def _segment_with(text: str, markers: tuple[str, ...]) -> str | None:
    for segment in _SEGMENT.split(text):
        if any(marker in normalize(segment) for marker in markers):
            return segment.strip()
    return None


class HeuristicEvaluator:
    """Avaliador determinístico por palavras-chave, só para provar o encanamento sem rede."""

    model_alias = "fake-heuristica"
    prompt_version = "heuristica-v1"

    def evaluate(self, snapshot: IssueSnapshot, mandates: list[Mandate]) -> Claims:
        return Claims(findings=[self._judge(snapshot, mandate) for mandate in mandates])

    @staticmethod
    def _judge(snapshot: IssueSnapshot, mandate: Mandate) -> ClaimedFinding:
        field = mandate.fields[0]
        text = snapshot.fields.get(field)

        def claim(status, rationale, evidence) -> ClaimedFinding:
            return ClaimedFinding(
                mandate_id=mandate.id, status=status, rationale=rationale, evidence=[evidence]
            )

        if not text or not text.strip():
            return claim("fail", "campo vazio", Absent(field=field))
        heuristic = HEURISTICS_BY_MANDATE.get(mandate.id) or HEURISTICS.get(field, DEFAULT)
        first = _SEGMENT.split(text.strip())[0].strip()
        if bad := _segment_with(text, heuristic.fail_markers):
            return claim("fail", "termo vago", Quote(field=field, excerpt=bad))
        if heuristic.pass_markers is None:
            return claim("pass", "campo preenchido", Quote(field=field, excerpt=first))
        if good := _segment_with(text, heuristic.pass_markers):
            return claim("pass", "marcador encontrado", Quote(field=field, excerpt=good))
        return claim("fail", "nenhum marcador encontrado", Quote(field=field, excerpt=first))
