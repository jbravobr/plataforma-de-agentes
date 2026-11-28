"""Um repositório do GitHub para httpx.MockTransport.

Cobre o que o Builder usa da API REST: ref, commit, tree recursiva e blob para ler o
commit-base; blob, tree, commit e ref para criar a branch; PR e issue para abrir, listar e ler.
Como no GitHub, blob, tree e commit são endereçados pelo conteúdo (SHA de 40 hex), criar uma
ref que existe ou um segundo PR para a mesma branch responde 422, e o token errado responde
401. Guarda cada requisição; `fail` força uma resposta por método e caminho; `glitches` são
falhas passageiras de uma vez só (Glitch); `gone` faz o repositório sumir; `crash` e
`crash_after` matam o worker (WorkerDied) antes ou depois de o GitHub atender a requisição que
casa."""

import base64
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

REPO = "org/plataforma"
BASE = "fase-5_6/workflows"
TOKEN = "token-de-teste"
PREFIX = f"/repos/{REPO}"


def _sha(kind: str, value: object) -> str:
    return hashlib.sha1(f"{kind}:{json.dumps(value, sort_keys=True)}".encode()).hexdigest()


class WorkerDied(BaseException):
    """O processo do worker morreu: nada do worker trata, como um kill."""


@dataclass(frozen=True)
class Glitch:
    """Uma falha passageira na próxima requisição a `route` ("POST /pulls"), uma vez só: a
    resposta `status` com `headers` e `message`, ou a exceção de rede `error`. `after`: o GitHub
    atende a requisição e só a resposta se perde."""

    route: str
    status: int = 502
    error: type[httpx.TransportError] | None = None
    headers: dict[str, str] = field(default_factory=dict)
    message: str = "erro passageiro"
    after: bool = False

    def respond(self, request: httpx.Request) -> httpx.Response:
        if self.error is not None:
            raise self.error(f"{self.error.__name__} em {self.route}", request=request)
        return httpx.Response(self.status, headers=self.headers, json={"message": self.message})


