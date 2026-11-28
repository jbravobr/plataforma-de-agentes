import difflib
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from plataforma.config import ConfigError, read_toml
from plataforma.domain import Frozen
from plataforma.evaluation.types import LogicalField


class FixedId(Frozen):
    id: str


FieldRef = str | FixedId


class JiraField(Frozen):
    id: str
    name: str


class FieldLayer(Frozen):
    """Uma camada do TOML: defaults (sem projeto), um projeto, ou um tipo dentro do projeto."""

    project: str | None = None
    issue_type: str | None = None
    fields: dict[LogicalField, FieldRef]


class ResolvedLayer(Frozen):
    project: str | None = None
    issue_type: str | None = None
    field_ids: dict[LogicalField, str]


class FieldConfigError(ConfigError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("mapeamento de campos inválido:\n" + "\n".join(problems))


def _location(layer: FieldLayer | ResolvedLayer) -> str:
    if layer.project is None:
        return "defaults"
    if layer.issue_type is None:
        return f"projects.{layer.project}"
    return f"projects.{layer.project}.issue_types.{layer.issue_type}"


def parse_fields_config(raw: dict[str, Any]) -> list[FieldLayer]:
    unknown = set(raw) - {"defaults", "projects"}
    if unknown:
        raise FieldConfigError([f"seção desconhecida: {name}" for name in sorted(unknown)])
    layers = [{"fields": raw.get("defaults", {})}]
    for project, table in raw.get("projects", {}).items():
        own = {key: value for key, value in table.items() if key != "issue_types"}
        layers.append({"project": project, "fields": own})
        for issue_type, fields in table.get("issue_types", {}).items():
            layers.append({"project": project, "issue_type": issue_type, "fields": fields})
    try:
        return [FieldLayer.model_validate(layer) for layer in layers]
    except ValidationError as exc:
        raise FieldConfigError([str(exc)]) from exc


def load_fields_config(path: Path) -> list[FieldLayer]:
    return parse_fields_config(read_toml(path))


def _candidates(name: str, catalog: list[JiraField]) -> str:
    names = sorted({field.name for field in catalog})
    folded = name.casefold()
    similar = [other for other in names if folded in other.casefold()]
    similar += difflib.get_close_matches(name, names, n=5, cutoff=0.6)
    unique = list(dict.fromkeys(similar))[:5]
    return ", ".join(repr(other) for other in unique) if unique else "nenhum parecido"


def _resolve_ref(ref: FieldRef, catalog: list[JiraField]) -> str:
    """Devolve o ID do campo ou lança ValueError com a explicação."""
    if isinstance(ref, FixedId):
        if any(field.id == ref.id for field in catalog):
            return ref.id
        raise ValueError(f"ID {ref.id!r} não existe no Jira")
    matches = [field for field in catalog if field.name == ref]
    if len(matches) == 1:
        return matches[0].id
    if not matches:
        candidates = _candidates(ref, catalog)
        raise ValueError(f"campo {ref!r} não existe no Jira; candidatos: {candidates}")
    options = ", ".join(f"{field.id} ({field.name})" for field in matches)
    raise ValueError(f"nome {ref!r} é ambíguo: {options}; fixe com {{ id = \"...\" }}")


def resolve_fields(layers: list[FieldLayer], catalog: list[JiraField]) -> list[ResolvedLayer]:
    problems: list[str] = []
    resolved: list[ResolvedLayer] = []
    for layer in layers:
        field_ids: dict[LogicalField, str] = {}
        for logical, ref in layer.fields.items():
            try:
                field_ids[logical] = _resolve_ref(ref, catalog)
            except ValueError as exc:
                problems.append(f"{_location(layer)}.{logical}: {exc}")
        resolved.append(
            ResolvedLayer(project=layer.project, issue_type=layer.issue_type, field_ids=field_ids)
        )
    if problems:
        raise FieldConfigError(problems)
    return resolved


def _rank(layer: ResolvedLayer, project: str, issue_type: str) -> int | None:
    if layer.project is None:
        return 0
    if layer.project != project:
        return None
    if layer.issue_type is None:
        return 1
    return 2 if layer.issue_type == issue_type else None


def field_ids_for(
    layers: list[ResolvedLayer], project: str, issue_type: str
) -> dict[LogicalField, str]:
    applicable = [
        (rank, layer)
        for layer in layers
        if (rank := _rank(layer, project, issue_type)) is not None
    ]
    merged: dict[LogicalField, str] = {}
    for _, layer in sorted(applicable, key=lambda pair: pair[0]):
        merged.update(layer.field_ids)
    return merged
