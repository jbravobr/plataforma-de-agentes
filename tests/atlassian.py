"""Imitação do servidor de auth e da API da Atlassian, para httpx.MockTransport.

O refresh token roda como na Atlassian: cada refresh emite um novo e desativa o usado, e
usar um token desativado responde 403 invalid_grant. Os tokens são longos e únicos para que
os testes os procurem no banco e nos logs sem falso positivo.
"""

import json
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx

CLOUD = "11223344-a1b2-3b33-c444-def123456789"
OTHER_CLOUD = "99999999-0000-0000-0000-000000000000"
REDIRECT_URI = "http://localhost:5173/api/v1/jira/callback"
CLIENT = ("app-id", "app-secret")
API_PREFIX = f"/ex/jira/{CLOUD}/rest/api/3"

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
        self.api_status: dict[str, int] = {}
        self.codes: set[str] = set()
        self.live_refresh: set[str] = set()
        self.live_access: set[str] = set()
        self.issued: list[str] = []
        self.refreshes: list[str] = []
        self._lock = threading.Lock()
        self.transport = httpx.MockTransport(self.handle)

    def authorize(self) -> str:
        """A pessoa consentiu: a Atlassian redireciona para o callback com este code."""
        code = f"code-{secrets.token_hex(8)}"
        self.codes.add(code)
        return code

    def consent(self, scopes: tuple[str, ...]) -> None:
        """O que se concede daqui em diante: vai para o site padrão e para o campo `scope` das
        respostas de token. `token_scope = None` tira esse campo da resposta."""
        self.sites = [site(CLOUD, scopes)]
        self.token_scope: str | None = " ".join((*scopes, "offline_access"))

    def revoke_refresh_tokens(self) -> None:
        self.live_refresh.clear()

    def _new(self, prefix: str, live: set[str]) -> str:
        token = f"{prefix}-{secrets.token_urlsafe(24)}"
        live.add(token)
        self.issued.append(token)
        return token

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if (url.host, url.path) == ("auth.atlassian.com", "/oauth/token"):
            return self._token(json.loads(request.content))
        if (url.host, url.path) == ("api.atlassian.com", "/oauth/token/accessible-resources"):
            return self._resources(request)
        if url.host == "api.atlassian.com" and url.path.startswith("/ex/jira/"):
            return self._jira(request)
        return httpx.Response(500, text=f"rota inesperada: {url}")

    def _token(self, body: dict) -> httpx.Response:
        if (body["client_id"], body["client_secret"]) != CLIENT:
            return httpx.Response(401, json={"error": "access_denied"})
        time.sleep(self.token_delay)
        with self._lock:
            if body["grant_type"] == "authorization_code":
                if body["code"] not in self.codes or body["redirect_uri"] != REDIRECT_URI:
                    return _invalid_grant()
                self.codes.discard(body["code"])
            else:
                self.refreshes.append(body["refresh_token"])
                if body["refresh_token"] not in self.live_refresh:
                    return _invalid_grant()
                self.live_refresh.discard(body["refresh_token"])
            payload = {
                "access_token": self._new("access", self.live_access),
                "refresh_token": self._new("refresh", self.live_refresh),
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
        route = path.removeprefix(API_PREFIX)
        if status := self.api_status.get(route):
            headers = {"Retry-After": "5"} if status == 429 else {}
            return httpx.Response(status, json={"errorMessages": ["recusado"]}, headers=headers)
        if route == "/mypermissions":
            allowed = request.url.params["issueKey"] == "PSR-431"
            return httpx.Response(
                200, json={"permissions": {"BROWSE_PROJECTS": {"havePermission": allowed}}}
            )
        if route == "/field":
            return httpx.Response(200, json=FIELDS)
        if route == "/issue/PSR-431":
            return httpx.Response(200, json=ISSUE)
        return httpx.Response(404, json={"errorMessages": ["não existe"]})
