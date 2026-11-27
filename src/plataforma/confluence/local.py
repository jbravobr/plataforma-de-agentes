import json
import os
from pathlib import Path

from pydantic import ValidationError

from plataforma.config import ConfigError, Destination
from plataforma.confluence.ports import (
    ARTIFACT_PROPERTY,
    PAYLOAD_PROPERTY,
    ConfluenceRejectedError,
    Page,
    PageConflictError,
    pick_artifact,
)
from plataforma.domain import Frozen
from plataforma.generation.types import Attachment

URL = "http://confluence.local/wiki/spaces/{space}/pages/{id}"
FIRST_ID = 100_001


class LocalPage(Frozen):
    id: str
    space_key: str
    parent_id: str | None
    title: str
    version: int
    body: str
    properties: dict[str, str] = {}


def _write(path: Path, text: str) -> None:
    """Troca o arquivo inteiro de uma vez: quem lê nunca vê um JSON pela metade."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".tmp")
    partial.write_text(text, "utf-8")
    os.replace(partial, path)


class ConfluenceLocal:
    """JIRA_ACCESS=snapshot (só local): páginas em `pages/<id>.json` e anexos em
    `attachments/<id>/<nome>` dentro de `directory`, com versão. Existe para a demo e os
    testes, como o overlay do Jira; não finge ser o Confluence. A URL das páginas tem o
    formato do Confluence, então uma issue de snapshot pode citá-las no texto."""

    def __init__(self, directory: Path):
        self._directory = directory

    def _path(self, page_id: str) -> Path:
        return self._directory / "pages" / f"{page_id}.json"

    def _stored(self) -> list[LocalPage]:
        return [self._load(path) for path in sorted((self._directory / "pages").glob("*.json"))]

    @staticmethod
    def _load(path: Path) -> LocalPage:
        try:
            return LocalPage.model_validate_json(path.read_text("utf-8"))
        except (OSError, ValidationError) as exc:
            raise ConfigError(f"{path}: página local inválida: {exc}") from exc

    def _save(self, page: LocalPage) -> None:
        _write(self._path(page.id), page.model_dump_json(indent=2))

    def stored(self, page_id: str) -> LocalPage | None:
        path = self._path(page_id)
        return self._load(path) if path.is_file() else None

    @staticmethod
    def _page(stored: LocalPage) -> Page:
        return Page(
            id=stored.id,
            title=stored.title,
            version=stored.version,
            body=stored.body,
            url=URL.format(space=stored.space_key, id=stored.id),
            payload_hash=stored.properties.get(PAYLOAD_PROPERTY),
        )

    def page(self, page_id: str) -> Page | None:
        found = self.stored(page_id)
        return self._page(found) if found else None

    def parent_id(self, destination: Destination) -> str:
        """Página-pai por título que não existe é criada vazia: o modo local faz as vezes de
        um site que já tem a página."""
        if destination.parent_id is not None:
            return destination.parent_id
        for page in self._stored():
            same_space = page.space_key == destination.space_key
            if same_space and page.title == destination.parent_title:
                return page.id
        return self.create(destination.space_key, None, destination.parent_title, "").id

    def find_artifact(self, parent_id: str, artifact_id: str, title: str) -> Page | None:
        children = [
            (page.properties.get(ARTIFACT_PROPERTY), page.title, page)
            for page in self._stored()
            if page.parent_id == parent_id
        ]
        found = pick_artifact(children, artifact_id, title)
        return None if found is None else self._page(found)

    def create(self, space_key: str, parent_id: str | None, title: str, body: str) -> Page:
        stored = self._stored()
        if any(page.space_key == space_key and page.title == title for page in stored):
            raise ConfluenceRejectedError(f"já existe uma página {title!r} em {space_key}")
        page_id = str(max((int(page.id) + 1 for page in stored), default=FIRST_ID))
        page = LocalPage(
            id=page_id,
            space_key=space_key,
            parent_id=parent_id,
            title=title,
            version=1,
            body=body,
        )
        self._save(page)
        return self._page(page)

    def update(self, page_id: str, title: str, body: str, version: int) -> Page:
        current = self.stored(page_id)
        if current is None or current.version + 1 != version:
            raise PageConflictError(f"a página {page_id} não está na versão {version - 1}")
        page = current.model_copy(update={"title": title, "body": body, "version": version})
        self._save(page)
        return self._page(page)

    def set_property(self, page_id: str, key: str, value: str) -> None:
        current = self.stored(page_id)
        self._save(current.model_copy(update={"properties": {**current.properties, key: value}}))

    def attach(self, page_id: str, attachment: Attachment) -> None:
        _write(self._directory / "attachments" / page_id / attachment.name, attachment.content)

    def attachment(self, page_id: str, name: str) -> str | None:
        path = self._directory / "attachments" / page_id / name
        return path.read_text("utf-8") if path.is_file() else None

    def dump(self) -> list[dict]:
        """Todas as páginas como dicionários, para os testes compararem."""
        return [json.loads(page.model_dump_json()) for page in self._stored()]
