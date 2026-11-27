"""Confluence Cloud pela API REST, com o acesso de uma pessoa (OAuth pelo gateway
`api.atlassian.com/ex/confluence/{cloudId}`, ou API token no próprio site).

Leituras pela v1 `GET /wiki/rest/api/content/search` (CQL), que aceita o escopo clássico
`search:confluence` e expande corpo, versão, espaço e propriedades. Página e propriedade se
escrevem pela v2, que só aceita escopos granulares (`write:page:confluence`,
`read:page:confluence`); anexo, pela v1 com `write:confluence-file`."""

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from plataforma.config import ConfigError, Destination
from plataforma.confluence.ports import (
    ARTIFACT_PROPERTY,
    PAYLOAD_PROPERTY,
    ConfluenceError,
    ConfluenceForbiddenError,
    ConfluenceRejectedError,
    Page,
    PageConflictError,
    pick_artifact,
)
from plataforma.generation.types import Attachment

SEARCH = "/wiki/rest/api/content/search"
V2 = "/wiki/api/v2"
ATTACHMENTS = "/wiki/rest/api/content/{page_id}/child/attachment"
PAGE_EXPAND = "body.storage,version,space"
CHILD_EXPAND = "body.storage,version,space,metadata.properties"
VERSION_MESSAGE = "Publicado pela plataforma depois de aprovação"
ERRORS: dict[int, type[ConfluenceError]] = {
    400: ConfluenceRejectedError,
    401: ConfluenceForbiddenError,
    403: ConfluenceForbiddenError,
    409: PageConflictError,
}


def cql_text(value: str) -> str:
    """Valor entre aspas numa consulta CQL."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _property(raw: dict[str, Any], key: str) -> Any:
    """O valor de uma propriedade de conteúdo vinda de `expand=metadata.properties`: um mapa
    pela chave ou uma lista `results`."""
    properties = raw.get("metadata", {}).get("properties", {}) or {}
    entries = properties.get("results") if "results" in properties else properties.values()
    for entry in entries or []:
        if isinstance(entry, dict) and entry.get("key") == key:
            return entry.get("value")
    return None


def _url(base: str, links: dict[str, Any]) -> str:
    return base.rstrip("/") + links.get("webui", "")


class ConfluenceClient:
    def __init__(self, client: Callable[[], httpx.Client]):
        self._client = client

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            with self._client() as http:
                return http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ConfluenceError(
                f"o Confluence não respondeu em {path} ({type(exc).__name__})"
            ) from None

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        if response.is_error:
            error = ERRORS.get(response.status_code, ConfluenceError)
            raise error(
                f"Confluence respondeu {response.status_code} em {response.request.url.path}"
            )
        try:
            return response.json()
        except ValueError:
            raise ConfluenceError("o Confluence devolveu algo que não é JSON") from None

    def _search(self, cql: str, expand: str) -> tuple[list[dict[str, Any]], str]:
        """Todos os resultados da consulta, seguindo o cursor de `_links.next`, e a URL base
        do site para montar o link das páginas."""
        params = {"cql": cql, "expand": expand, "limit": "100"}
        results: list[dict[str, Any]] = []
        while True:
            data = self._json(self._send("GET", SEARCH, params=params))
            results += data.get("results", [])
            links = data.get("_links", {})
            cursor = parse_qs(urlsplit(links.get("next") or "").query).get("cursor")
            if not cursor:
                return results, links.get("base", "")
            params = {**params, "cursor": cursor[0]}

    @staticmethod
    def _page(raw: dict[str, Any], base: str) -> Page:
        return Page(
            id=str(raw["id"]),
            title=raw["title"],
            version=raw["version"]["number"],
            body=raw.get("body", {}).get("storage", {}).get("value", ""),
            url=_url(base, raw.get("_links", {})),
            payload_hash=_property(raw, PAYLOAD_PROPERTY),
        )

    def page(self, page_id: str) -> Page | None:
        """A busca só devolve o que a pessoa vê; 401 e 403 (escopo ou permissão) também
        contam como não lê."""
        try:
            found, base = self._search(f"id={int(page_id)} and type=page", PAGE_EXPAND)
        except ConfluenceForbiddenError:
            return None
        return self._page(found[0], base) if found else None

    def parent_id(self, destination: Destination) -> str:
        if destination.parent_id is not None:
            return destination.parent_id
        cql = (
            f"space={cql_text(destination.space_key)} and type=page "
            f"and title={cql_text(destination.parent_title)}"
        )
        found, _ = self._search(cql, "version")
        if not found:
            raise ConfigError(
                f"página-pai {destination.parent_title!r} não encontrada no espaço "
                f"{destination.space_key}"
            )
        return str(found[0]["id"])

    def find_artifact(self, parent_id: str, artifact_id: str, title: str) -> Page | None:
        found, base = self._search(f"parent={int(parent_id)} and type=page", CHILD_EXPAND)
        children = [(_property(raw, ARTIFACT_PROPERTY), raw["title"], raw) for raw in found]
        raw = pick_artifact(children, artifact_id, title)
        return None if raw is None else self._page(raw, base)

    def _space_id(self, parent_id: str, space_key: str) -> str:
        found, _ = self._search(f"id={int(parent_id)}", "space")
        space = found[0].get("space", {}) if found else {}
        if space.get("key") != space_key:
            raise ConfigError(f"a página-pai {parent_id} não está no espaço {space_key}")
        return str(space["id"])

    def _written(self, data: dict[str, Any]) -> Page:
        links = data.get("_links", {})
        return Page(
            id=str(data["id"]),
            title=data["title"],
            version=data["version"]["number"],
            body=data.get("body", {}).get("storage", {}).get("value", ""),
            url=_url(links.get("base", ""), links),
        )

    def create(self, space_key: str, parent_id: str, title: str, body: str) -> Page:
        content = {
            "spaceId": self._space_id(parent_id, space_key),
            "status": "current",
            "title": title,
            "parentId": parent_id,
            "body": {"representation": "storage", "value": body},
        }
        return self._written(self._json(self._send("POST", f"{V2}/pages", json=content)))

    def update(self, page_id: str, title: str, body: str, version: int) -> Page:
        content = {
            "id": page_id,
            "status": "current",
            "title": title,
            "body": {"representation": "storage", "value": body},
            "version": {"number": version, "message": VERSION_MESSAGE},
        }
        path = f"{V2}/pages/{int(page_id)}"
        return self._written(self._json(self._send("PUT", path, json=content)))

    def set_property(self, page_id: str, key: str, value: str) -> None:
        path = f"{V2}/pages/{int(page_id)}/properties"
        found = self._json(self._send("GET", path, params={"key": key})).get("results", [])
        if not found:
            self._json(self._send("POST", path, json={"key": key, "value": value}))
            return
        current = found[0]
        change = {
            "key": key,
            "value": value,
            "version": {"number": current["version"]["number"] + 1},
        }
        self._json(self._send("PUT", f"{path}/{current['id']}", json=change))

    def attach(self, page_id: str, attachment: Attachment) -> None:
        content = attachment.content.encode("utf-8")
        self._json(
            self._send(
                "PUT",
                ATTACHMENTS.format(page_id=int(page_id)),
                headers={"X-Atlassian-Token": "nocheck"},
                files={"file": (attachment.name, content, attachment.media_type)},
                data={"minorEdit": "true"},
            )
        )
