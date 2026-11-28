import re
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

import httpx

from plataforma.config import ConfigError
from plataforma.jira.fields import JiraField

API = "/rest/api/3"
READ_ATTEMPTS = 3
MAX_RETRY_WAIT = 30
Sleep = Callable[[float], None]


class JiraError(Exception):
    pass


class JiraNotConnectedError(JiraError):
    """A pessoa não tem conexão OAuth com o Jira."""


class JiraReconnectRequiredError(JiraError):
    """A conexão OAuth existe, mas a Atlassian recusou o token: a pessoa precisa reconectar."""


class JiraAccess(Protocol):
    """Como a plataforma fala com o Jira em nome de alguém: API token (dev e CLI) ou OAuth 3LO.
    `sleep` é a espera entre leituras recusadas com 429 (nos testes, sem dormir)."""

    sleep: Sleep

    def client(self) -> httpx.Client: ...

    def can_read(self, issue_key: str) -> bool: ...


def retry_wait(response: httpx.Response) -> int | None:
    """Quantos segundos esperar antes de repetir a leitura: o `Retry-After` de um 429, até
    30 s. Sem o header em segundos, não repete."""
    header = response.headers.get("Retry-After", "")
    if response.status_code != 429 or not re.fullmatch(r"[0-9]+", header):
        return None
    return min(int(header), MAX_RETRY_WAIT)


def reread_on_429(send: Callable[[], httpx.Response], sleep: Sleep) -> httpx.Response:
    """Faz a leitura até 3 vezes enquanto o Jira responde 429 pedindo espera. A última
    resposta volta para quem chamou. Escrita não passa por aqui: depois de um PUT sem
    resposta certa, quem decide é a releitura do campo."""
    response = send()
    for _ in range(READ_ATTEMPTS - 1):
        wait = retry_wait(response)
        if wait is None:
            break
        sleep(wait)
        response = send()
    return response


def _read(
    http: httpx.Client, path: str, params: dict[str, str] | None, sleep: Sleep
) -> httpx.Response:
    """GET na API do Jira. Falha de transporte (timeout, conexão recusada) vira JiraError, como
    a resposta de erro: o run falha com jira_error, não com internal_error."""
    try:
        return reread_on_429(lambda: http.get(f"{API}{path}", params=params), sleep)
    except httpx.HTTPError as exc:
        raise JiraError(f"o Jira não respondeu em {path} ({type(exc).__name__})") from None


def can_read_issue(http: httpx.Client, issue_key: str, sleep: Sleep) -> bool:
    """Pergunta ao Jira se a pessoa vê a issue. 403 e 404 do próprio Jira valem como não."""
    response = _read(
        http, "/mypermissions", {"issueKey": issue_key, "permissions": "BROWSE_PROJECTS"}, sleep
    )
    if response.status_code in (403, 404):
        return False
    permissions = _json(response)["permissions"]
    return bool(permissions["BROWSE_PROJECTS"]["havePermission"])


class ApiTokenAccess:
    ENV = ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")

    def __init__(
        self,
        base_url: str,
        email: str,
        token: str,
        transport: httpx.BaseTransport | None = None,
        sleep: Sleep = time.sleep,
    ):
        self._base_url = base_url.rstrip("/")
        self._auth = (email, token)
        self._transport = transport
        self.sleep = sleep

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "ApiTokenAccess":
        missing = [name for name in cls.ENV if not env.get(name, "").strip()]
        if missing:
            raise ConfigError("variáveis do Jira ausentes: " + ", ".join(missing))
        return cls(*(env[name].strip() for name in cls.ENV))

    def client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._base_url,
            auth=self._auth,
            headers={"Accept": "application/json"},
            timeout=30.0,
            transport=self._transport,
        )

    def can_read(self, issue_key: str) -> bool:
        with self.client() as http:
            return can_read_issue(http, issue_key, self.sleep)


def _json(response: httpx.Response) -> Any:
    if response.is_error:
        raise JiraError(
            f"Jira respondeu {response.status_code} em {response.request.url.path}: "
            f"{response.text[:300]}"
        )
    return response.json()


class JiraClient:
    def __init__(self, access: JiraAccess):
        self.access = access

    def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        with self.access.client() as http:
            return _json(_read(http, path, params, self.access.sleep))

    def list_fields(self) -> list[JiraField]:
        return [JiraField(id=raw["id"], name=raw["name"]) for raw in self._get("/field")]

    def get_issue(self, issue_key: str, field_ids: list[str]) -> dict[str, Any]:
        return self._get(f"/issue/{issue_key}", {"fields": ",".join(field_ids)})

    def remote_links(self, issue_key: str) -> list[str]:
        """URL e globalId de cada remote link da issue (o Confluence põe o pageId no
        globalId)."""
        links = self._get(f"/issue/{issue_key}/remotelink")
        refs = [(link.get("object") or {}).get("url") for link in links]
        refs += [link.get("globalId") for link in links]
        return [ref for ref in refs if isinstance(ref, str) and ref]

    def edit_meta(self, issue_key: str) -> dict[str, Any]:
        """Os campos que quem chama pode editar na issue, cada um com o seu `schema`."""
        return self._get(f"/issue/{issue_key}/editmeta").get("fields", {})

    def issue_types(self, project: str) -> list[tuple[str, str]]:
        data = self._get(f"/issue/createmeta/{project}/issuetypes")
        return [(raw["id"], raw["name"]) for raw in data.get("issueTypes", data.get("values", []))]

    def fields_of_type(self, project: str, issue_type_id: str) -> list[JiraField]:
        data = self._get(f"/issue/createmeta/{project}/issuetypes/{issue_type_id}")
        return [
            JiraField(id=raw["fieldId"], name=raw["name"])
            for raw in data.get("fields", data.get("values", []))
        ]
