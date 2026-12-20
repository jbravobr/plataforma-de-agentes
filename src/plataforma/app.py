import functools
import threading
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, Query, Request
from fastapi import Path as Caminho
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from plataforma import (
    agente,
    artefatos,
    conexoes,
    confronto,
    entrega,
    execucoes,
    pacotes,
    revisao,
    workflows,
)
from plataforma.atlassian import EspacosLidos
from plataforma.banco import Configuracoes, abrir, cofre
from plataforma.cadastros import (
    AGENTES,
    MANDATES,
    SKILLS,
    TIPOS,
    WORKFLOWS,
    Agente,
    Cadastro,
    Cadastros,
    EmUso,
    Enviado,
    NaoExiste,
    Numero,
    Tipo,
    Versao,
)
from plataforma.configuracoes import (
    CARACTERE_INVALIDO,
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
from plataforma.conversas import Conversa, Conversas, Envio, Nova, Ocupada, Resumo
from plataforma.modelo.servidor_mcp import Escuta

CONFIRA = "Confira os campos marcados."
MENSAGENS = {
    "missing": "Preencha este campo.",
    "string_type": "Preencha este campo.",
    "literal_error": "Escolha uma das opções.",
    "union_tag_invalid": "Escolha Claude Code (headless) ou Gateway corporativo (LiteLLM).",
    "union_tag_not_found": "Escolha Claude Code (headless) ou Gateway corporativo (LiteLLM).",
    "extra_forbidden": "A plataforma não conhece este campo.",
    # O pydantic recusa sozinho o surrogate solto nos campos com limite ou opções.
    "string_unicode": CARACTERE_INVALIDO,
}
MODOS = {"headless", "gateway"}
LOCAIS = ("localhost", "127.0.0.1")
ESCRITAS = {"POST", "PUT", "PATCH", "DELETE"}
ESCUTA_MCP = Escuta("127.0.0.1", conexoes.PORTA_MCP)


def _campo(local: Sequence[Any]) -> str:
    """O nome do campo como a web o conhece: sem o "body", sem o modo e com ponto entre níveis."""
    partes = [str(parte) for parte in local]
    if partes[:1] == ["body"]:
        partes = partes[1:]
    if partes[:1] and partes[0] in MODOS:
        partes = partes[1:]
    if partes[:1] == ["conteudo"] and len(partes) > 1:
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


def _recusa(status: int) -> Callable[[Request, Exception], JSONResponse]:
    return lambda _, exc: JSONResponse({"erro": str(exc)}, status_code=status)


def _pacote_recusado(_: Request, exc: pacotes.PacoteRecusado) -> JSONResponse:
    return JSONResponse({"erro": str(exc), "campos": {}}, status_code=422)


async def _corpo(request: Request, limite: int, grande: Exception | None = None) -> bytes:
    """O corpo do pedido, sem passar do limite: o arquivo do pacote e o PNG são dado externo."""
    grande = grande or pacotes.PacoteGrande(pacotes.GRANDE)
    tamanho = request.headers.get("content-length", "")
    if tamanho.isdigit() and int(tamanho) > limite:
        raise grande
    lido = bytearray()
    async for parte in request.stream():
        lido += parte
        if len(lido) > limite:
            raise grande
    return bytes(lido)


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
    escuta_mcp: Escuta = ESCUTA_MCP,
) -> FastAPI:
    """A API em /api e, quando há `web`, a web compilada na raiz.

    Só atende pedidos para localhost, 127.0.0.1 e os `hosts` que o operador configurar, contra
    DNS rebinding. `endereco_do_atlassian` diz para onde vão as chamadas à Atlassian; os testes
    trocam o site por um servidor falso. `escuta_mcp` é onde abre o servidor das ferramentas do
    agente no headless, na porta que a ponte aceita."""
    banco = abrir(dados)
    configuracoes = Configuracoes(banco, cofre(dados))
    app = FastAPI(title="Plataforma de agentes", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_exception_handler(RequestValidationError, _pedido_invalido)
    app.add_exception_handler(CamposInvalidos, _sem_segredo)
    app.add_exception_handler(NaoExiste, _recusa(404))
    app.add_exception_handler(EmUso, _recusa(409))
    app.add_exception_handler(Ocupada, _recusa(409))
    app.add_exception_handler(pacotes.PacoteRecusado, _pacote_recusado)
    app.add_exception_handler(pacotes.PacoteGrande, _recusa(413))
    app.add_exception_handler(artefatos.PngRecusado, _recusa(422))
    app.add_exception_handler(revisao.ForaDaRevisao, _recusa(409))
    app.add_exception_handler(execucoes.Mudou, _recusa(409))
    app.add_exception_handler(execucoes.NaoRetoma, _recusa(409))
    app.add_exception_handler(entrega.ForaDaEntrega, _recusa(409))
    app.middleware("http")(_mesma_origem)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*LOCAIS, *hosts])

    def modelo_guardado() -> Headless | Gateway | None:
        guardado = configuracoes.ler("modelo")
        return None if guardado is None else LER_MODELO.validate_python(guardado)

    def atlassian_guardado() -> Atlassian | None:
        guardado = configuracoes.ler("atlassian")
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
        configuracoes.gravar("modelo", acesso.model_dump())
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
        configuracoes.gravar("atlassian", conta.model_dump())
        return ver_atlassian(conta)

    @app.post("/api/configuracoes/atlassian/teste")
    def testar_a_atlassian(enviado: AtlassianEnviado) -> conexoes.Resultado:
        conta = completar_atlassian(enviado, atlassian_guardado())
        return conexoes.testar_atlassian(conta, endereco_do_atlassian(conta.site))

    # O id de cada espaço lido, para a entrega não ler os espaços de novo a cada passo.
    lidos = EspacosLidos()

    @app.get("/api/atlassian/espacos")
    def espacos_do_confluence() -> conexoes.Espacos:
        conta = atlassian_guardado()
        if conta is None:
            return conexoes.Espacos(espacos=[], erro=conexoes.CONFIGURE_O_ATLASSIAN)
        return conexoes.espacos_do_confluence(conta, endereco_do_atlassian(conta.site), lidos)

    cadastros = Cadastros(banco)

    # Antes das rotas do cadastro: /api/workflows/{numero} pegaria o "modelo" e recusaria.
    @app.get("/api/workflows/modelo")
    def modelo_pronto() -> workflows.Rascunho:
        with cadastros.sessao() as sessao:
            return workflows.modelo_pronto(sessao.listar(AGENTES), workflows.nome_livre(sessao))

    for tipo in TIPOS:
        _rotas_do_cadastro(app, cadastros, tipo)

    @app.get("/api/pacotes/exportacao")
    def exportar_pacote(
        agentes: Annotated[list[Numero] | None, Query()] = None,
        skills: Annotated[list[Numero] | None, Query()] = None,
        workflows: Annotated[list[Numero] | None, Query()] = None,
    ) -> Response:
        if not agentes and not skills and not workflows:
            raise CamposInvalidos({"itens": "Marque ao menos um agente, uma skill ou um workflow."})
        with cadastros.sessao() as sessao:
            pacote = pacotes.exportar(
                [sessao.ler(AGENTES, n) for n in dict.fromkeys(agentes or [])],
                [sessao.ler(SKILLS, n) for n in dict.fromkeys(skills or [])],
                [sessao.ler(WORKFLOWS, n) for n in dict.fromkeys(workflows or [])],
                sessao.listar(AGENTES),
                sessao.listar(SKILLS),
                datetime.now(UTC),
            )
        arquivo = f"pacote-agentes-{pacote.exportado_em:%Y-%m-%d}.json"
        return Response(
            pacote.model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{arquivo}"'},
        )

    @app.post("/api/pacotes/previa")
    async def previa_do_pacote(request: Request) -> pacotes.Previa:
        pacote = pacotes.ler(pacotes.json_de(await _corpo(request, pacotes.LIMITE)))

        def ver() -> pacotes.Previa:
            with cadastros.sessao() as sessao:
                return pacotes.previa(sessao, pacote)

        return await run_in_threadpool(ver)

    @app.post("/api/pacotes/importacao")
    async def importar_pacote(request: Request) -> pacotes.Importacao:
        dados = pacotes.json_de(await _corpo(request, pacotes.LIMITE + 256 * 1024))
        pedido = pacotes.pedido(dados)
        pacote = pacotes.ler(pedido.pacote)

        def importar() -> pacotes.Importacao:
            with cadastros.sessao() as sessao:
                return pacotes.importar(sessao, pacote, pedido.escolhas)

        return await run_in_threadpool(importar)

    def site_da_atlassian() -> agente.SiteAtlassian | None:
        conta = atlassian_guardado()
        if conta is None:
            return None
        return agente.SiteAtlassian(conta, endereco_do_atlassian(conta.site))

    def listar(tipo: Tipo) -> Callable[[], list]:
        def ler_todos() -> list:
            with cadastros.sessao() as sessao:
                return sessao.listar(tipo)

        return ler_todos

    armazem = artefatos.Artefatos(banco)
    vez_do_claude = threading.Lock()
    ambiente = agente.Ambiente(
        skills=listar(SKILLS),
        fontes=agente.Fontes(mandates=listar(MANDATES), site=site_da_atlassian),
        modelo=modelo_guardado,
        abrir=lambda acesso, ao_esperar: conexoes.abrir_provedor(
            acesso, escuta_mcp, vez_do_claude, ao_esperar
        ),
        porta_mcp=escuta_mcp.porta,
        artefatos=armazem,
    )
    conversas = Conversas(banco, cadastros, functools.partial(agente.responder, ambiente=ambiente))

    def agente_atual(numero: int) -> Cadastro[Agente] | None:
        try:
            with cadastros.sessao() as sessao:
                return sessao.ler(AGENTES, numero)
        except NaoExiste:
            return None

    das_execucoes = execucoes.Ambiente(
        agente=ambiente, agentes=agente_atual, confrontar=confronto.confrontar
    )
    as_execucoes = execucoes.Execucoes(
        banco, cadastros, functools.partial(execucoes.executar, ambiente=das_execucoes)
    )

    @app.post("/api/execucoes", status_code=201)
    def disparar(disparo: execucoes.Disparo) -> execucoes.Execucao:
        return as_execucoes.disparar(disparo)

    @app.get("/api/execucoes")
    def listar_as_execucoes() -> list[execucoes.ResumoDaExecucao]:
        return as_execucoes.listar()

    @app.get("/api/execucoes/contagem")
    def contar_as_execucoes() -> dict[str, int]:
        return as_execucoes.contagem()

    @app.get("/api/execucoes/{id_}")
    def ler_a_execucao(id_: Annotated[Numero, Caminho()]) -> execucoes.Execucao:
        return as_execucoes.ler(id_)

    @app.post("/api/execucoes/{id_}/retomada")
    def retomar_a_execucao(id_: Annotated[Numero, Caminho()]) -> execucoes.Execucao:
        return as_execucoes.retomar(id_)

    revisoes = revisao.Revisoes(
        as_execucoes,
        armazem,
        functools.partial(revisao.executar_ajuste, ambiente=das_execucoes),
        revisao.Confrontador(
            functools.partial(confronto.confrontar, ambiente=ambiente), confronto.falhar
        ),
    )
    a_revisao = "/api/execucoes/{id_}/revisao"
    o_artefato = a_revisao + "/artefatos/{artefato}"
    Codigo = Annotated[str, Caminho(pattern=revisao.CODIGO.pattern)]

    @app.get(a_revisao)
    def ver_a_revisao(id_: Annotated[Numero, Caminho()]) -> revisao.VistaDaRevisao:
        return revisoes.ver(id_)

    @app.put(a_revisao + "/perguntas/{codigo}")
    def responder(
        id_: Annotated[Numero, Caminho()], codigo: Codigo, enviada: revisao.RespostaEnviada
    ) -> revisao.VistaDaRevisao:
        return revisoes.responder(id_, codigo, enviada)

    @app.put(a_revisao + "/perguntas/{codigo}/nao-sei")
    def nao_saber(id_: Annotated[Numero, Caminho()], codigo: Codigo) -> revisao.VistaDaRevisao:
        return revisoes.nao_saber(id_, codigo)

    @app.put(a_revisao + "/perguntas/{codigo}/descarte")
    def descartar(
        id_: Annotated[Numero, Caminho()], codigo: Codigo, enviado: revisao.DescarteEnviado
    ) -> revisao.VistaDaRevisao:
        return revisoes.descartar(id_, codigo, enviado)

    @app.post(a_revisao + "/confronto")
    def confrontar_as_regras(id_: Annotated[Numero, Caminho()]) -> revisao.VistaDaRevisao:
        return revisoes.confrontar(id_)

    @app.put(a_revisao + "/suposicoes/{codigo}")
    def conferir(
        id_: Annotated[Numero, Caminho()], codigo: Codigo, enviada: revisao.ConferenciaEnviada
    ) -> revisao.VistaDaRevisao:
        return revisoes.conferir(id_, codigo, enviada)

    @app.put(o_artefato + "/aceite")
    def aceitar(
        id_: Annotated[Numero, Caminho()],
        artefato: Annotated[Numero, Caminho()],
        enviado: revisao.AceiteEnviado,
    ) -> revisao.VistaDaRevisao:
        return revisoes.aceitar(id_, artefato, enviado)

    @app.delete(o_artefato + "/aceite")
    def desfazer_o_aceite(
        id_: Annotated[Numero, Caminho()], artefato: Annotated[Numero, Caminho()]
    ) -> revisao.VistaDaRevisao:
        return revisoes.desfazer_aceite(id_, artefato)

    entregas = entrega.Entregas(
        as_execucoes, armazem, banco, atlassian_guardado, endereco_do_atlassian, lidos
    )
    a_entrega = "/api/execucoes/{id_}/entrega"

    @app.get(a_entrega)
    def ver_a_entrega(id_: Annotated[Numero, Caminho()]) -> entrega.VistaDaEntrega:
        return entregas.ver(id_)

    @app.post(a_entrega + "/confluence")
    def publicar_no_confluence(
        id_: Annotated[Numero, Caminho()], destino: entrega.DestinoNoConfluence
    ) -> entrega.VistaDaEntrega:
        return entregas.confluence(id_, destino)

    @app.post(a_entrega + "/jira")
    def comentar_no_jira(id_: Annotated[Numero, Caminho()]) -> entrega.VistaDaEntrega:
        return entregas.jira(id_)

    # Baixar muda o estado da entrega (e pode fechá-la): é POST, coberto pela checagem de origem.
    @app.post(a_entrega + "/zip")
    def baixar_o_zip(id_: Annotated[Numero, Caminho()]) -> Response:
        nome, dados = entregas.zip(id_)
        return Response(
            dados,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{nome}"'},
        )

    @app.get("/api/atlassian/paginas")
    def paginas_do_espaco(
        espaco: Annotated[str, Query(pattern=entrega.CHAVE_DO_ESPACO)],
    ) -> entrega.PaginasDoEspaco:
        return entregas.paginas(espaco)

    @app.post(o_artefato + "/ajuste")
    def pedir_ajuste(
        id_: Annotated[Numero, Caminho()],
        artefato: Annotated[Numero, Caminho()],
        enviado: revisao.AjusteEnviado,
    ) -> revisao.VistaDaRevisao:
        return revisoes.pedir_ajuste(id_, artefato, enviado)

    @app.get("/api/conversas")
    def listar_as_conversas() -> list[Resumo]:
        return conversas.listar()

    @app.post("/api/conversas", status_code=201)
    def comecar_uma_conversa(nova: Nova) -> Conversa:
        return conversas.comecar(nova)

    @app.get("/api/conversas/{id_}")
    def ler_a_conversa(id_: Annotated[Numero, Caminho()]) -> Conversa:
        return conversas.ler(id_)

    @app.post("/api/conversas/{id_}/mensagens", status_code=201)
    def enviar_mensagem(id_: Annotated[Numero, Caminho()], envio: Envio) -> Conversa:
        return conversas.enviar(id_, envio)

    @app.post("/api/agentes/{numero}/teste", status_code=201)
    def testar_o_agente(numero: Annotated[Numero, Caminho()]) -> Conversa:
        return conversas.comecar(Nova(agente=numero, texto=agente.PERGUNTA_DE_TESTE))

    @app.get("/api/artefatos/{id_}")
    def ler_o_artefato(id_: Annotated[Numero, Caminho()]) -> artefatos.Artefato:
        return armazem.ler(id_)

    arquivo_da_versao = "/api/artefatos/{id_}/versoes/{versao}/{formato}"

    @app.get(arquivo_da_versao)
    def baixar_o_arquivo(
        id_: Annotated[Numero, Caminho()],
        versao: Annotated[Numero, Caminho()],
        formato: artefatos.FormatoDoArquivo,
    ) -> Response:
        nome, dados = armazem.arquivo(id_, versao, formato)
        return Response(
            dados,
            media_type=artefatos.MIDIAS[formato],
            headers={"Content-Disposition": f'attachment; filename="{nome}"'},
        )

    @app.put("/api/artefatos/{id_}/versoes/{versao}/png", status_code=204)
    async def guardar_o_png(
        request: Request,
        id_: Annotated[Numero, Caminho()],
        versao: Annotated[Numero, Caminho()],
    ) -> None:
        grande = artefatos.PngRecusado("O PNG passa de 8 MB.")
        dados = await _corpo(request, artefatos.LIMITE_DO_PNG, grande)
        await run_in_threadpool(armazem.guardar_png, id_, versao, dados)

    if web is not None:
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


