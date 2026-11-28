"""Imitação do servidor de auth e da API da Atlassian, para httpx.MockTransport.

O refresh token roda como na Atlassian: cada refresh emite um novo e desativa o usado, e
usar um token desativado responde 403 invalid_grant. Os tokens são longos e únicos para que
os testes os procurem no banco e nos logs sem falso positivo. Cada token sabe de quem é
(`owner`), pelo consentimento que o originou.
"""

import copy
import json
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from fake_confluence import FakeConfluenceApi

CLOUD = "11223344-a1b2-3b33-c444-def123456789"
OTHER_CLOUD = "99999999-0000-0000-0000-000000000000"
REDIRECT_URI = "http://localhost:5173/api/v1/jira/callback"
CLIENT = ("app-id", "app-secret")
API_PREFIX = f"/ex/jira/{CLOUD}/rest/api/3"
CONFLUENCE_PREFIX = f"/ex/confluence/{CLOUD}"

FIELDS = [
    {"id": "summary", "name": "Summary"},
    {"id": "description", "name": "Description"},
    {"id": "customfield_10042", "name": "Critérios de aceite"},
]
ISSUE = {
    "key": "PSR-431",
    "fields": {
        "project": {"key": "PSR"},
        "issuetype": {"name": "Story"},
        "summary": "Migrar banco",
        "description": {
            "type": "doc",
            "version": 1,
            "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": "Precisamos migrar."}]}
            ],
        },
        "customfield_10042": None,
    },
}
TEXTAREA = "com.atlassian.jira.plugin.system.customfieldtypes:textarea"
EDITMETA = {
    "summary": {
        "required": True,
        "name": "Summary",
        "key": "summary",
        "operations": ["set"],
        "schema": {"type": "string", "system": "summary"},
    },
    "description": {
        "required": False,
        "name": "Description",
        "key": "description",
        "operations": ["set"],
        "schema": {"type": "string", "system": "description"},
    },
    "customfield_10042": {
        "required": False,
        "name": "Critérios de aceite",
        "key": "customfield_10042",
        "operations": ["set"],
        "schema": {"type": "string", "custom": TEXTAREA, "customId": 10042},
    },
}
RICH = {"description", "customfield_10042"}
"""Campos que o Jira Cloud só aceita em ADF na API v3."""


def _refused(status: int, retry_after: str) -> httpx.Response:
    headers = {"Retry-After": retry_after} if status == 429 else {}
    return httpx.Response(status, json={"errorMessages": ["recusado"]}, headers=headers)


