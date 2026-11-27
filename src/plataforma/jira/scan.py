import re
import unicodedata

from plataforma.jira.fields import JiraField

BUILTIN = {"summary": "summary", "description": "description"}


def _slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_") or "campo"


def _toml_ref(field: JiraField, catalog: list[JiraField]) -> str:
    if sum(other.name == field.name for other in catalog) > 1:
        return f'{{ id = "{field.id}" }}'
    escaped = field.name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def draft_toml(
    project: str, catalog: list[JiraField], fields_by_type: dict[str, list[JiraField]]
) -> str:
    """Rascunho de config/jira_fields.toml: built-ins mapeados, customizados comentados."""
    by_id = {field.id: field for field in catalog}
    lines = ["[defaults]"]
    for logical, field_id in BUILTIN.items():
        if field_id in by_id:
            lines.append(f"{logical} = {_toml_ref(by_id[field_id], catalog)}")
    custom: dict[str, JiraField] = {}
    types_by_field: dict[str, list[str]] = {}
    for issue_type, fields in fields_by_type.items():
        for field in fields:
            if field.id.startswith("customfield_"):
                custom[field.id] = field
                types_by_field.setdefault(field.id, []).append(issue_type)
    lines += ["", f"[projects.{project}]"]
    lines.append("# Descomente e renomeie a chave para o campo lógico usado pelos Mandates.")
    for field_id in sorted(custom):
        field, issue_types = custom[field_id], types_by_field[field_id]
        lines.append(
            f"# {_slug(field.name)} = {_toml_ref(field, catalog)}"
            f"  # {field.id}; tipos: {', '.join(sorted(issue_types))}"
        )
    return "\n".join(lines) + "\n"
