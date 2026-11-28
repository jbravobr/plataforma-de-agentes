"""O Builder: uma pessoa descreve o que quer, o assistente recomenda criar ou alterar um agente
ou workflow (só TOML em `agents/` e `workflows/`) ou informa a Skill que falta, e a plataforma
abre o Pull Request ou a issue no GitHub depois da aprovação, presa ao hash do que vai sair.

A conversa vive num pedido (`BuilderRequest`). Cada mensagem da pessoa gera uma resposta do
assistente (`BuilderReply`), que passa pela fronteira e pelos checks e vira o rascunho
(`Draft`). Só um rascunho sem recusa e sem problema tem `payload`: é ele que a pessoa aprova e
o worker manda ao GitHub."""

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from plataforma.domain import DomainError, Frozen, InvalidTransitionError, canonical_hash
from plataforma.workflow import Effect, SkillId

Recommendation = Literal[
    "create_workflow",
    "change_workflow",
    "create_agent",
    "change_agent",
    "missing_skill",
    "clarify",
]
"""O que o assistente recomenda: criar ou alterar um workflow ou agente (arquivos TOML), pedir
a Skill que falta (issue) ou perguntar mais (nada sai da plataforma)."""
CHANGES: frozenset[Recommendation] = frozenset(
    {"create_workflow", "change_workflow", "create_agent", "change_agent"}
)
MAX_FILE_CHARS = 20_000
WRITABLE = re.compile(r"(?P<directory>agents|workflows)/[a-z][a-z0-9_]*\.toml")
"""O único caminho que o Builder escreve. Sempre com `fullmatch`: `match` com `$` aceitaria
um fim de linha depois de `.toml`."""
OUTSIDE = "fora de agents/<id>.toml e workflows/<id>.toml"
MAX_TEXT_CHARS = 8_000


class BaseTree(Frozen):
    """O commit-base (SHA do branch base no remoto) e os TOML de agents/ e workflows/ nele."""

    sha: str
    files: dict[str, str]


class FileChange(Frozen):
    """Um arquivo inteiro como fica depois da mudança. O caminho é conferido na fronteira."""

    path: str = Field(max_length=200)
    content: str = Field(max_length=MAX_FILE_CHARS)


class MissingSkill(Frozen):
    """A Skill que o pedido exige e o registro não tem: vira a solicitação de implementação."""

    id: SkillId
    purpose: str = Field(min_length=1, max_length=2_000)
    effect: Effect
    contract: str = Field(
        min_length=1, max_length=2_000, description="O que a Skill lê e o que ela devolve."
    )


class BuilderReply(Frozen):
    """A resposta do assistente a uma mensagem: a recomendação, a explicação para a pessoa e o
    título do PR ou da issue; os arquivos, só quando a recomendação muda TOML; a Skill que
    falta, só em missing_skill."""

    recommendation: Recommendation
    message: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    title: str = Field(min_length=1, max_length=200)
    files: list[FileChange] = Field(default_factory=list, max_length=10)
    missing_skill: MissingSkill | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "BuilderReply":
        changes = self.recommendation in CHANGES
        if changes != bool(self.files):
            raise ValueError("files vem só com create_* ou change_*, e eles exigem files")
        if (self.recommendation == "missing_skill") != (self.missing_skill is not None):
            raise ValueError("missing_skill vem só com a recomendação missing_skill")
        return self


class PullRequestPayload(Frozen):
    """O que vai para o GitHub num PR: os arquivos sobre o commit-base, na branch do pedido."""

    kind: Literal["pull_request"] = "pull_request"
    repo: str
    base_branch: str
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    branch: str
    title: str
    body: str
    files: list[FileChange] = Field(min_length=1)

    @field_validator("files")
    @classmethod
    def _writable(cls, files: list[FileChange]) -> list[FileChange]:
        """A última fronteira antes do GitHub: nenhum arquivo fora de agents/ e workflows/."""
        outside = [file.path for file in files if WRITABLE.fullmatch(file.path) is None]
        if outside:
            raise ValueError(f"{', '.join(map(repr, outside))} {OUTSIDE}")
        return files


