"""O "Testar conexão" de cada configuração: uma chamada real e mínima, e um resultado que o
arquiteto entende. E a fábrica do provedor que as conversas usam."""

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import anthropic
import httpx
from pydantic import BaseModel

from plataforma.atlassian import EspacosLidos
from plataforma.configuracoes import Atlassian, Gateway, Headless
from plataforma.modelo.gateway import GatewayAnthropic, anthropic_client
from plataforma.modelo.gateway_openai import GatewayOpenAI, openai_client
from plataforma.modelo.headless import Headless as ProvedorHeadless
from plataforma.modelo.provedor import TEXTO, ErroDoProvedor, ProvedorDeModelo, Refused
from plataforma.modelo.servidor_mcp import Escuta
from plataforma.modelo.tipos import Usage
from plataforma.modelo.transporte_ponte import TransportePonte, ponte_client

NIVEIS_DO_CLAUDE = {"rapido": "haiku", "padrao": "sonnet", "forte": "opus"}
SISTEMA = "Você responde ao teste de conexão de uma plataforma. Responda só: ok."
PERGUNTA = "Teste de conexão. Responda só: ok."
PORTA_MCP = 8766
"""A porta em que a plataforma abre o servidor das ferramentas do agente; a ponte só o aceita
com a mesma porta na --porta-mcp."""
SUBIR_A_PONTE = (
    "uv run python src/plataforma/modelo/ponte_claude.py --endereco <IP do host> "
    f"--porta-mcp {PORTA_MCP}"
)
TOKENS_DA_CONVERSA = 8192
FORMATOS = {"anthropic": "Anthropic", "openai": "OpenAI"}
TOKENS_DO_TESTE = 32


class Resultado(BaseModel):
    ok: bool
    titulo: str
    linhas: list[str]


def _falha(titulo: str, *linhas: str) -> Resultado:
    return Resultado(ok=False, titulo=titulo, linhas=list(linhas))


def _uso(uso: Usage) -> str:
    custo = f", US$ {uso.cost_usd:.4f}" if uso.cost_usd is not None else ""
    return f"Uso: {uso.input_tokens} tokens de entrada e {uso.output_tokens} de saída{custo}."


def _resposta(resposta: Any) -> str:
    if isinstance(resposta, Refused):
        return "o modelo recusou a pergunta de teste, mas respondeu"
    texto = str(resposta).strip().replace("\n", " ")
    return f"“{texto[:80]}”" if texto else "resposta vazia"


def testar_modelo(acesso: Headless | Gateway) -> Resultado:
    if isinstance(acesso, Headless):
        return testar_headless(acesso)
    return testar_gateway(acesso)


def _ponte_fora(url: str, exc: ErroDoProvedor) -> Resultado:
    if isinstance(exc.__cause__, httpx.HTTPError):
        return _falha(
            "A ponte não respondeu",
            f"A ponte não respondeu em {url}: suba a ponte no host com {SUBIR_A_PONTE}.",
            "Se ela já está no ar, a URL precisa usar o IP do host visto de dentro do contêiner. "
            "No Podman da WSL, é o gateway da distro, como 192.168.80.1.",
        )
    if exc.status == 401:
        return _falha(
            "A ponte recusou o token",
            "Copie o Token que a ponte imprimiu ao subir. Ele muda toda vez que a ponte sobe.",
        )
    if exc.status == 502:
        return _falha(
            "A ponte não achou o Claude Code no host",
            f"{exc}.",
            "Confira se o claude está instalado e no PATH do host, ou suba a ponte com --claude.",
        )
    return _falha("A ponte respondeu com erro", f"{exc}.")


def testar_headless(acesso: Headless) -> Resultado:
    with ponte_client(acesso.url_da_ponte, acesso.token) as http:
        transporte = TransportePonte(http)
        try:
            destino = transporte.destino()
        except ErroDoProvedor as exc:
            return _ponte_fora(acesso.url_da_ponte, exc)
        provedor = ProvedorHeadless(transporte, NIVEIS_DO_CLAUDE)
        inicio = time.monotonic()
        try:
            resposta, uso = provedor.responder_json(SISTEMA, PERGUNTA, TEXTO, "rapido", None)
        except ErroDoProvedor as exc:
            return _falha(
                "A ponte respondeu, mas o Claude Code falhou",
                f"{destino[0].upper()}{destino[1:]}.",
                f"O claude disse: {exc}.",
                "No host, rode claude no terminal e confira se ele está logado.",
            )
    segundos = time.monotonic() - inicio
    return Resultado(
        ok=True,
        titulo="Ponte encontrada e Claude Code respondendo",
        linhas=[
            f"{destino[0].upper()}{destino[1:]}.",
            f"Nível rápido (haiku): {_resposta(resposta)} em {segundos:.1f} s.",
            _uso(uso),
        ],
    )


