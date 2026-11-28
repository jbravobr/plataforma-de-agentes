"""O job `builder` do worker: abre no GitHub o PR ou a issue de um pedido aprovado.

A aprovação enfileira o run na mesma transação. O worker passa o pedido para `opening` antes
de escrever qualquer coisa; daqui em diante a retomada (lease vencido, worker morto) procura
antes de criar: a branch pelo nome `builder/<id>`, o PR pela branch, a issue pela marca no
corpo. Blob e árvore são endereçados pelo conteúdo, então refazê-los dá o mesmo SHA. A branch
só nasce se o branch base ainda aponta para o commit-base aprovado; se andou, o pedido fica
`stale` sem nada escrito."""

import time
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from plataforma.builder.github import GitHub, GitHubError, GitHubForbiddenError, Opened
from plataforma.builder.repository import BuilderRequests
from plataforma.builder.types import (
    BuilderErrorCode,
    BuilderRequest,
    GitHubLink,
    IssuePayload,
    PullRequestPayload,
)
from plataforma.runs.types import BuilderInput, Claim, Outcome, Succeeded


class BranchConflictError(Exception):
    """A branch do pedido existe com outra árvore que não a aprovada."""


def marker(request_id: UUID) -> str:
    return f"<!-- plataforma-builder:{request_id} -->"


def footer(request: BuilderRequest) -> str:
    return (
        f"\n\n---\nAprovação presa ao hash `{request.approved_hash}` "
        f"({request.approved_at:%Y-%m-%d %H:%M} UTC).\n{marker(request.id)}"
    )


def open_pull_request(
    github: GitHub, payload: PullRequestPayload, request: BuilderRequest
) -> Opened | None:
    """O PR do pedido, achado ou criado; None se o branch base andou antes de a branch do
    pedido existir."""
    branch = github.head(payload.branch)
    if branch is None and github.head(payload.base_branch) != payload.base_sha:
        return None
    tree = github.tree_with(payload.base_sha, {file.path: file.content for file in payload.files})
    if branch is None:
        message = f"{payload.title}\n\nAprovado no Builder: {request.approved_hash}"
        commit = github.create_commit(message, tree, payload.base_sha)
        branch = commit if github.create_branch(payload.branch, commit) else github.head(
            payload.branch
        )
    if github.tree_of(branch) != tree:
        raise BranchConflictError(f"a branch {payload.branch} existe com outra árvore")
    return github.pull_for(payload.branch) or github.create_pull(
        payload.title, payload.body + footer(request), payload.branch, payload.base_branch
    )


def open_issue(github: GitHub, payload: IssuePayload, request: BuilderRequest) -> Opened:
    return github.issue_marked(marker(request.id)) or github.create_issue(
        payload.title, payload.body + footer(request)
    )


OPENERS: dict[str, Callable[[GitHub, Any, BuilderRequest], Opened | None]] = {
    "pull_request": open_pull_request,
    "issue": open_issue,
}


def error_of(exc: Exception) -> BuilderErrorCode:
    if isinstance(exc, BranchConflictError):
        return "branch_conflict"
    if isinstance(exc, GitHubForbiddenError):
        return "github_forbidden"
    return "github_error"


class BuilderRunner:
    def __init__(
        self,
        requests: BuilderRequests,
        github: GitHub | None,
        clock: Callable[[], datetime],
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._requests = requests
        self._github = github
        self._clock = clock
        self._sleep = sleep

    def __call__(self, claim: Claim) -> Outcome:
        job = claim.run.job
        assert isinstance(job, BuilderInput)
        request = self._requests.begin_open(job.builder_request_id)
        if request.status != "opening":
            return Succeeded()
        if self._github is None:
            self._requests.finish(request.id, "fail", error_code="github_unavailable")
            return Succeeded()
        payload = request.draft.payload
        try:
            opened = OPENERS[payload.kind](self._github, payload, request)
        except (GitHubError, BranchConflictError) as exc:
            self._requests.finish(request.id, "fail", error_code=error_of(exc))
            return Succeeded()
        if opened is None:
            self._requests.finish(request.id, "stale")
        else:
            link = GitHubLink(kind=payload.kind, checked_at=self._clock(), **opened.model_dump())
            self._requests.finish(request.id, "opened", link=link)
        return Succeeded()