class FakeJiraApi:
    """A API REST v3 de um site Jira, depois da autenticação: permissões, catálogo, GET da
    issue, editmeta e PUT de campos. Guarda cada requisição. O PUT confere o formato como o
    Jira Cloud: campo rico só aceita documento ADF, campo curto só string, e campo fora do
    editmeta responde 400.

    `status` força uma resposta: a chave é a rota ("/field") ou método e rota
    ("PUT /issue/PSR-431"). `timeout_after_put` grava o PUT e não responde. Uma rota em
    `timeouts` não responde."""

    def __init__(self):
        self.issues = {"PSR-431": copy.deepcopy(ISSUE)}
        self.editmeta = copy.deepcopy(EDITMETA)
        self.remote_links: dict[str, list[dict]] = {"PSR-431": []}
        self.comments: dict[str, list[dict]] = {"PSR-431": []}
        self.status: dict[str, int] = {}
        self.requests: list[httpx.Request] = []
        self.timeout_after_put = False
        self.timeouts: set[str] = set()
        self.retry_after = "5"

    def throttle(self, route: str) -> None:
        """429 em toda leitura de `route`, pedindo espera zero: o teste que não injeta a espera
        passa pelas três tentativas sem dormir."""
        self.status[route] = 429
        self.retry_after = "0"

    def puts(self) -> list[httpx.Request]:
        return [request for request in self.requests if request.method == "PUT"]

    def handle(self, request: httpx.Request, route: str) -> httpx.Response:
        self.requests.append(request)
        if route in self.timeouts:
            raise httpx.ReadTimeout("o Jira não respondeu", request=request)
        status = self.status.get(f"{request.method} {route}") or self.status.get(route)
        if status:
            return _refused(status, self.retry_after)
        if route == "/mypermissions":
            allowed = request.url.params["issueKey"] in self.issues
            return httpx.Response(
                200, json={"permissions": {"BROWSE_PROJECTS": {"havePermission": allowed}}}
            )
        if route == "/field":
            return httpx.Response(200, json=FIELDS)
        key, _, tail = route.removeprefix("/issue/").partition("/")
        issue = self.issues.get(key) if route.startswith("/issue/") else None
        known = tail in ("", "editmeta", "remotelink", "comment") or tail.startswith("comment/")
        if issue is None or not known:
            return httpx.Response(404, json={"errorMessages": ["não existe"]})
        if tail == "editmeta":
            return httpx.Response(200, json={"fields": self.editmeta})
        if tail == "remotelink":
            return httpx.Response(200, json=self.remote_links.get(key, []))
        if tail.startswith("comment"):
            return self._comment(request, key, tail.removeprefix("comment").strip("/"))
        if request.method == "PUT":
            return self._put(request, issue)
        wanted = request.url.params.get("fields")
        fields = issue["fields"]
        if wanted is not None:
            fields = {name: fields[name] for name in wanted.split(",") if name in fields}
        return httpx.Response(200, json={"key": key, "fields": fields})

    def comment_posts(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.method == "POST" and "/comment" in r.url.path]

    def _comment(self, request: httpx.Request, key: str, comment_id: str) -> httpx.Response:
        """Comentários da issue: lista paginada, criação e edição. O corpo tem de ser ADF."""
        comments = self.comments.setdefault(key, [])
        if request.method == "GET":
            start = int(request.url.params.get("startAt", "0"))
            size = int(request.url.params.get("maxResults", "50"))
            page = comments[start : start + size]
            body = {"startAt": start, "maxResults": size, "total": len(comments), "comments": page}
            return httpx.Response(200, json=body)
        body = json.loads(request.content)["body"]
        if body.get("type") != "doc":
            return httpx.Response(400, json={"errors": {"comment": "ADF"}})
        if request.method == "POST":
            comments.append({"id": str(10000 + len(comments)), "body": body})
            return httpx.Response(201, json=comments[-1])
        found = next((c for c in comments if c["id"] == comment_id), None)
        if found is None:
            return httpx.Response(404, json={"errorMessages": ["comentário não existe"]})
        found["body"] = body
        return httpx.Response(200, json=found)

    def _put(self, request: httpx.Request, issue: dict) -> httpx.Response:
        changes = json.loads(request.content)["fields"]
        for field_id, value in changes.items():
            if field_id not in self.editmeta:
                return httpx.Response(400, json={"errors": {field_id: "not on screen"}})
            is_adf = isinstance(value, dict) and value.get("type") == "doc"
            if is_adf != (field_id in RICH):
                return httpx.Response(400, json={"errors": {field_id: "wrong format"}})
        issue["fields"].update(changes)
        if self.timeout_after_put:
            raise httpx.ReadTimeout("o Jira gravou, mas a resposta não chegou", request=request)
        return httpx.Response(204)


def api_token_transport(jira: FakeJiraApi) -> httpx.MockTransport:
    """O mesmo Jira atrás de um site com API token (sem o prefixo /ex/jira/{cloud})."""
    return httpx.MockTransport(
        lambda request: jira.handle(request, request.url.path.removeprefix("/rest/api/3"))
    )


def site(cloud_id: str, scopes: tuple[str, ...] = ("read:jira-work",)) -> dict:
    return {
        "id": cloud_id,
        "name": "org",
        "url": "https://org.atlassian.net",
        "scopes": list(scopes),
        "avatarUrl": "https://x/a.png",
    }


def state_of(authorization_url: str) -> str:
    return parse_qs(urlsplit(authorization_url).query)["state"][0]


def _invalid_grant() -> httpx.Response:
    return httpx.Response(
        403,
        json={"error": "invalid_grant", "error_description": "Unknown or invalid refresh token."},
    )


READ_ONLY = ("read:jira-work",)
READ_WRITE = ("read:jira-work", "write:jira-work")


