from typing import NoReturn

from pydantic import JsonValue

from plataforma.evaluation.ports import SnapshotIssueSource, SnapshotOverlay
from plataforma.evaluation.types import IssueSnapshot, LogicalField
from plataforma.jira.access import JiraAccess, JiraError
from plataforma.jira.fields import JiraField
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


class JiraFieldWriter:
    """Leitura do valor bruto, editmeta e PUT no Jira com o acesso de uma pessoa. Chega na
    fase 3B; até lá, todo uso falha como erro do Jira."""

    def __init__(self, access: JiraAccess):
        self._access = access

    @staticmethod
    def _pending() -> NoReturn:
        raise JiraError("a escrita no Jira chega na fase 3B")

    def field(self, snapshot: IssueSnapshot, logical: LogicalField) -> JiraField | None:
        self._pending()

    def read(self, issue_key: str, field_id: str) -> JsonValue:
        self._pending()

    def kind(self, issue_key: str, field_id: str) -> FieldKind | None:
        self._pending()

    def write(self, issue_key: str, field_id: str, text: str) -> None:
        self._pending()
