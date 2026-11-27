from typing import Protocol

from pydantic import JsonValue

from plataforma.evaluation.types import Finding, IssueSnapshot, LogicalField, Mandate
from plataforma.jira.access import JiraError
from plataforma.jira.fields import JiraField
from plataforma.proposals.types import Draft, FieldKind


class ProposerRefusedError(Exception):
    """O modelo recusou propor."""


class ProposerOutputError(Exception):
    """O modelo não devolveu o JSON pedido, nem depois do reparo."""


class WriteForbiddenError(JiraError):
    """A pessoa não pode editar o campo: 403, ou o campo não está no editmeta dela."""


class WriteRejectedError(JiraError):
    """O Jira recusou o valor (400)."""


class Proposer(Protocol):
    model_alias: str
    prompt_version: str

    def propose(self, snapshot: IssueSnapshot, mandate: Mandate, finding: Finding) -> Draft: ...


class FieldWriter(Protocol):
    """Lê e escreve um campo de uma issue com o acesso de uma pessoa."""

    def field(self, snapshot: IssueSnapshot, logical: LogicalField) -> JiraField | None:
        """O campo do Jira por trás do campo lógico nesta issue; None se não está mapeado."""
        ...

    def read(self, issue_key: str, field_id: str) -> JsonValue:
        """O valor bruto do campo, como o Jira devolve (ADF, string ou nulo)."""
        ...

    def kind(self, issue_key: str, field_id: str) -> FieldKind | None:
        """Como o campo aceita escrita, pelo editmeta; None se a pessoa não pode editá-lo."""
        ...

    def write(self, issue_key: str, field_id: str, text: str) -> None:
        """Grava o texto inteiro no formato que o editmeta pede. 403 ou campo fora do
        editmeta: WriteForbiddenError; 400: WriteRejectedError; outra falha: JiraError."""
        ...
