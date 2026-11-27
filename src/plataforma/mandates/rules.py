import hashlib
import re
from collections.abc import Collection, Iterable

from pydantic import ValidationError

from plataforma.domain import DomainError
from plataforma.evaluation.types import Mandate
from plataforma.jira.fields import FieldLayer
from plataforma.mandates.types import FieldChange, KnownField, MandateDraft, MandateRecord

_ROVO_ID = re.compile(r"ROVO-(\d+)")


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


def unknown_fields(mandate: Mandate, layers: list[FieldLayer]) -> list[str]:
    """Campos lógicos que nenhuma camada do TOML mapeia para algum projeto do escopo."""
    scope = mandate.scope.projects
    known = {
        item.field
        for item in known_fields(layers)
        if item.projects is None or scope is None or set(item.projects) & set(scope)
    }
    return [logical for logical in mandate.fields if logical not in known]


def check_agents(mandate: Mandate, known: Collection[str]) -> None:
    unknown = [agent_id for agent_id in mandate.agents if agent_id not in known]
    if unknown:
        raise UnknownAgentError(
            f"{mandate.id}: agente(s) fora de agents/: {', '.join(unknown)}"
        )


def complete(record: MandateRecord, layers: list[FieldLayer], agents: Collection[str]) -> Mandate:
    """O que o submit exige: o Mandate completo e válido, com campos lógicos e agentes
    conhecidos."""
    try:
        mandate = as_mandate(record)
    except ValidationError as exc:
        problems = ", ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        message = f"{record.id} v{record.version} incompleto: {problems}"
        raise IncompleteMandateError(message) from exc
    unknown = unknown_fields(mandate, layers)
    if unknown:
        raise UnknownFieldError(
            f"campo(s) lógico(s) sem mapeamento em jira_fields.toml para o escopo: "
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
