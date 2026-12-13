from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from plataforma import conexoes
from plataforma.banco import abrir, gravar, ler
from plataforma.configuracoes import (
    LER_ATLASSIAN,
    LER_MODELO,
    Atlassian,
    AtlassianEnviado,
    AtlassianVisto,
    CamposInvalidos,
    Gateway,
    GatewayVisto,
    Headless,
    HeadlessVisto,
    ModeloEnviado,
    completar_atlassian,
    completar_modelo,
    ver_atlassian,
    ver_modelo,
)

CONFIRA = "Confira os campos marcados."
MENSAGENS = {
    "missing": "Preencha este campo.",
    "string_type": "Preencha este campo.",
    "literal_error": "Escolha uma das opções.",
    "union_tag_invalid": "Escolha Claude Code (headless) ou Gateway corporativo (LiteLLM).",
    "union_tag_not_found": "Escolha Claude Code (headless) ou Gateway corporativo (LiteLLM).",
    "extra_forbidden": "A plataforma não conhece este campo.",
}
MODOS = {"headless", "gateway"}
LOCAIS = ("localhost", "127.0.0.1")
ESCRITAS = {"POST", "PUT", "PATCH", "DELETE"}


def _campo(local: Sequence[Any]) -> str:
    """O nome do campo como a web o conhece: sem o "body", sem o modo e com ponto entre níveis."""
    partes = [str(parte) for parte in local]
    if partes[:1] == ["body"]:
        partes = partes[1:]
    if partes[:1] and partes[0] in MODOS:
        partes = partes[1:]
    return ".".join(partes) or "modo"


def _invalido(campos: dict[str, str]) -> JSONResponse:
    return JSONResponse({"erro": CONFIRA, "campos": campos}, status_code=422)


def _pedido_invalido(_: Request, exc: RequestValidationError) -> JSONResponse:
    campos: dict[str, str] = {}
    for erro in exc.errors():
        campos.setdefault(_campo(erro["loc"]), MENSAGENS.get(erro["type"], erro["msg"]))
    return _invalido(campos)


def _sem_segredo(_: Request, exc: CamposInvalidos) -> JSONResponse:
    return _invalido(exc.campos)


async def _mesma_origem(
    request: Request, seguir: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Uma escrita que o navegador manda de outra página, com o Origin dela, não entra."""
    origem = request.headers.get("origin")
    de_fora = origem is not None and urlsplit(origem).netloc != request.headers.get("host")
    if request.method in ESCRITAS and de_fora:
        return JSONResponse({"erro": "Pedido de outra origem recusado."}, status_code=403)
    return await seguir(request)


def criar_app(
    dados: Path,
    web: Path | None,
    endereco_do_atlassian: Callable[[str], str] = lambda site: site,
    hosts: Sequence[str] = (),
) -> FastAPI:
    """A API em /api e, quando há `web`, a web compilada na raiz.

    Só atende pedidos para localhost, 127.0.0.1 e os `hosts` que o operador configurar, contra
    DNS rebinding. `endereco_do_atlassian` diz para onde vão as chamadas do teste da Atlassian;
    os testes trocam o site por um servidor falso."""
    banco = abrir(dados)
    app = FastAPI(title="Plataforma de agentes", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_exception_handler(RequestValidationError, _pedido_invalido)
    app.add_exception_handler(CamposInvalidos, _sem_segredo)
    app.middleware("http")(_mesma_origem)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*LOCAIS, *hosts])

    def modelo_guardado() -> Headless | Gateway | None:
        guardado = ler(banco, "modelo")
        return None if guardado is None else LER_MODELO.validate_python(guardado)

    def atlassian_guardado() -> Atlassian | None:
        guardado = ler(banco, "atlassian")
        return None if guardado is None else LER_ATLASSIAN.validate_python(guardado)

    @app.get("/api/saude")
    def saude() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/configuracoes/modelo")
    def ver_o_modelo() -> HeadlessVisto | GatewayVisto | None:
        return ver_modelo(modelo_guardado())

    @app.put("/api/configuracoes/modelo")
    def salvar_o_modelo(enviado: Annotated[ModeloEnviado, Body()]) -> HeadlessVisto | GatewayVisto:
        acesso = completar_modelo(enviado, modelo_guardado())
        gravar(banco, "modelo", acesso.model_dump())
        return ver_modelo(acesso)

    @app.post("/api/configuracoes/modelo/teste")
    def testar_o_modelo(enviado: Annotated[ModeloEnviado, Body()]) -> conexoes.Resultado:
        return conexoes.testar_modelo(completar_modelo(enviado, modelo_guardado()))

    @app.get("/api/configuracoes/atlassian")
    def ver_a_atlassian() -> AtlassianVisto | None:
        return ver_atlassian(atlassian_guardado())

    @app.put("/api/configuracoes/atlassian")
    def salvar_a_atlassian(enviado: AtlassianEnviado) -> AtlassianVisto:
        conta = completar_atlassian(enviado, atlassian_guardado())
        gravar(banco, "atlassian", conta.model_dump())
        return ver_atlassian(conta)

    @app.post("/api/configuracoes/atlassian/teste")
    def testar_a_atlassian(enviado: AtlassianEnviado) -> conexoes.Resultado:
        conta = completar_atlassian(enviado, atlassian_guardado())
        return conexoes.testar_atlassian(conta, endereco_do_atlassian(conta.site))

    if web is not None:
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app
