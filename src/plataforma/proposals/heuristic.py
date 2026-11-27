from plataforma.evaluation.types import Finding, IssueSnapshot, Mandate
from plataforma.proposals.types import Draft


class HeuristicProposer:
    """Proponente determinístico, só local: acrescenta ao valor atual um bloco que cita a
    regra. Prova o encanamento sem rede; o texto não pretende ser uma boa correção."""

    model_alias = "fake-heuristica"
    prompt_version = "proposta-heuristica-v1"

    def propose(self, snapshot: IssueSnapshot, mandate: Mandate, finding: Finding) -> Draft:
        mapped = [name for name in mandate.fields if name in snapshot.fields]
        field = (mapped or mandate.fields)[0]
        current = (snapshot.fields.get(field) or "").strip()
        block = f"Ajuste para {mandate.id} ({mandate.title}): objetivo e motivação a detalhar."
        return Draft(
            logical_field=field,
            value=f"{current}\n\n{block}" if current else block,
            rationale=f"acrescenta o que {mandate.id} pede: {finding.rationale}",
        )
