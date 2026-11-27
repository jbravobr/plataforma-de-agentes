from collections.abc import Callable
from datetime import datetime
from typing import Any

from plataforma.evaluation.ports import IssueNotFoundError
from plataforma.evaluation.types import IssueSnapshot
from plataforma.jira.access import JiraAccess, JiraClient
from plataforma.jira.adf import jira_value_to_text
from plataforma.jira.fields import FieldLayer, ResolvedLayer, field_ids_for, resolve_fields


def snapshot_from_issue(
    raw: dict[str, Any], layers: list[ResolvedLayer], fetched_at: datetime
) -> IssueSnapshot:
    fields = raw["fields"]
    project = fields["project"]["key"]
    issue_type = fields["issuetype"]["name"]
    ids = field_ids_for(layers, project, issue_type)
    return IssueSnapshot(
        issue_key=raw["key"],
        project=project,
        issue_type=issue_type,
        fields={logical: jira_value_to_text(fields.get(field)) for logical, field in ids.items()},
        fetched_at=fetched_at,
    )


class JiraIssueSource:
    def __init__(
        self, jira: JiraClient, layers: list[ResolvedLayer], clock: Callable[[], datetime]
    ):
        self._jira = jira
        self._layers = layers
        self._clock = clock

    def load(self, issue_key: str) -> IssueSnapshot:
        if not self._jira.access.can_read(issue_key):
            raise IssueNotFoundError(f"issue {issue_key} não existe ou não pode ser lida")
        every_id = {field_id for layer in self._layers for field_id in layer.field_ids.values()}
        raw = self._jira.get_issue(issue_key, sorted({"project", "issuetype", *every_id}))
        return snapshot_from_issue(raw, self._layers, self._clock())


class UserJiraIssueSource:
    """Lê a issue com o acesso de uma pessoa. Os campos são resolvidos pelo catálogo que ela
    enxerga, e nada chama o Jira antes de a issue ser pedida."""

    def __init__(self, access: JiraAccess, fields: list[FieldLayer], clock: Callable[[], datetime]):
        self._access = access
        self._fields = fields
        self._clock = clock

    def load(self, issue_key: str) -> IssueSnapshot:
        jira = JiraClient(self._access)
        layers = resolve_fields(self._fields, jira.list_fields())
        return JiraIssueSource(jira, layers, self._clock).load(issue_key)
