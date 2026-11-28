"""O GitHub pela API REST, com o token de GITHUB_TOKEN no ambiente: ler o commit-base e os TOML
de agents/ e workflows/ nele, e criar blob, tree, commit, branch, PR e issue. Toda escrita tem
uma leitura que a acha de novo depois de um worker morto ou de uma resposta perdida: a branch
pelo nome, o PR pela branch, a issue pela marca no corpo. Aqui o erro vira passageiro
(GitHubTransientError) ou definitivo (o resto de GitHubError)."""

import base64
from typing import Any, ClassVar

import httpx

from plataforma.builder.types import BaseTree, BuilderErrorCode, LinkState
from plataforma.domain import Frozen

API = "https://api.github.com"
WRITABLE = ("agents/", "workflows/")
"""Os diretórios cujos TOML o Builder lê do commit-base e pode mudar."""
RECENT_ISSUES = 50
"""Quantas issues recentes a reconciliação lê para achar a marca do pedido."""
UNAVAILABLE = frozenset({502, 503, 504})
RATE_LIMIT_WAIT = 60.0
"""Limite de taxa sem Retry-After: o GitHub pede ao menos um minuto antes de repetir."""


class GitHubError(Exception):
    """O GitHub respondeu com erro, ou não respondeu. `code`: o motivo gravado no pedido."""

    code: ClassVar[BuilderErrorCode] = "github_error"


class GitHubForbiddenError(GitHubError):
    """Token ausente, inválido ou sem permissão no repositório (401, ou 403 sem limite de
    taxa)."""

    code = "github_forbidden"


class GitHubRejectedError(GitHubError):
    """O GitHub recusou a escrita (422): a branch já existe, o PR já existe."""


class GitHubTransientError(GitHubError):
    """Erro que passa sozinho: rede, timeout, 502, 503 ou 504. `retry_after`: os segundos que o
    GitHub pediu antes de repetir, quando pediu."""

    code = "github_transient"

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class GitHubRateLimitedError(GitHubTransientError):
    """Limite de taxa: 429, ou 403 com Retry-After, x-ratelimit-remaining 0 ou a mensagem de
    limite. Sempre diz quanto esperar."""

    code = "github_rate_limited"


def rate_limit_wait(response: httpx.Response) -> float | None:
    """Os segundos a esperar se a resposta é um limite de taxa; None se não é."""
    if response.status_code not in (403, 429):
        return None
    asked = response.headers.get("Retry-After", "")
    if asked.isdigit():
        return float(asked)
    limited = (
        response.status_code == 429
        or response.headers.get("x-ratelimit-remaining") == "0"
        or "rate limit" in response.text.lower()
    )
    return RATE_LIMIT_WAIT if limited else None


class Opened(Frozen):
    """Um PR ou uma issue, com o estado de agora."""

    number: int
    url: str
    state: LinkState


def _pull(raw: dict[str, Any]) -> Opened:
    state: LinkState = "merged" if raw.get("merged_at") else raw["state"]
    return Opened(number=raw["number"], url=raw["html_url"], state=state)


def _issue(raw: dict[str, Any]) -> Opened:
    return Opened(number=raw["number"], url=raw["html_url"], state=raw["state"])


