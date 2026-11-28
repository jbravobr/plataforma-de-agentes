"""O comentário com o link da página publicada, no Jira (REST v3, ADF) ou no modo local."""

import json
import os
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from plataforma.generation.ports import FoundComment, PageLink, comment_lines
from plataforma.jira.access import API, JiraAccess, JiraError, reread_on_429
from plataforma.jira.adf import jira_value_to_text
from plataforma.proposals.ports import WriteForbiddenError

PAGE_SIZE = 100


def _has_marker(text: str, marker: str) -> bool:
    return marker in text.splitlines()


def link_adf(link: PageLink) -> dict[str, Any]:
    """Um parágrafo com uma linha por item de `comment_lines`; a URL vai como link."""
    lead, url, marker = comment_lines(link)
    content = [
        {"type": "text", "text": lead},
        {"type": "hardBreak"},
        {"type": "text", "text": url, "marks": [{"type": "link", "attrs": {"href": url}}]},
        {"type": "hardBreak"},
        {"type": "text", "text": marker},
    ]
    return {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": content}]}


class JiraComments:
    """Comentários da issue com o acesso de uma pessoa: na publicação, o de quem aprovou."""

    def __init__(self, access: JiraAccess):
        self._access = access

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            with self._access.client() as http:
                send = partial(http.request, method, f"{API}{path}", **kwargs)
                response = reread_on_429(send, self._access.sleep) if method == "GET" else send()
        except httpx.HTTPError as exc:
            raise JiraError(f"o Jira não respondeu em {path} ({type(exc).__name__})") from None
        if response.status_code == 403:
            raise WriteForbiddenError(f"o Jira recusou {method} em {path}")
        if response.is_error:
            raise JiraError(f"Jira respondeu {response.status_code} em {method} {path}")
        return response

    def find(self, issue_key: str, marker: str) -> FoundComment | None:
        start = 0
        while True:
            params = {"startAt": str(start), "maxResults": str(PAGE_SIZE)}
            data = self._send("GET", f"/issue/{issue_key}/comment", params=params).json()
            comments = data.get("comments", [])
            for comment in comments:
                text = jira_value_to_text(comment.get("body")) or ""
                if _has_marker(text, marker):
                    return FoundComment(id=str(comment["id"]), text=text)
            start += len(comments)
            if not comments or start >= data.get("total", 0):
                return None

    def create(self, issue_key: str, link: PageLink) -> None:
        self._send("POST", f"/issue/{issue_key}/comment", json={"body": link_adf(link)})

    def update(self, issue_key: str, comment_id: str, link: PageLink) -> None:
        path = f"/issue/{issue_key}/comment/{comment_id}"
        self._send("PUT", path, json={"body": link_adf(link)})


class LocalComments:
    """JIRA_ACCESS=snapshot (só local): os comentários de cada issue num JSON em
    `directory`, como o overlay dos campos."""

    def __init__(self, directory: Path):
        self._directory = directory

    def _path(self, issue_key: str) -> Path:
        return self._directory / f"{issue_key}.json"

    def comments(self, issue_key: str) -> list[dict[str, str]]:
        path = self._path(issue_key)
        return json.loads(path.read_text("utf-8")) if path.is_file() else []

    def _save(self, issue_key: str, comments: list[dict[str, str]]) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        partial = self._path(issue_key).with_suffix(".tmp")
        partial.write_text(json.dumps(comments, ensure_ascii=False, indent=2), "utf-8")
        os.replace(partial, self._path(issue_key))

    def find(self, issue_key: str, marker: str) -> FoundComment | None:
        return next(
            (
                FoundComment(id=comment["id"], text=comment["text"])
                for comment in self.comments(issue_key)
                if _has_marker(comment["text"], marker)
            ),
            None,
        )

    def create(self, issue_key: str, link: PageLink) -> None:
        comments = self.comments(issue_key)
        text = "\n".join(comment_lines(link))
        self._save(issue_key, [*comments, {"id": str(len(comments) + 1), "text": text}])

    def update(self, issue_key: str, comment_id: str, link: PageLink) -> None:
        text = "\n".join(comment_lines(link))
        comments = [
            {**comment, "text": text} if comment["id"] == comment_id else comment
            for comment in self.comments(issue_key)
        ]
        self._save(issue_key, comments)


class NoRemoteLinks:
    """Modo local: os snapshots não têm remote links; as páginas vêm das URLs do texto."""

    def remote_links(self, issue_key: str) -> list[str]:
        return []
