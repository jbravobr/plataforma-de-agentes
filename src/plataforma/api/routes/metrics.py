"""`GET /metrics`, fora de /api/v1 e do OpenAPI: é do coletor do Prometheus, não da web."""

import hmac

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse

from plataforma.api.deps import Context
from plataforma.api.errors import error_response
from plataforma.metrics import collect, render

router = APIRouter()

PROMETHEUS_TEXT = "text/plain; version=0.0.4; charset=utf-8"


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request, ctx: Context) -> Response:
    """Só com `Authorization: Bearer <PLATAFORMA_METRICS_TOKEN>`. Sem token configurado, a rota
    não existe (404); com token errado ou ausente, 401."""
    token = ctx.settings.metrics_token
    if token is None:
        return error_response(request, 404, "not_found", "Not Found")
    given = request.headers.get("Authorization", "").encode()
    expected = f"Bearer {token.get_secret_value()}".encode()
    if not hmac.compare_digest(given, expected):
        response = error_response(request, 401, "unauthenticated", "token de métricas inválido")
        response.headers["WWW-Authenticate"] = "Bearer"
        return response
    body = render(collect(ctx.engine, ctx.budget, ctx.clock()))
    return PlainTextResponse(body, media_type=PROMETHEUS_TEXT)