def _gateway_recusou(acesso: Gateway, status: int, detalhe: str | None) -> Resultado:
    disse = [f"O gateway disse: {detalhe[:300]}"] if detalhe else []
    if status in (401, 403):
        return _falha(
            "O gateway recusou a chave",
            f"O gateway respondeu {status}. Confira a chave virtual que o time de plataforma "
            "liberou.",
            *disse,
        )
    if status == 404:
        return _falha(
            "O gateway não achou o caminho ou o modelo",
            f"O gateway respondeu 404. Confira a URL, sem o /v1 no fim, o formato "
            f"{FORMATOS[acesso.formato]} e o modelo {acesso.modelos.rapido!r} do nível rápido.",
            *disse,
        )
    return _falha(
        f"O gateway respondeu {status}",
        f"O pedido foi ao modelo {acesso.modelos.rapido!r} do nível rápido, "
        f"no formato {FORMATOS[acesso.formato]}.",
        *disse,
    )


def sem_conexao(acesso: Gateway) -> Resultado:
    return _falha(
        "O gateway não respondeu",
        f"Não consegui conectar em {acesso.url}. Confira a URL e se a rede da empresa "
        "(VPN ou proxy) está ligada.",
    )


def detalhe_anthropic(corpo: object) -> str | None:
    if isinstance(corpo, dict) and isinstance(erro := corpo.get("error"), dict):
        mensagem = erro.get("message")
        return mensagem if isinstance(mensagem, str) else None
    return None


def testar_gateway(acesso: Gateway) -> Resultado:
    modelos = acesso.modelos.model_dump()
    inicio = time.monotonic()
    try:
        if acesso.formato == "anthropic":
            cliente = anthropic_client(acesso.url, acesso.chave).with_options(
                max_retries=0, timeout=60.0
            )
            provedor: Any = GatewayAnthropic(cliente, modelos, max_tokens=TOKENS_DO_TESTE)
            resposta, uso = provedor.responder_json(SISTEMA, PERGUNTA, TEXTO, "rapido", None)
        else:
            with openai_client(acesso.url, acesso.chave) as http:
                http.timeout = httpx.Timeout(60.0, connect=5.0)
                provedor = GatewayOpenAI(http, modelos, max_tokens=TOKENS_DO_TESTE)
                resposta, uso = provedor.responder_json(SISTEMA, PERGUNTA, TEXTO, "rapido", None)
    except anthropic.APIConnectionError:
        return sem_conexao(acesso)
    except anthropic.APIStatusError as exc:
        return _gateway_recusou(acesso, exc.status_code, detalhe_anthropic(exc.body))
    except ErroDoProvedor as exc:
        if exc.status is None:
            if isinstance(exc.__cause__, httpx.HTTPError):
                return sem_conexao(acesso)
            return _falha("O gateway respondeu fora do formato", f"{exc}.")
        return _gateway_recusou(acesso, exc.status, exc.detalhe)
    segundos = time.monotonic() - inicio
    return Resultado(
        ok=True,
        titulo="Conexão com o gateway funcionando",
        linhas=[
            f"Rápido → {acesso.modelos.rapido}: {_resposta(resposta)} em {segundos:.1f} s, "
            f"formato {FORMATOS[acesso.formato]}.",
            _uso(uso),
            "O teste chama só o nível rápido. Padrão e forte não foram chamados.",
        ],
    )


class ProvedorFora(Exception):
    """O provedor não está ao alcance antes da chamada, com a explicação do Testar conexão."""

    def __init__(self, resultado: Resultado):
        super().__init__(resultado.titulo)
        self.resultado = resultado


@contextmanager
def abrir_provedor(
    acesso: Headless | Gateway,
    escuta: Escuta,
    vez: threading.Lock,
    ao_esperar: Callable[[str], None],
) -> Iterator[ProvedorDeModelo]:
    """O provedor do acesso guardado, para o executar_agente das conversas. É o único lugar
    que escolhe entre headless e gateway.

    No headless, a ponte precisa estar no ar, e o servidor das ferramentas abre sempre em
    `escuta`, a porta que a ponte aceita. Por isso uma resposta pelo headless espera a outra
    na `vez`, e `ao_esperar` diz isso ao arquiteto."""
    if isinstance(acesso, Headless):
        with ponte_client(acesso.url_da_ponte, acesso.token) as http:
            transporte = TransportePonte(http)
            try:
                transporte.destino()
            except ErroDoProvedor as exc:
                raise ProvedorFora(_ponte_fora(acesso.url_da_ponte, exc)) from exc
            if not vez.acquire(blocking=False):
                ao_esperar("Esperando outra resposta terminar: o Claude Code atende uma por vez.")
                vez.acquire()
            try:
                yield ProvedorHeadless(transporte, NIVEIS_DO_CLAUDE, escuta)
            finally:
                vez.release()
        return
    modelos = acesso.modelos.model_dump()
    if acesso.formato == "anthropic":
        cliente = anthropic_client(acesso.url, acesso.chave)
        yield GatewayAnthropic(cliente, modelos, max_tokens=TOKENS_DA_CONVERSA)
        return
    with openai_client(acesso.url, acesso.chave) as http:
        yield GatewayOpenAI(http, modelos, max_tokens=TOKENS_DA_CONVERSA)


