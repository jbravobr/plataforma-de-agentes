"""O Builder em nome de uma pessoa: conversar, aprovar e acompanhar o PR ou a issue. Só quem
pediu vê o pedido. A conversa lê o commit-base no GitHub e chama o assistente na própria
requisição; a escrita no GitHub é do worker, depois da aprovação."""

import logging
from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from plataforma.budget import BUILDER, Budget
from plataforma.builder.assistant import Assistant, catalog_of
from plataforma.builder.drafting import draft_of, secrets
from plataforma.builder.github import GitHub, GitHubError, Opened
from plataforma.builder.repository import BuilderRequests
from plataforma.builder.types import (
    BuilderRequest,
    BuilderUnavailableError,
    Draft,
    LinkKind,
    Message,
    SecretInMessageError,
    branch_of,
    transition,
)
from plataforma.config import BuilderConfig, PlatformConfig
from plataforma.domain import Frozen
from plataforma.gabarito.service import NotFoundError
from plataforma.identity import User
from plataforma.modelo.medidor import cobrar

logger = logging.getLogger(__name__)

READ: dict[LinkKind, Callable[[GitHub, int], Opened]] = {
    "pull_request": GitHub.pull,
    "issue": GitHub.issue,
}


class BuilderInfo(Frozen):
    available: bool
    repo: str | None
    base_branch: str | None
    reason: str | None


class BuilderService:
    def __init__(
        self,
        requests: BuilderRequests,
        assistant: Assistant,
        github: GitHub | None,
        config: PlatformConfig,
        clock: Callable[[], datetime],
        budget: Budget,
        new_id: Callable[[], UUID] = uuid4,
    ):
        self._requests = requests
        self._assistant = assistant
        self._github = github
        self._config = config
        self._clock = clock
        self._budget = budget
        self._new_id = new_id

    def info(self) -> BuilderInfo:
        builder = self._config.builder
        reason = None
        if builder is None:
            reason = "falta [builder] no platform.toml"
        elif self._github is None:
            reason = "falta GITHUB_TOKEN no ambiente da API e do worker"
        return BuilderInfo(
            available=reason is None,
            repo=builder and builder.repo,
            base_branch=builder and builder.base_branch,
            reason=reason,
        )

    def _require(self) -> tuple[GitHub, BuilderConfig]:
        info = self.info()
        if not info.available:
            raise BuilderUnavailableError(f"o Builder está indisponível: {info.reason}")
        assert self._github is not None and self._config.builder is not None
        return self._github, self._config.builder

    def _asked(self, text: str) -> Message:
        """A mensagem da pessoa, recusada antes de chamar o modelo ou gravar se parece trazer
        um segredo: ela entraria na conversa e no corpo do PR ou da issue."""
        if secrets({"message": text}):
            raise SecretInMessageError(
                "a mensagem parece trazer um segredo (token, chave ou senha); o Builder não "
                "guarda nem envia segredo. Tire-o e mande de novo"
            )
        return Message(role="person", text=text, at=self._clock())

    def _answer(self, request_id: UUID, messages: list[Message]) -> tuple[Draft, Message]:
        """Cada resposta do assistente conta no orçamento `builder`; com o gasto do dia e as
        respostas em andamento no teto, nem o GitHub nem o assistente são chamados."""
        github, builder = self._require()
        with self._budget.spending(BUILDER, request_id) as spent:
            cobrar(self._assistant.model_alias)
            base = github.snapshot(builder.base_branch)
            reply, usage = self._assistant.reply(messages, catalog_of(base.files))
            spent(self._assistant.model_alias, usage)
        draft = draft_of(
            reply,
            base,
            asked=[message.text for message in messages if message.role == "person"],
            repo=builder.repo,
            base_branch=builder.base_branch,
            branch=branch_of(request_id),
            config=self._config,
        )
        text = (
            reply.message
            if draft.reply is not None
            else "A resposta do assistente foi recusada e descartada: " + "; ".join(draft.refused)
        )
        return draft, Message(role="builder", text=text, at=self._clock())

    def start(self, user: User, text: str, idempotency_key: str) -> tuple[BuilderRequest, bool]:
        """Pedido repetido (mesma chave) devolve o pedido que já existe, sem chamar o modelo."""
        existing = self._requests.find(user.id, idempotency_key)
        if existing is not None:
            return existing, False
        asked = self._asked(text)
        request_id = self._new_id()
        draft, answer = self._answer(request_id, [asked])
        return self._requests.create(request_id, user.id, idempotency_key, [asked, answer], draft)

    def say(self, user: User, request_id: UUID, text: str) -> BuilderRequest:
        """Uma mensagem nova refaz o rascunho; só antes da aprovação, ou depois de stale."""
        request = self.visible(user, request_id)
        transition(request.status, "revise")
        asked = self._asked(text)
        draft, answer = self._answer(request.id, [*request.messages, asked])
        return self._requests.revise(request.id, len(request.messages), [asked, answer], draft)

    def approve(self, user: User, request_id: UUID, shown_hash: str) -> BuilderRequest:
        self.visible(user, request_id)
        return self._requests.approve(request_id, user.id, shown_hash)

    def visible(self, user: User, request_id: UUID) -> BuilderRequest:
        request = self._requests.get(request_id)
        if request is None or request.requested_by != user.id:
            raise NotFoundError(f"pedido ao Builder {request_id} não encontrado")
        return request

    def detail(self, user: User, request_id: UUID) -> BuilderRequest:
        """O pedido, com o estado do PR ou da issue aberto lido agora do GitHub. Se o GitHub
        não responde, fica o último estado lido."""
        request = self.visible(user, request_id)
        link = request.link
        if link is None or link.state != "open" or self._github is None:
            return request
        try:
            now = READ[link.kind](self._github, link.number)
        except GitHubError as exc:
            logger.warning("estado do PR não lido", extra={"error": str(exc)})
            return request
        fresh = link.model_copy(update={"state": now.state, "checked_at": self._clock()})
        return self._requests.update_link(request.id, fresh)

    def mine(self, user: User, limit: int) -> list[BuilderRequest]:
        return self._requests.mine(user.id, limit)
