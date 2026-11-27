"""O Confluence Cloud de um site, depois da autenticação, para httpx.MockTransport.

Cobre o que a plataforma usa: busca CQL da v1 com corpo, versão, espaço e propriedades
expandidos; páginas e propriedades da v2; anexos da v1. Como no Confluence, a busca só
devolve o que a pessoa vê (`hidden[page_id]` = quem não vê), a atualização recusa versão que
não é a atual + 1 (409) e o título é único no espaço (400). Guarda cada requisição; `status`
força uma resposta por rota ou por método e rota.
"""

import json
import re
from collections.abc import Callable
from email.parser import BytesParser
from email.policy import default

import httpx

WIKI = "https://org.atlassian.net/wiki"
SPACE_ID = "425988"
HOME = "426096"
_CQL = {
    "id": re.compile(r"\bid=(\d+)"),
    "parent": re.compile(r"\bparent=(\d+)"),
    "space": re.compile(r'\bspace="([^"]*)"'),
    "title": re.compile(r'\btitle="((?:[^"\\]|\\.)*)"'),
}


def _multipart(request: httpx.Request) -> dict[str, tuple[str | None, bytes, str]]:
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    message = BytesParser(policy=default).parsebytes(head + request.content)
    return {
        part.get_param("name", header="content-disposition"): (
            part.get_filename(),
            part.get_payload(decode=True),
            part.get_content_type(),
        )
        for part in message.iter_parts()
    }


def _property_view(key: str, prop: dict) -> dict:
    return {
        "id": prop["id"],
        "key": key,
        "value": prop["value"],
        "version": {"number": prop["version"]},
    }


