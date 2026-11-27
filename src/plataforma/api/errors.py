import logging
import re
from contextvars import ContextVar
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException

from plataforma.auth import AuthError, AuthUnavailableError
from plataforma.domain import DomainError
from plataforma.gabarito.service import NotFoundError, PermissionDeniedError
from plataforma.runs.queue import IdempotencyConflictError
from plataforma.runs.service import FeedbackExistsError

logger = logging.getLogger(__name__)

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
REQUEST_ID_HEADER = "X-Request-ID"
_CLIENT_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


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
    IdempotencyConflictError: (409, "idempotency_conflict"),
    FeedbackExistsError: (409, "feedback_exists"),
    DomainError: (409, "domain_rule"),
    ValidationError: (422, "validation_error"),
}
HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    request_id = getattr(request.state, "request_id", request_id_var.get())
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
    response = error_response(request, status, code, str(exc))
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
    logger.error("erro inesperado", exc_info=exc, extra={"error_code": "internal_error"})
    return error_response(request, 500, "internal_error", "erro interno; informe o request_id")


def install_error_handlers(app: FastAPI) -> None:
    for exc_type in (ApiError, *ERRORS):
        app.add_exception_handler(exc_type, _known)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(HTTPException, _http)
    app.add_exception_handler(Exception, _unexpected)


def install_request_id(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id(request: Request, call_next):
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        value = incoming if _CLIENT_REQUEST_ID.match(incoming) else uuid4().hex
        request.state.request_id = value
        token = request_id_var.set(value)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = value
        return response
