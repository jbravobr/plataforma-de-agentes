import hashlib
import re
from collections.abc import Iterable

from pydantic import ValidationError

from plataforma.domain import DomainError
from plataforma.evaluation.types import Mandate
from plataforma.jira.fields import FieldLayer
from plataforma.mandates.types import FieldChange, MandateDraft, MandateRecord

_ROVO_ID = re.compile(r"ROVO-(\d+)")


class IncompleteMandateError(DomainError):
    pass


class UnknownFieldError(DomainError):
    pass


def as_mandate(record: MandateRecord) -> Mandate:
    """O Mandate da versão. ValidationError se o conteúdo ainda está incompleto."""
    identity = {"id": record.id, "version": record.version, "status": record.status}
    return Mandate.model_validate({**record.body.model_dump(), **identity})


def draft_of(mandate: Mandate) -> MandateDraft:
    return MandateDraft.model_validate(mandate.model_dump(exclude={"id", "version", "status"}))


def unknown_fields(mandate: Mandate, layers: list[FieldLayer]) -> list[str]:
    """Campos lógicos que nenhuma camada do TOML mapeia para algum projeto do escopo."""
    projects = mandate.scope.projects
    known = {
        logical
        for layer in layers
        if layer.project is None or projects is None or layer.project in projects
        for logical in layer.fields
    }
    return [logical for logical in mandate.fields if logical not in known]


def complete(record: MandateRecord, layers: list[FieldLayer]) -> Mandate:
    """O que o submit exige: o Mandate completo e válido, com campos lógicos conhecidos."""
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