class FakeConfluenceApi:
    def __init__(self, owner_of: Callable[[httpx.Request], str | None] = lambda _r: None):
        self.pages: dict[str, dict] = {}
        self.hidden: dict[str, set[str | None]] = {}
        self.status: dict[str, int] = {}
        self.requests: list[httpx.Request] = []
        self._owner_of = owner_of
        self._ids = iter(range(900_001, 999_999))
        self.add_page(HOME, "Arquitetura", "<p>Espaço da arquitetura.</p>", parent=None)

    def add_page(
        self, page_id: str, title: str, body: str, *, parent: str | None = HOME, version: int = 1
    ) -> dict:
        self.pages[page_id] = {
            "id": page_id,
            "space": "ARQ",
            "parent": parent,
            "title": title,
            "version": version,
            "body": body,
            "properties": {},
            "attachments": {},
        }
        return self.pages[page_id]

    def edit(self, page_id: str, body: str) -> None:
        """Uma pessoa edita a página pela interface: versão nova."""
        page = self.pages[page_id]
        page["body"], page["version"] = body, page["version"] + 1

    def writes(self) -> list[httpx.Request]:
        return [request for request in self.requests if request.method != "GET"]

    def children(self, parent: str) -> list[dict]:
        return [page for page in self.pages.values() if page["parent"] == parent]

    def _raw(self, page: dict) -> dict:
        return {
            "id": page["id"],
            "type": "page",
            "status": "current",
            "title": page["title"],
            "space": {"id": int(SPACE_ID), "key": page["space"]},
            "version": {"number": page["version"]},
            "body": {"storage": {"value": page["body"], "representation": "storage"}},
            "metadata": {
                "properties": {
                    key: _property_view(key, prop) for key, prop in page["properties"].items()
                }
            },
            "_links": {"webui": f"/spaces/{page['space']}/pages/{page['id']}"},
        }

    def handle(self, request: httpx.Request, route: str) -> httpx.Response:
        self.requests.append(request)
        status = self.status.get(f"{request.method} {route}") or self.status.get(route)
        if status:
            return httpx.Response(status, json={"message": "recusado"})
        if route == "/wiki/rest/api/content/search":
            return self._search(request)
        if match := re.fullmatch(r"/wiki/rest/api/content/(\d+)/child/attachment", route):
            return self._attach(request, match.group(1))
        if route == "/wiki/api/v2/pages" and request.method == "POST":
            return self._create(json.loads(request.content))
        if match := re.fullmatch(r"/wiki/api/v2/pages/(\d+)", route):
            return self._update(match.group(1), json.loads(request.content))
        if match := re.fullmatch(r"/wiki/api/v2/pages/(\d+)/properties(?:/(\d+))?", route):
            return self._property(request, *match.groups())
        return httpx.Response(404, json={"message": f"rota desconhecida {route}"})

    def _visible(self, page: dict, who: str | None, wanted: dict[str, str]) -> bool:
        title = wanted.get("title", "").replace('\\"', '"')
        return (
            who not in self.hidden.get(page["id"], set())
            and wanted.get("id", page["id"]) == page["id"]
            and wanted.get("parent", page["parent"]) == page["parent"]
            and wanted.get("space", page["space"]) == page["space"]
            and ("title" not in wanted or page["title"] == title)
        )

    def _search(self, request: httpx.Request) -> httpx.Response:
        cql = request.url.params["cql"]
        who = self._owner_of(request)
        wanted = {name: m.group(1) for name, pattern in _CQL.items() if (m := pattern.search(cql))}
        found = [
            self._raw(page) for page in self.pages.values() if self._visible(page, who, wanted)
        ]
        body = {"results": found, "size": len(found), "_links": {"base": WIKI}}
        return httpx.Response(200, json=body)

    def _written(self, page: dict) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": page["id"],
                "title": page["title"],
                "spaceId": SPACE_ID,
                "parentId": page["parent"],
                "version": {"number": page["version"]},
                "body": {"storage": {"value": page["body"], "representation": "storage"}},
                "_links": {"webui": f"/spaces/{page['space']}/pages/{page['id']}", "base": WIKI},
            },
        )

    def _create(self, content: dict) -> httpx.Response:
        if content.get("spaceId") != SPACE_ID or content["body"]["representation"] != "storage":
            return httpx.Response(400, json={"errors": [{"title": "espaço ou corpo"}]})
        if any(page["title"] == content["title"] for page in self.pages.values()):
            return httpx.Response(400, json={"errors": [{"title": "título já existe"}]})
        page_id = str(next(self._ids))
        body = content["body"]["value"]
        return self._written(
            self.add_page(page_id, content["title"], body, parent=content["parentId"])
        )

    def _update(self, page_id: str, content: dict) -> httpx.Response:
        page = self.pages.get(page_id)
        if page is None:
            return httpx.Response(404, json={"message": "não existe"})
        if content["version"]["number"] != page["version"] + 1:
            return httpx.Response(409, json={"message": "versão desatualizada"})
        page.update(
            title=content["title"], body=content["body"]["value"], version=page["version"] + 1
        )
        return self._written(page)

    def _property(
        self, request: httpx.Request, page_id: str, property_id: str | None
    ) -> httpx.Response:
        properties = self.pages[page_id]["properties"]
        if request.method == "GET":
            key = request.url.params.get("key")
            found = [
                _property_view(name, p) for name, p in properties.items() if key in (None, name)
            ]
            return httpx.Response(200, json={"results": found})
        content = json.loads(request.content)
        current = properties.get(content["key"])
        if request.method == "POST":
            if current is not None:
                return httpx.Response(409, json={"message": "propriedade já existe"})
            new = {"id": str(next(self._ids)), "value": content["value"], "version": 1}
            properties[content["key"]] = new
        elif current is None or current["id"] != property_id:
            return httpx.Response(404, json={"message": "propriedade não existe"})
        elif content["version"]["number"] != current["version"] + 1:
            return httpx.Response(409, json={"message": "versão desatualizada"})
        else:
            current.update(value=content["value"], version=current["version"] + 1)
        return httpx.Response(200, json={"key": content["key"], "value": content["value"]})

    def _attach(self, request: httpx.Request, page_id: str) -> httpx.Response:
        if request.method != "PUT" or request.headers.get("X-Atlassian-Token") != "nocheck":
            return httpx.Response(403, json={"message": "XSRF check failed"})
        name, content, media_type = _multipart(request)["file"]
        versions = self.pages[page_id]["attachments"].setdefault(name, [])
        versions.append((content.decode("utf-8"), media_type))
        return httpx.Response(200, json={"results": [{"title": name}]})


def site_transport(confluence: FakeConfluenceApi) -> httpx.MockTransport:
    """O mesmo Confluence atrás do próprio site (API token), sem o prefixo do gateway."""
    return httpx.MockTransport(lambda request: confluence.handle(request, request.url.path))
