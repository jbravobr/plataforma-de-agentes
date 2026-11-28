import hashlib
import re
from collections.abc import Collection, Iterable, Mapping

from pydantic import ValidationError

from plataforma.domain import DomainError
from plataforma.evaluation.types import Mandate
from plataforma.jira.fields import FieldLayer
from plataforma.mandates.types import FieldChange, KnownField, MandateDraft, MandateRecord

_ROVO_ID = re.compile(r"ROVO-(\d+)")
MISSING = {
    "severity": "falta a severidade (Obrigatória ou Orientação)",
    "scope": "falta o escopo",
    "fields": "falta marcar ao menos um campo lógico",
    "agents": "falta marcar ao menos um agente",
    "valid_from": "falta a data de início da vigência (Válida desde)",
    "source": "falta a fonte",
    "owner": "falta a área responsável",
}
"""O que o submit exige além do rascunho, com os nomes da tela da regra. O rascunho já
valida o tipo de cada campo, então, no submit, o erro de um destes é ele faltar ou vir
vazio."""


class IncompleteMandateError(DomainError):
    pass


class UnknownFieldError(DomainError):
    pass


class UnknownAgentError(DomainError):
    pass


def as_mandate(record: MandateRecord) -> Mandate:
    """O Mandate da versão. ValidationError se o conteúdo ainda está incompleto."""
    identity = {"id": record.id, "version": record.version, "status": record.status}
    return Mandate.model_validate({**record.body.model_dump(), **identity})


def draft_of(mandate: Mandate) -> MandateDraft:
    return MandateDraft.model_validate(mandate.model_dump(exclude={"id", "version", "status"}))


def known_fields(layers: list[FieldLayer]) -> list[KnownField]:
    """Os campos lógicos do TOML e onde valem, em ordem de nome."""
    where: dict[str, set[str] | None] = {}
    for layer in layers:
        for logical in layer.fields:
            projects = where.setdefault(logical, set())
            if layer.project is None:
                where[logical] = None
            elif projects is not None:
                projects.add(layer.project)
    return [
        KnownField(field=logical, projects=None if projects is None else sorted(projects))
        for logical, projects in sorted(where.items())
    ]


def unknown_fields(
    mandate: Mandate, layers: list[FieldLayer], sections: Mapping[str, Collection[str]]
) -> list[str]:
    """Campos lógicos que algum agente da regra não lê. O agente gerador (`sections`, pelo id)
    lê as seções do artefato dele; o de avaliação, os campos que alguma camada do TOML mapeia
    para algum projeto do escopo."""
    scope = mandate.scope.projects
    mapped = {
        item.field
        for item in known_fields(layers)
        if item.projects is None or scope is None or set(item.projects) & set(scope)
    }
    readable = [sections.get(agent_id, mapped) for agent_id in mandate.agents]
    return [logical for logical in mandate.fields if not all(logical in r for r in readable)]


def check_agents(mandate: Mandate, known: Collection[str]) -> None:
    unknown = [agent_id for agent_id in mandate.agents if agent_id not in known]
    if unknown:
        raise UnknownAgentError(
            f"{mandate.id}: agente(s) fora de agents/: {', '.join(unknown)}"
        )


def complete(
    record: MandateRecord,
    layers: list[FieldLayer],
    agents: Collection[str],
    sections: Mapping[str, Collection[str]],
) -> Mandate:
    """O que o submit exige: o Mandate completo e válido, com agentes conhecidos e campos
    lógicos que cada agente da regra lê."""
    try:
        mandate = as_mandate(record)
    except ValidationError as exc:
        fields = dict.fromkeys(str(error["loc"][0]) for error in exc.errors())
        problems = "; ".join(MISSING.get(field, f"{field}: valor inválido") for field in fields)
        message = f"{record.id} v{record.version} incompleto: {problems}"
        raise IncompleteMandateError(message) from exc
    unknown = unknown_fields(mandate, layers, sections)
    if unknown:
        raise UnknownFieldError(
            "campo(s) lógico(s) que um agente da regra não lê (seção do artefato, no agente "
            f"gerador; mapeado em jira_fields.toml para o escopo, no de avaliação): "
            f"{', '.join(unknown)}"
        )
    check_agents(mandate, agents)
    return mandate


def diff(before: MandateRecord, after: MandateRecord) -> list[FieldChange]:
    """Os campos do conteúdo e os owners que mudaram entre duas versões."""
    old = {**before.body.model_dump(mode="json"), "owners": before.owners}
    new = {**after.body.model_dump(mode="json"), "owners": after.owners}
    return [
        FieldChange(field=name, before=old[name], after=new[name])
        for name in old
        if old[name] != new[name]
    ]


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def next_rovo_id(ids: Iterable[str]) -> str:
    numbers = [int(match.group(1)) for item in ids if (match := _ROVO_ID.fullmatch(item))]
    return f"ROVO-{max(numbers, default=0) + 1}"
