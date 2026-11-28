"""Jira em memória para a escrita das propostas: um valor bruto por (issue, campo), lido e
escrito com o acesso de cada pessoa, e cada PUT anotado com quem o fez."""

from typing import NamedTuple
from uuid import UUID

import httpx

from plataforma.jira.access import JiraError
from plataforma.jira.fields import JiraField
from plataforma.proposals.ports import WriteForbiddenError, WriteRejectedError


def adf(*paragraphs: str) -> dict:
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": text}]}
            for text in paragraphs
        ],
    }


class Put(NamedTuple):
    user: UUID
    issue_key: str
    field_id: str
    text: str


class WorkerKilled(BaseException):
    """Sai do worker sem passar pelo tratamento de erro, como um processo morto: sem
    resultado gravado, sem heartbeat, e o lease vence."""


PUT_FAILURES = {
    "forbidden": WriteForbiddenError("403"),
    "rejected": WriteRejectedError("400"),
    "lost": JiraError("503"),
    "timeout_after_write": httpx.ReadTimeout("timeout"),
    "lost_and_unreadable": JiraError("503"),
    "killed_after_write": WorkerKilled(),
}
WRITTEN_ANYWAY = {"timeout_after_write", "killed_after_write"}


class FakeJira:
    def __init__(self, values: dict[tuple[str, str], object]):
        self.values = dict(values)
        self.kind = "rich_text"
        self.puts: list[Put] = []
        self.reads: list[UUID] = []
        self.put_failure: str | None = None
        self.read_failure: Exception | None = None

    def writer(self, user_id: UUID) -> "FakeWriter":
        return FakeWriter(self, user_id)


class FakeWriter:
    def __init__(self, jira: FakeJira, user_id: UUID):
        self._jira = jira
        self._user = user_id

    def field(self, snapshot, logical):
        if logical not in snapshot.fields:
            return None
        return JiraField(id=f"cf_{logical}", name=f"Campo {logical}")

    def read(self, issue_key, field_id):
        self._jira.reads.append(self._user)
        if self._jira.read_failure is not None:
            raise self._jira.read_failure
        return self._jira.values[(issue_key, field_id)]

    def kind(self, issue_key, field_id):
        return self._jira.kind

    def write(self, issue_key, field_id, text):
        jira = self._jira
        jira.puts.append(Put(self._user, issue_key, field_id, text))
        failure = jira.put_failure
        if failure in WRITTEN_ANYWAY:
            jira.values[(issue_key, field_id)] = text
        if failure == "lost_and_unreadable":
            jira.read_failure = JiraError("503")
        if failure:
            raise PUT_FAILURES[failure]
        jira.values[(issue_key, field_id)] = text
