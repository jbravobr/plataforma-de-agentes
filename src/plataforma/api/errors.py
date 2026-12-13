import logging
import re
import time
from uuid import uuid4

import anthropic
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException

from plataforma.agents import AgentNotFoundError
from plataforma.auth import AuthError, AuthUnavailableError
from plataforma.budget import BudgetExceededError
from plataforma.builder.assistant import AssistantOutputError, AssistantRefusedError
from plataforma.builder.github import GitHubError, GitHubForbiddenError
from plataforma.builder.types import (
    BuilderUnavailableError,
    ConversationChangedError,
    DiffMismatchError,
    NotApprovableError,
    SecretInMessageError,
)
from plataforma.confluence.ports import ConfluenceError
from plataforma.domain import DomainError, InvalidTransitionError
from plataforma.gabarito.service import NotFoundError, PermissionDeniedError
from plataforma.jira.access import JiraNotConnectedError, JiraReconnectRequiredError
from plataforma.jira.connection import OAuthNotConfiguredError
from plataforma.logs import bound
from plataforma.mandates.lifecycle import MandateChangedError, NotOwnerError, SameEditorError
from plataforma.mandates.repository import OpenDraftExistsError
from plataforma.mandates.rules import (
    IncompleteMandateError,
    UnknownAgentError,
    UnknownFieldError,
)
from plataforma.modelo.gateway import failure_log_fields
from plataforma.modelo.provedor import ErroDoProvedor
from plataforma.proposals.repository import PayloadMismatchError, ProposalExpiredError
from plataforma.proposals.service import PublishScopeMissingError, WriteScopeMissingError
from plataforma.runs.queue import IdempotencyConflictError
from plataforma.runs.service import FeedbackExistsError
from plataforma.runs.types import PayloadExpiredError
from plataforma.workflows.definition import UnknownStepError, WorkflowNotFoundError

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
_CLIENT_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ApiError(Exception):
    """Erro com status e código estável decididos por quem levanta."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


ERRORS: dict[type[Exception], tuple[int, str]] = {
    AuthError: (401, "unauthenticated"),
    AuthUnavailableError: (503, "auth_unavailable"),
    PermissionDeniedError: (403, "permission_denied"),
    NotFoundError: (404, "not_found"),
    AgentNotFoundError: (404, "not_found"),
    WorkflowNotFoundError: (404, "not_found"),
    UnknownStepError: (422, "validation_error"),
    IdempotencyConflictError: (409, "idempotency_conflict"),
    BudgetExceededError: (429, "budget_exceeded"),
    FeedbackExistsError: (409, "feedback_exists"),
    JiraNotConnectedError: (409, "jira_not_connected"),
    JiraReconnectRequiredError: (409, "jira_reconnect_required"),
    OAuthNotConfiguredError: (503, "jira_oauth_not_configured"),
    InvalidTransitionError: (409, "invalid_transition"),
    IncompleteMandateError: (409, "incomplete_mandate"),
    UnknownFieldError: (409, "unknown_field"),
    UnknownAgentError: (409, "unknown_agent"),
    OpenDraftExistsError: (409, "open_draft_exists"),
    SameEditorError: (409, "same_editor_cannot_approve"),
    MandateChangedError: (409, "mandate_changed"),
    NotOwnerError: (409, "not_owner"),
    PayloadMismatchError: (409, "payload_mismatch"),
    ProposalExpiredError: (409, "proposal_expired"),
    WriteScopeMissingError: (409, "jira_write_scope_missing"),
    PublishScopeMissingError: (409, "confluence_scope_missing"),
    BuilderUnavailableError: (503, "builder_unavailable"),
    SecretInMessageError: (422, "secret_in_message"),
    NotApprovableError: (409, "not_approvable"),
    DiffMismatchError: (409, "diff_mismatch"),
    ConversationChangedError: (409, "conversation_changed"),
    PayloadExpiredError: (409, "payload_expired"),
    AssistantRefusedError: (502, "llm_refusal"),
    AssistantOutputError: (502, "invalid_llm_output"),
    GitHubForbiddenError: (502, "github_forbidden"),
    GitHubError: (502, "github_error"),
    ConfluenceError: (502, "confluence_error"),
    anthropic.APIError: (502, "llm_error"),
    ErroDoProvedor: (502, "llm_error"),
    DomainError: (409, "domain_rule"),
    ValidationError: (422, "validation_error"),
}
HTTP_CODES = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
}
BUDGET_EXCEEDED = {
    429: {
        "model": ErrorBody,
        "description": "budget_exceeded: o gasto do dia (UTC) de um orçamento que o pedido usa "
        "já chegou ao teto; a mensagem traz a chave, o gasto e o limite",
    }
}


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "-")
    body = ErrorBody(code=code, message=message, request_id=request_id)
    return JSONResponse(
        body.model_dump(), status_code=status, headers={REQUEST_ID_HEADER: request_id}
    )


def _status_and_code(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, ApiError):
        return exc.status, exc.code
    for cls in type(exc).__mro__:
        if cls in ERRORS:
            return ERRORS[cls]
    raise exc


async def _known(request: Request, exc: Exception) -> JSONResponse:
    status, code = _status_and_code(exc)
    message = str(exc)
    if code == "llm_error":
        # O texto do provedor traz o stderr do claude ou a resposta do gateway.
        request_id = getattr(request.state, "request_id", "-")
        extra = {"error_code": code, "request_id": request_id, **failure_log_fields(exc)}
        logger.warning("o provedor de modelo falhou", extra=extra)
        message = "o modelo de linguagem não respondeu"
    response = error_response(request, status, code, message)
    if status == 401:
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _validation(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    problems = "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors()
    )
    return error_response(request, 422, "validation_error", problems)


async def _http(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    code = HTTP_CODES.get(exc.status_code, "http_error")
    return error_response(request, exc.status_code, code, str(exc.detail))


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "-")
    extra = {"error_code": "internal_error", "request_id": request_id}
    logger.error("erro inesperado", exc_info=exc, extra=extra)
    return error_response(request, 500, "internal_error", "erro interno; informe o request_id")


def install_error_handlers(app: FastAPI) -> None:
    for exc_type in (ApiError, *ERRORS):
        app.add_exception_handler(exc_type, _known)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(HTTPException, _http)
    app.add_exception_handler(Exception, _unexpected)


def request_id_of(incoming: str) -> str:
    """O request id que o cliente mandou, se o valor inteiro tem o formato; senão, um novo."""
    return incoming if _CLIENT_REQUEST_ID.fullmatch(incoming) else uuid4().hex


def install_request_context(app: FastAPI) -> None:
    """request_id em toda resposta e em todo log da requisição, mais uma linha por requisição."""

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        value = request_id_of(request.headers.get(REQUEST_ID_HEADER, ""))
        request.state.request_id = value
        started = time.perf_counter()
        with bound(request_id=value):
            response = await call_next(request)
            route = request.scope.get("route")
            logger.info(
                "requisição",
                extra={
                    "method": request.method,
                    "route": getattr(route, "path", "sem rota"),
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                },
            )
        response.headers[REQUEST_ID_HEADER] = value
        return response