def _rotas_do_cadastro(app: FastAPI, cadastros: Cadastros, tipo: Tipo) -> None:
    """Listar, criar, ler, editar, ver as versões e excluir: as mesmas seis rotas para cada tipo."""
    Visto = tipo.visto
    Corpo = Enviado[tipo.modelo]
    raiz = f"/api/{tipo.rota}"
    um = f"{raiz}/{{numero}}"

    @app.get(raiz, response_model=list[Visto])
    def listar():
        with cadastros.sessao() as sessao:
            return sessao.listar(tipo)

    @app.post(raiz, response_model=Visto, status_code=201)
    def criar(enviado: Corpo):  # type: ignore[valid-type]
        with cadastros.sessao() as sessao:
            return sessao.criar(tipo, enviado.conteudo, enviado.nota)

    @app.get(um, response_model=Visto)
    def ler_um(numero: Annotated[Numero, Caminho()]):
        with cadastros.sessao() as sessao:
            return sessao.ler(tipo, numero)

    @app.put(um, response_model=Visto)
    def editar(numero: Annotated[Numero, Caminho()], enviado: Corpo):  # type: ignore[valid-type]
        with cadastros.sessao() as sessao:
            return sessao.editar(tipo, numero, enviado.conteudo, enviado.nota)

    @app.get(f"{um}/versoes", response_model=list[Versao[tipo.modelo]])
    def versoes(numero: Annotated[Numero, Caminho()]):
        with cadastros.sessao() as sessao:
            return sessao.versoes(tipo, numero)

    @app.delete(um, status_code=204)
    def excluir(numero: Annotated[Numero, Caminho()]) -> None:
        with cadastros.sessao() as sessao:
            sessao.excluir(tipo, numero)