def testar_atlassian(conta: Atlassian, endereco: str) -> Resultado:
    """`endereco` é para onde as chamadas vão: o próprio site, ou um servidor falso nos testes."""
    with httpx.Client(
        base_url=endereco,
        auth=(conta.email, conta.token),
        headers={"Accept": "application/json"},
        timeout=httpx.Timeout(20.0, connect=5.0),
    ) as http:
        try:
            eu = http.get("/rest/api/3/myself")
        except httpx.HTTPError as exc:
            return _falha(
                "Não consegui chegar ao Atlassian",
                f"Sem conexão com {conta.site} ({type(exc).__name__}). Confira o site e a rede.",
            )
        if eu.status_code == 401:
            return _falha(
                "O Atlassian recusou o e-mail ou o API token",
                "Confira o e-mail da conta. Se ele está certo, crie um token novo em "
                "id.atlassian.com, em Segurança, Tokens de API.",
            )
        if eu.status_code == 403:
            return _falha(
                "A conta não tem acesso ao Jira deste site",
                f"{conta.site} respondeu 403 para {conta.email}.",
            )
        if eu.status_code != 200:
            return _falha(
                f"O Jira respondeu {eu.status_code}",
                f"{conta.site}/rest/api/3/myself devolveu {eu.status_code}. "
                "Confira o nome do site.",
            )
        try:
            dados = eu.json()
            email = dados.get("emailAddress") or conta.email
            jira = f"Jira: conta de {dados['displayName']} ({email})."
        except (ValueError, KeyError, TypeError, AttributeError):
            return _falha(
                "O site não respondeu como um Jira Cloud",
                f"{conta.site}/rest/api/3/myself não devolveu a conta. Confira o nome do site.",
            )
        try:
            busca = http.get("/wiki/rest/api/search", params={"cql": "type=page", "limit": 1})
        except httpx.HTTPError as exc:
            return _falha(
                "Jira conectado, mas o Confluence não respondeu",
                jira,
                f"Confluence: sem conexão ({type(exc).__name__}).",
            )
    if busca.status_code != 200:
        return _falha(
            "Jira conectado, mas a busca no Confluence falhou",
            jira,
            f"Confluence: a busca respondeu {busca.status_code}. Confira se o site tem o "
            "Confluence e se a conta tem acesso a ele.",
        )
    try:
        corpo = busca.json()
        total = corpo.get("totalSize", corpo.get("size"))
    except (ValueError, AttributeError):
        total = None
    paginas = f" e você enxerga {total} páginas" if isinstance(total, int) else ""
    return Resultado(
        ok=True,
        titulo=f"Conectado a {conta.site}",
        linhas=[jira, f"Confluence: a busca respondeu{paginas}."],
    )


class Espaco(BaseModel):
    chave: str
    nome: str


class Espacos(BaseModel):
    """Os espaços do Confluence que o editor de agente oferece, ou a frase de por que não há."""

    espacos: list[Espaco]
    erro: str | None = None


PAGINAS_DE_ESPACOS = 8
CONFIGURE_O_ATLASSIAN = (
    "Configure o Atlassian em Configurações para escolher os espaços do Confluence."
)


def espacos_do_confluence(
    conta: Atlassian, endereco: str, lidos: EspacosLidos | None = None
) -> Espacos:
    """Lista os espaços ativos, página por página. Só segue o link da próxima página quando ele
    é um caminho do próprio site: o token não vai para outro host. A lista inteira fica em
    `lidos`, para a entrega não ler os espaços de novo."""
    achados: list[Espaco] = []
    ids: dict[str, str] = {}
    caminho: str | None = "/wiki/api/v2/spaces"
    parametros: dict[str, str | int] | None = {"limit": 250, "status": "current"}
    with httpx.Client(
        base_url=endereco,
        auth=(conta.email, conta.token),
        headers={"Accept": "application/json"},
        timeout=httpx.Timeout(20.0, connect=5.0),
    ) as http:
        for _ in range(PAGINAS_DE_ESPACOS):
            if caminho is None or not caminho.startswith("/wiki/"):
                break
            try:
                resposta = http.get(caminho, params=parametros)
            except httpx.HTTPError as exc:
                return Espacos(
                    espacos=[],
                    erro=f"O Confluence não respondeu ({type(exc).__name__}). Tente de novo.",
                )
            if resposta.status_code != 200:
                return Espacos(
                    espacos=[],
                    erro=f"O Confluence respondeu {resposta.status_code} ao listar os espaços. "
                    "Teste a conexão em Configurações, Atlassian.",
                )
            try:
                corpo = resposta.json()
                achados += [Espaco(chave=e["key"], nome=e["name"]) for e in corpo["results"]]
                ids |= {e["key"]: str(e["id"]) for e in corpo["results"] if "id" in e}
                caminho = (corpo.get("_links") or {}).get("next")
            except (ValueError, KeyError, TypeError, AttributeError):
                return Espacos(
                    espacos=[], erro="O Confluence respondeu num formato que a plataforma não lê."
                )
            parametros = None
    if lidos is not None:
        lidos.lembrar(conta.site, ids, lista_inteira=True)
    return Espacos(espacos=sorted(achados, key=lambda e: e.chave))