class IssuePayload(Frozen):
    """O que vai para o GitHub numa solicitação de implementação de Skill."""

    kind: Literal["issue"] = "issue"
    repo: str
    title: str
    body: str


Payload = Annotated[PullRequestPayload | IssuePayload, Field(discriminator="kind")]


def payload_hash(payload: PullRequestPayload | IssuePayload) -> str:
    """A aprovação fica presa a este hash: no PR ele cobre os arquivos e o commit-base, e com
    eles o diff."""
    return canonical_hash(payload.model_dump(mode="json"))


class Draft(Frozen):
    """O rascunho que a tela mostra. `refused`: o que a fronteira recusou na resposta do
    assistente; nesse caso nada dela é guardado. `problems`: o que agents check e workflows
    check acharam nos arquivos sobre o commit-base. `payload` existe só quando não há nenhum
    dos dois e a recomendação manda algo ao GitHub."""

    reply: BuilderReply | None
    refused: list[str] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)
    base_sha: str | None = None
    diff: str = ""
    payload: Payload | None = None


Role = Literal["person", "builder"]


class Message(Frozen):
    role: Role
    text: str
    at: datetime


BuilderStatus = Literal["draft", "approved", "opening", "opened", "stale", "failed"]
BuilderTransition = Literal["revise", "approve", "open", "opened", "stale", "fail"]
BuilderErrorCode = Literal[
    "github_unavailable",
    "github_forbidden",
    "github_error",
    "github_transient",
    "github_rate_limited",
    "branch_conflict",
    "run_ended",
]
"""`github_transient` e `github_rate_limited`: o erro passageiro (rede, 5xx, limite de taxa)
durou todas as tentativas de [builder.retry]."""
TRANSITIONS: dict[tuple[BuilderStatus, BuilderTransition], BuilderStatus] = {
    ("draft", "revise"): "draft",
    ("stale", "revise"): "draft",
    ("draft", "approve"): "approved",
    ("approved", "open"): "opening",
    ("opening", "opened"): "opened",
    ("opening", "stale"): "stale",
    ("opening", "fail"): "failed",
    ("approved", "fail"): "failed",
}
"""`revise`: uma mensagem nova refaz o rascunho, também depois de stale (a branch ainda não
existe). `open`: o worker começa a falar com o GitHub; daqui em diante uma branch ou um PR
podem existir, e a retomada os procura antes de criar. `stale`: o branch base andou antes da
branch do pedido existir."""
FINAL: frozenset[BuilderStatus] = frozenset({"opened", "failed"})


def transition(current: BuilderStatus, event: BuilderTransition) -> BuilderStatus:
    try:
        return TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise InvalidTransitionError(f"pedido ao Builder em {current} não aceita {event}") from exc


LinkKind = Literal["pull_request", "issue"]
LinkState = Literal["open", "merged", "closed"]


class GitHubLink(Frozen):
    """O PR ou a issue que o pedido abriu, com o último estado lido do GitHub."""

    kind: LinkKind
    number: int
    url: str
    state: LinkState
    checked_at: datetime


class BuilderRequest(Frozen):
    id: UUID
    requested_by: UUID
    status: BuilderStatus
    messages: list[Message]
    draft: Draft | None
    approved_by: UUID | None
    approved_at: datetime | None
    approved_hash: str | None
    link: GitHubLink | None
    error_code: BuilderErrorCode | None
    created_at: datetime
    updated_at: datetime


def branch_of(request_id: UUID) -> str:
    return f"builder/{request_id}"


class BuilderUnavailableError(DomainError):
    """Falta [builder] no platform.toml ou GITHUB_TOKEN no ambiente."""


class NotApprovableError(DomainError):
    """O rascunho tem recusa, problema de validação, ou só pergunta."""


class DiffMismatchError(DomainError):
    """O hash que a pessoa viu não é o do rascunho gravado."""


class SecretInMessageError(DomainError):
    """A mensagem da pessoa parece trazer um segredo; nada é guardado nem enviado."""


class ConversationChangedError(DomainError):
    """Outra mensagem entrou na conversa enquanto o rascunho era feito."""
