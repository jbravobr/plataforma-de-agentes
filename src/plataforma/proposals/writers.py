from collections.abc import Callable, Mapping
from functools import cached_property
from typing import Any

from pydantic import JsonValue

from plataforma.evaluation.ports import SnapshotIssueSource, SnapshotOverlay
from plataforma.evaluation.types import IssueSnapshot, LogicalField
from plataforma.jira.access import API, JiraAccess, JiraClient, JiraError
from plataforma.jira.adf import text_to_adf
from plataforma.jira.fields import FieldLayer, JiraField, field_ids_for, resolve_fields
from plataforma.proposals.ports import WriteForbiddenError, WriteRejectedError
from plataforma.proposals.types import FieldKind


class SnapshotFieldWriter:
    """JIRA_ACCESS=snapshot (só local): escreve no overlay que a fonte de snapshots lê por cima
    dos YAML. O campo do Jira é o próprio campo lógico, e o valor bruto é a string."""

    def __init__(self, source: SnapshotIssueSource, overlay: SnapshotOverlay):
        self._source = source
        self._overlay = overlay

    def field(self, snapshot: IssueSnapshot, logical: LogicalField) -> JiraField | None:
        return JiraField(id=logical, name=logical) if logical in snapshot.fields else None

    def read(self, issue_key: str, field_id: str) -> JsonValue:
        return self._source.load(issue_key).fields.get(field_id)

    def kind(self, issue_key: str, field_id: str) -> FieldKind | None:
        return "plain_text" if field_id in self._source.load(issue_key).fields else None

    def write(self, issue_key: str, field_id: str, text: str) -> None:
        self._overlay.write(issue_key, field_id, text)


TEXTAREA = "com.atlassian.jira.plugin.system.customfieldtypes:textarea"
RICH_SYSTEM_FIELDS = {"description", "environment"}
VALUE_OF: dict[FieldKind, Callable[[str], JsonValue]] = {
    "rich_text": text_to_adf,
    "plain_text": str,
}
PUT_ERRORS: dict[int, type[JiraError]] = {400: WriteRejectedError, 403: WriteForbiddenError}


def field_kind(meta: Mapping[str, Any] | None) -> FieldKind | None:
    """Como o campo aceita escrita, pela entrada dele no editmeta: texto longo (textarea e os
    campos de sistema ricos) vai em ADF, texto curto vai como string, outro tipo a plataforma
    não escreve. Fora do editmeta: None, a pessoa não pode editá-lo."""
    if meta is None:
        return None
    schema = meta.get("schema", {})
    if schema.get("type") != "string":
        return "unsupported"
    if schema.get("custom") == TEXTAREA or schema.get("system") in RICH_SYSTEM_FIELDS:
        return "rich_text"
    return "plain_text"


class JiraFieldWriter:
    """Lê o valor bruto, consulta o editmeta e faz o PUT no Jira com o acesso de uma pessoa:
    na proposta, o de quem pede; na escrita, o de quem aprovou. O campo lógico vira campo do
    Jira pelo mapeamento de config/jira_fields.toml, resolvido no catálogo que a pessoa vê."""

    def __init__(self, access: JiraAccess, fields: list[FieldLayer]):
        self._access = access
        self._jira = JiraClient(access)
        self._fields = fields

    @cached_property
    def _catalog(self) -> list[JiraField]:
        return self._jira.list_fields()

    def field(self, snapshot: IssueSnapshot, logical: LogicalField) -> JiraField | None:
        layers = resolve_fields(self._fields, self._catalog)
        field_id = field_ids_for(layers, snapshot.project, snapshot.issue_type).get(logical)
        return next((field for field in self._catalog if field.id == field_id), None)

    def read(self, issue_key: str, field_id: str) -> JsonValue:
        return self._jira.get_issue(issue_key, [field_id])["fields"].get(field_id)

    def kind(self, issue_key: str, field_id: str) -> FieldKind | None:
        return field_kind(self._jira.edit_meta(issue_key).get(field_id))

    def write(self, issue_key: str, field_id: str, text: str) -> None:
        """PUT do valor inteiro, no formato que o editmeta de quem escreve pede."""
        kind = self.kind(issue_key, field_id)
        if kind is None:
            raise WriteForbiddenError(f"{field_id} não está no editmeta de quem aprovou")
        if kind not in VALUE_OF:
            raise WriteRejectedError(f"{field_id} não é um campo de texto")
        body = {"fields": {field_id: VALUE_OF[kind](text)}}
        with self._access.client() as http:
            response = http.put(
                f"{API}/issue/{issue_key}", params={"notifyUsers": "true"}, json=body
            )
        if response.is_error:
            error = PUT_ERRORS.get(response.status_code, JiraError)
            raise error(f"Jira respondeu {response.status_code} ao PUT de {field_id}")