class FakeAtlassian:
    def __init__(
        self,
        sites: list[dict] | None = None,
        token_delay: float = 0.0,
        scopes: tuple[str, ...] = READ_ONLY,
    ):
        self.consent(scopes)
        self.sites = sites if sites is not None else self.sites
        self.token_delay = token_delay
        self.jira = FakeJiraApi()
        self.api_status = self.jira.status
        self.confluence = FakeConfluenceApi(self.bearer_owner)
        self.codes: dict[str, str] = {}
        self.owner: dict[str, str] = {}
        self.live_refresh: set[str] = set()
        self.live_access: set[str] = set()
        self.issued: list[str] = []
        self.refreshes: list[str] = []
        self._lock = threading.Lock()
        self.transport = httpx.MockTransport(self.handle)

    def authorize(self, who: str = "ana") -> str:
        """A pessoa consentiu: a Atlassian redireciona para o callback com este code."""
        code = f"code-{secrets.token_hex(8)}"
        self.codes[code] = who
        return code

    def bearer_owner(self, request: httpx.Request) -> str | None:
        """De quem é o token que a requisição levou no header Authorization."""
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        return self.owner.get(token) if scheme == "Bearer" else None

    def consent(self, scopes: tuple[str, ...]) -> None:
        """O que se concede daqui em diante: vai para o site padrão e para o campo `scope` das
        respostas de token. `token_scope = None` tira esse campo da resposta."""
        self.sites = [site(CLOUD, scopes)]
        self.token_scope: str | None = " ".join((*scopes, "offline_access"))

    def revoke_refresh_tokens(self) -> None:
        self.live_refresh.clear()

    def _new(self, prefix: str, live: set[str], who: str) -> str:
        token = f"{prefix}-{secrets.token_urlsafe(24)}"
        live.add(token)
        self.issued.append(token)
        self.owner[token] = who
        return token

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if (url.host, url.path) == ("auth.atlassian.com", "/oauth/token"):
            return self._token(json.loads(request.content))
        if (url.host, url.path) == ("api.atlassian.com", "/oauth/token/accessible-resources"):
            return self._resources(request)
        if url.host == "api.atlassian.com" and url.path.startswith("/ex/jira/"):
            return self._jira(request)
        if url.host == "api.atlassian.com" and url.path.startswith("/ex/confluence/"):
            return self._confluence(request)
        return httpx.Response(500, text=f"rota inesperada: {url}")

    def _token(self, body: dict) -> httpx.Response:
        if (body["client_id"], body["client_secret"]) != CLIENT:
            return httpx.Response(401, json={"error": "access_denied"})
        time.sleep(self.token_delay)
        with self._lock:
            if body["grant_type"] == "authorization_code":
                if body["code"] not in self.codes or body["redirect_uri"] != REDIRECT_URI:
                    return _invalid_grant()
                who = self.codes.pop(body["code"])
            else:
                self.refreshes.append(body["refresh_token"])
                if body["refresh_token"] not in self.live_refresh:
                    return _invalid_grant()
                self.live_refresh.discard(body["refresh_token"])
                who = self.owner[body["refresh_token"]]
            payload = {
                "access_token": self._new("access", self.live_access, who),
                "refresh_token": self._new("refresh", self.live_refresh, who),
                "expires_in": 3600,
                "scope": self.token_scope,
                "token_type": "Bearer",
            }
            if self.token_scope is None:
                del payload["scope"]
        return httpx.Response(200, json=payload)

    def _authorized(self, request: httpx.Request) -> bool:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        return scheme == "Bearer" and token in self.live_access

    def _resources(self, request: httpx.Request) -> httpx.Response:
        if not self._authorized(request):
            return httpx.Response(401, json={"code": 401, "message": "Unauthorized"})
        return httpx.Response(200, json=self.sites)

    def _jira(self, request: httpx.Request) -> httpx.Response:
        if not self._authorized(request):
            return httpx.Response(401, json={"code": 401, "message": "Unauthorized"})
        path = request.url.path
        if not path.startswith(API_PREFIX):
            return httpx.Response(404, json={"errorMessages": ["site desconhecido"]})
        return self.jira.handle(request, path.removeprefix(API_PREFIX))

    def _confluence(self, request: httpx.Request) -> httpx.Response:
        if not self._authorized(request):
            return httpx.Response(401, json={"code": 401, "message": "Unauthorized"})
        path = request.url.path
        if not path.startswith(CONFLUENCE_PREFIX + "/wiki/"):
            return httpx.Response(404, json={"message": "site desconhecido"})
        return self.confluence.handle(request, path.removeprefix(CONFLUENCE_PREFIX))