class GitHub:
    """Um repositório. O token vai só no header; nunca em log nem em mensagem de erro."""

    def __init__(
        self,
        repo: str,
        token: str,
        transport: httpx.BaseTransport | None = None,
        api: str = API,
    ):
        self.repo = repo
        self._owner = repo.split("/")[0]
        self._client = httpx.Client(
            base_url=f"{api}/repos/{repo}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "plataforma-de-agentes",
            },
            transport=transport,
            timeout=30,
        )

    def _send(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        missing: bool = False,
    ) -> Any:
        """O corpo JSON da resposta. `missing`: 404 devolve None em vez de erro."""
        try:
            response = self._client.request(method, path, json=json, params=params)
        except httpx.TransportError as exc:
            raise GitHubTransientError(
                f"GitHub sem resposta em {method} {path}: {type(exc).__name__}"
            ) from None
        except httpx.HTTPError as exc:
            raise GitHubError(
                f"GitHub sem resposta em {method} {path}: {type(exc).__name__}"
            ) from None
        if response.status_code == 404 and missing:
            return None
        if (wait := rate_limit_wait(response)) is not None:
            raise GitHubRateLimitedError(
                f"GitHub limitou a taxa em {method} {path} ({response.status_code})", wait
            )
        if response.status_code in UNAVAILABLE:
            raise GitHubTransientError(
                f"GitHub respondeu {response.status_code} em {method} {path}"
            )
        if response.status_code in (401, 403):
            raise GitHubForbiddenError(f"GitHub recusou o token em {method} {path}")
        if response.status_code == 422:
            raise GitHubRejectedError(f"GitHub recusou {method} {path}: {response.text[:300]}")
        if response.is_error:
            raise GitHubError(f"GitHub respondeu {response.status_code} em {method} {path}")
        return response.json()

    # -- leitura -----------------------------------------------------------

    def head(self, branch: str) -> str | None:
        """O SHA para onde a branch aponta, ou None se ela não existe."""
        found = self._send("GET", f"/git/ref/heads/{branch}", missing=True)
        return None if found is None else found["object"]["sha"]

    def base(self, branch: str) -> str:
        """O SHA da ponta do branch base. Ele não existir é erro definitivo: o GitHub responde
        o mesmo 404 quando o repositório sumiu ou o token deixou de vê-lo."""
        sha = self.head(branch)
        if sha is None:
            raise GitHubError(f"o branch base {branch} não existe em {self.repo}")
        return sha

    def tree_of(self, commit_sha: str) -> str:
        return self._send("GET", f"/git/commits/{commit_sha}")["tree"]["sha"]

    def _blob(self, sha: str) -> str:
        found = self._send("GET", f"/git/blobs/{sha}")
        return base64.b64decode(found["content"]).decode("utf-8")

    def snapshot(self, branch: str) -> BaseTree:
        """O commit-base (a ponta de `branch` agora) e os TOML de agents/ e workflows/ nele."""
        sha = self.base(branch)
        tree = self._send(
            "GET", f"/git/trees/{self.tree_of(sha)}", params={"recursive": "1"}
        )
        files = {
            entry["path"]: self._blob(entry["sha"])
            for entry in tree["tree"]
            if entry["type"] == "blob"
            and entry["path"].startswith(WRITABLE)
            and entry["path"].endswith(".toml")
            and entry["path"].count("/") == 1
        }
        return BaseTree(sha=sha, files=files)

    def pull_for(self, branch: str) -> Opened | None:
        """O PR aberto (ou já fechado) a partir de `branch`."""
        found = self._send(
            "GET", "/pulls", params={"head": f"{self._owner}:{branch}", "state": "all"}
        )
        return _pull(found[0]) if found else None

    def pull(self, number: int) -> Opened:
        return _pull(self._send("GET", f"/pulls/{number}"))

    def issue_marked(self, marker: str) -> Opened | None:
        """A issue recente (não PR) cujo corpo traz `marker`."""
        found = self._send(
            "GET",
            "/issues",
            params={
                "state": "all",
                "sort": "created",
                "direction": "desc",
                "per_page": RECENT_ISSUES,
            },
        )
        for raw in found:
            if "pull_request" not in raw and marker in (raw.get("body") or ""):
                return _issue(raw)
        return None

    def issue(self, number: int) -> Opened:
        return _issue(self._send("GET", f"/issues/{number}"))

    # -- escrita -----------------------------------------------------------

    def tree_with(self, base_sha: str, files: dict[str, str]) -> str:
        """A árvore do commit-base com `files` por cima. Blob e árvore são endereçados pelo
        conteúdo: refazer depois de um worker morto dá o mesmo SHA."""
        entries = [
            {
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": self._send(
                    "POST", "/git/blobs", json={"content": content, "encoding": "utf-8"}
                )["sha"],
            }
            for path, content in sorted(files.items())
        ]
        created = self._send(
            "POST", "/git/trees", json={"base_tree": self.tree_of(base_sha), "tree": entries}
        )
        return created["sha"]

    def create_commit(self, message: str, tree: str, parent: str) -> str:
        created = self._send(
            "POST", "/git/commits", json={"message": message, "tree": tree, "parents": [parent]}
        )
        return created["sha"]

    def create_branch(self, branch: str, sha: str) -> bool:
        """False se a branch já existe."""
        try:
            self._send("POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha})
        except GitHubRejectedError:
            return False
        return True

    def create_pull(self, title: str, body: str, branch: str, base: str) -> Opened:
        created = self._send(
            "POST", "/pulls", json={"title": title, "body": body, "head": branch, "base": base}
        )
        return _pull(created)

    def create_issue(self, title: str, body: str) -> Opened:
        return _issue(self._send("POST", "/issues", json={"title": title, "body": body}))