class FakeGitHub:
    def __init__(self, files: dict[str, str] | None = None, token: str = TOKEN):
        self.blobs: dict[str, str] = {}
        self.trees: dict[str, dict[str, str]] = {}
        self.commits: dict[str, dict] = {}
        self.refs: dict[str, str] = {}
        self.pulls: list[dict] = []
        self.issues: list[dict] = []
        self.requests: list[httpx.Request] = []
        self.fail: dict[str, int] = {}
        self.glitches: list[Glitch] = []
        self.gone = False
        """O repositório sumiu, ou o token deixou de vê-lo: tudo responde 404, como no GitHub."""
        self.crash: Callable[[httpx.Request], bool] = lambda _request: False
        self.crash_after: Callable[[httpx.Request], bool] = lambda _request: False
        self._token = token
        self._commit_count = 0
        self.base_sha = self.push(BASE, files or {}, "commit inicial")

    # -- estado do repositório ------------------------------------------------

    def _blob(self, content: str) -> str:
        sha = _sha("blob", content)
        self.blobs[sha] = content
        return sha

    def _tree(self, entries: dict[str, str]) -> str:
        sha = _sha("tree", entries)
        self.trees[sha] = dict(entries)
        return sha

    def _commit(self, message: str, tree: str, parents: list[str]) -> str:
        self._commit_count += 1
        sha = _sha("commit", [message, tree, parents, self._commit_count])
        self.commits[sha] = {"tree": tree, "parents": parents, "message": message}
        return sha

    def push(self, branch: str, files: dict[str, str], message: str) -> str:
        """Um commit novo na ponta de `branch` com `files` por cima (como um push de fora)."""
        parent = self.refs.get(branch)
        entries = dict(self.trees[self.commits[parent]["tree"]]) if parent else {}
        entries |= {path: self._blob(content) for path, content in files.items()}
        sha = self._commit(message, self._tree(entries), [parent] if parent else [])
        self.refs[branch] = sha
        return sha

    def files_at(self, branch: str) -> dict[str, str]:
        tree = self.trees[self.commits[self.refs[branch]]["tree"]]
        return {path: self.blobs[sha] for path, sha in tree.items()}

    def posts(self, path: str) -> int:
        return sum(1 for r in self.requests if r.method == "POST" and r.url.path == PREFIX + path)

    # -- transporte -------------------------------------------------------

    @classmethod
    def seeded(cls, root: Path) -> "FakeGitHub":
        """O repositório com os TOML de agents/ e workflows/ de `root` no branch base."""
        files = {
            f"{directory}/{path.name}": path.read_text("utf-8")
            for directory in ("agents", "workflows")
            for path in sorted((root / directory).glob("*.toml"))
        }
        return cls(files)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("authorization") != f"Bearer {self._token}":
            return httpx.Response(401, json={"message": "Bad credentials"})
        if self.crash(request):
            raise WorkerDied(f"antes de {request.method} {request.url.path}")
        glitch = self._glitch(request)
        answered = self._answer(request) if glitch is None or glitch.after else None
        if self.crash_after(request):
            raise WorkerDied(f"depois de {request.method} {request.url.path}")
        return answered if glitch is None else glitch.respond(request)

    def _glitch(self, request: httpx.Request) -> Glitch | None:
        route = f"{request.method} {request.url.path.removeprefix(PREFIX)}"
        found = next((glitch for glitch in self.glitches if glitch.route == route), None)
        if found is not None:
            self.glitches.remove(found)
        return found

    def _answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(PREFIX)
        if self.gone:
            return httpx.Response(404, json={"message": "Not Found"})
        forced = self.fail.get(f"{request.method} {path}")
        if forced:
            return httpx.Response(forced, json={"message": "forçado"})
        body = json.loads(request.content) if request.content else {}
        for method, pattern, handler in self._routes():
            found = re.fullmatch(pattern, path)
            if request.method == method and found:
                return handler(request, body, *found.groups())
        return httpx.Response(404, json={"message": "Not Found"})

    def _routes(self):
        return (
            ("GET", r"/git/ref/heads/(.+)", self._get_ref),
            ("GET", r"/git/commits/([0-9a-f]{40})", self._get_commit),
            ("GET", r"/git/trees/([0-9a-f]{40})", self._get_tree),
            ("GET", r"/git/blobs/([0-9a-f]{40})", self._get_blob),
            ("POST", r"/git/blobs", self._post_blob),
            ("POST", r"/git/trees", self._post_tree),
            ("POST", r"/git/commits", self._post_commit),
            ("POST", r"/git/refs", self._post_ref),
            ("GET", r"/pulls", self._list_pulls),
            ("POST", r"/pulls", self._post_pull),
            ("GET", r"/pulls/(\d+)", self._get_pull),
            ("GET", r"/issues", self._list_issues),
            ("POST", r"/issues", self._post_issue),
            ("GET", r"/issues/(\d+)", self._get_issue),
        )

    def _get_ref(self, _request, _body, branch):
        if branch not in self.refs:
            return httpx.Response(404, json={"message": "Not Found"})
        ref = {"ref": f"refs/heads/{branch}", "object": {"sha": self.refs[branch]}}
        return httpx.Response(200, json=ref)

    def _get_commit(self, _request, _body, sha):
        if sha not in self.commits:
            return httpx.Response(404, json={"message": "Not Found"})
        commit = self.commits[sha]
        return httpx.Response(200, json={"sha": sha, "tree": {"sha": commit["tree"]}})

    def _get_tree(self, _request, _body, sha):
        entries = [
            {"path": path, "type": "blob", "sha": blob, "mode": "100644"}
            for path, blob in sorted(self.trees[sha].items())
        ]
        directories = sorted({path.split("/")[0] for path in self.trees[sha] if "/" in path})
        entries += [{"path": name, "type": "tree", "sha": "0" * 40} for name in directories]
        return httpx.Response(200, json={"sha": sha, "tree": entries, "truncated": False})

    def _get_blob(self, _request, _body, sha):
        content = base64.b64encode(self.blobs[sha].encode()).decode()
        return httpx.Response(200, json={"sha": sha, "content": content, "encoding": "base64"})

    def _post_blob(self, _request, body):
        assert body["encoding"] == "utf-8"
        return httpx.Response(201, json={"sha": self._blob(body["content"])})

    def _post_tree(self, _request, body):
        entries = dict(self.trees[body["base_tree"]])
        entries |= {entry["path"]: entry["sha"] for entry in body["tree"]}
        return httpx.Response(201, json={"sha": self._tree(entries)})

    def _post_commit(self, _request, body):
        sha = self._commit(body["message"], body["tree"], body["parents"])
        return httpx.Response(201, json={"sha": sha})

    def _post_ref(self, _request, body):
        branch = body["ref"].removeprefix("refs/heads/")
        if branch in self.refs:
            return httpx.Response(422, json={"message": "Reference already exists"})
        self.refs[branch] = body["sha"]
        return httpx.Response(201, json={"ref": body["ref"], "object": {"sha": body["sha"]}})

    def _pull_view(self, pull: dict) -> dict:
        return {
            "number": pull["number"],
            "html_url": f"https://github.com/{REPO}/pull/{pull['number']}",
            "state": pull["state"],
            "merged_at": pull.get("merged_at"),
            "head": {"ref": pull["head"]},
            "base": {"ref": pull["base"]},
            "title": pull["title"],
            "body": pull["body"],
        }

    def _list_pulls(self, request, _body):
        head = request.url.params.get("head", "")
        branch = head.split(":", 1)[-1]
        found = [self._pull_view(p) for p in self.pulls if not head or p["head"] == branch]
        return httpx.Response(200, json=found)

    def _post_pull(self, _request, body):
        if any(p["head"] == body["head"] and p["state"] == "open" for p in self.pulls):
            return httpx.Response(422, json={"message": "A pull request already exists"})
        number = len(self.pulls) + len(self.issues) + 1
        pull = {"number": number, "state": "open", **body}
        self.pulls.append(pull)
        return httpx.Response(201, json=self._pull_view(pull))

    def _get_pull(self, _request, _body, number):
        [pull] = [p for p in self.pulls if p["number"] == int(number)]
        return httpx.Response(200, json=self._pull_view(pull))

    def _issue_view(self, issue: dict) -> dict:
        return {
            "number": issue["number"],
            "html_url": f"https://github.com/{REPO}/issues/{issue['number']}",
            "state": issue["state"],
            "title": issue["title"],
            "body": issue["body"],
        }

    def _list_issues(self, _request, _body):
        found = [self._issue_view(issue) for issue in reversed(self.issues)]
        found += [{**self._pull_view(p), "pull_request": {}} for p in self.pulls]
        return httpx.Response(200, json=found)

    def _post_issue(self, _request, body):
        number = len(self.pulls) + len(self.issues) + 1
        issue = {"number": number, "state": "open", **body}
        self.issues.append(issue)
        return httpx.Response(201, json=self._issue_view(issue))

    def _get_issue(self, _request, _body, number):
        [issue] = [i for i in self.issues if i["number"] == int(number)]
        return httpx.Response(200, json=self._issue_view(issue))
