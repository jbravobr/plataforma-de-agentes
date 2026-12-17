import argparse
import contextlib
import ctypes
import errno
import functools
import hmac
import http.client
import io
import ipaddress
import json
import os
import queue
import re
import secrets
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import MISSING, dataclass, field, fields, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, BinaryIO

PROMPT = "sistema.txt"
MCP = "mcp.json"
SERVIDOR_MCP = "passo"
# Sem este campo, o claude desiste da ferramenta em 60 s, e o modelo a chama de novo.
PRAZO_DA_FERRAMENTA_MS = 600_000
EFFORTS = ("low", "medium", "high", "xhigh", "max")
CORPO_MAXIMO = 10_000_000
# Sem o token, a ponte lê no máximo isto do corpo antes de responder 401.
CORPO_SEM_TOKEN = 1_048_576
# Depois do 401, a ponte descarta o resto do corpo por no máximo este tempo.
DESCARTE_SEM_TOKEN = 5.0
ESPERA_DO_FIM = 5.0
PRAZO = 600.0
PASTA = "chamada-"
IDADE_DA_SOBRA = 86_400.0
NOME_DA_PASTA = re.compile(rf"{PASTA}[0-9a-f]{{16}}")
NOME_DE_MODELO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]*")
URL_DO_MCP = re.compile(r"http://127\.0\.0\.1:([0-9]{1,5})/mcp")
TOKEN_DO_MCP = re.compile(r"[A-Za-z0-9_-]+")
REPASSADOS = ("Authorization", "Content-Type", "Accept", "MCP-Protocol-Version")
AMBIENTE = {"CLAUDE_CODE_DISABLE_ATTACHMENTS": "1"}
TODOS = "S-1-1-0"
SIDS_CONFIAVEIS = frozenset({"S-1-5-18", "S-1-5-32-544", "S-1-3-0", "S-1-3-4"})
ACES_QUE_PERMITEM = frozenset({0x0, 0x9})
ACES_QUE_NEGAM = frozenset({0x1, 0x6, 0xA, 0xC})
TOKEN_QUERY = 0x8
TOKEN_USER = 1
SE_FILE_OBJECT = 1
OWNER_SECURITY_INFORMATION = 0x1
DACL_SECURITY_INFORMATION = 0x4
ERRO_JA_EXISTE = 183
READ_CONTROL = 0x20000
FILE_READ_ATTRIBUTES = 0x80
FILE_LIST_DIRECTORY = 0x1
COMPARTILHAR_SEM_APAGAR = 0x3
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x2000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x200000
HANDLE_INVALIDO = ctypes.c_void_p(-1).value
FIXAS = (
    "-p",
    "--verbose",
    "--output-format",
    "stream-json",
    "--tools",
    "",
    "--strict-mcp-config",
    "--no-session-persistence",
    "--setting-sources",
    "",
    "--settings",
    '{"disableAllHooks":true,"permissions":{"deny":["Read"]}}',
    "--disable-slash-commands",
)


@dataclass(frozen=True)
class Pedido:
    sistema: str
    mensagem: str
    modelo: str
    effort: str | None = None
    json_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class PedidoDeAgente:
    sistema: str
    mensagem: str
    modelo: str
    mcp_url: str
    mcp_token: str
    effort: str | None = None
    limite: float | None = None


@dataclass(frozen=True)
class Chamada:
    argv: list[str]
    arquivos: dict[str, str]


@dataclass(frozen=True)
class Progresso:
    evento: dict[str, Any]


@dataclass(frozen=True)
class Resultado:
    evento: dict[str, Any]
    codigo: int | None


@dataclass(frozen=True)
class Erro:
    """O `motivo` diz por que o claude terminou sem dar o custo da chamada, sem nada do pedido
    nem do stderr: é o texto que o run de quem chamou grava no evento de falha."""

    texto: str
    motivo: str | None = None


Evento = Progresso | Resultado | Erro


@dataclass(frozen=True)
class TravouDepoisDoResult:
    frase = "o claude travou depois do result e foi encerrado"


@dataclass(frozen=True)
class PassouDoPrazo:
    prazo: float

    @property
    def frase(self) -> str:
        return f"o claude travou: passou do prazo de {self.prazo:g} s e foi encerrado"


@dataclass(frozen=True)
class EncerradoAntesDoResult:
    frase = "o claude foi encerrado antes do result"


@dataclass(frozen=True)
class SaiuSemResult:
    codigo: int

    @property
    def frase(self) -> str:
        return f"o claude falhou: saiu com código {self.codigo} sem result"


FimAnormal = TravouDepoisDoResult | PassouDoPrazo | EncerradoAntesDoResult | SaiuSemResult
"""Como o claude terminou sem dar o custo da chamada a quem pediu, ou só depois de encerrado."""


def falhou(fim: FimAnormal, stderr: str = "") -> Erro:
    motivo = f"{fim.frase}; por isso o custo da chamada não foi informado"
    return Erro(f"{motivo}. O claude escreveu no stderr: {stderr}" if stderr else motivo, motivo)


def linha_do_fim(pedido: "Pedido | PedidoDeAgente", fim: FimAnormal) -> str:
    """A linha de log de um fim anormal: o tipo do pedido, o que houve e se o result foi lido."""
    tipo = "executar_agente" if isinstance(pedido, PedidoDeAgente) else "responder_json"
    lido = "sim" if isinstance(fim, TravouDepoisDoResult) else "não"
    return f"{tipo}: {fim.frase}; result lido: {lido}"


def _config_mcp(pedido: PedidoDeAgente) -> str:
    servidor = {
        "type": "http",
        "url": pedido.mcp_url,
        "headers": {"Authorization": f"Bearer {pedido.mcp_token}"},
        "timeout": PRAZO_DA_FERRAMENTA_MS,
    }
    return json.dumps({"mcpServers": {SERVIDOR_MCP: servidor}})


def montar(claude: Sequence[str], pasta: Path, pedido: Pedido | PedidoDeAgente) -> Chamada:
    argv = [*claude, *FIXAS, "--system-prompt-file", str(pasta / PROMPT)]
    argv += ["--model", pedido.modelo]
    if pedido.effort:
        argv += ["--effort", pedido.effort]
    arquivos = {PROMPT: pedido.sistema}
    if isinstance(pedido, PedidoDeAgente):
        argv += ["--mcp-config", str(pasta / MCP), "--allowedTools", f"mcp__{SERVIDOR_MCP}"]
        arquivos[MCP] = _config_mcp(pedido)
        if pedido.limite is not None:
            argv += ["--max-budget-usd", str(pedido.limite)]
    elif pedido.json_schema is not None:
        argv += ["--json-schema", json.dumps(pedido.json_schema, ensure_ascii=False)]
    return Chamada(argv, arquivos)


def raiz_padrao() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["PROGRAMDATA"], "plataforma-chamadas")
    return Path("/tmp/plataforma-chamadas")


def _texto(partes: list[bytes]) -> str:
    return b"".join(partes).decode("utf-8", errors="replace")[-2000:]


def _motivo(exc: OSError) -> str:
    return f"{type(exc).__name__}: {exc.strerror}"


def _resumo(evento: dict[str, Any]) -> dict[str, Any]:
    resumo: dict[str, Any] = {"tipo": evento.get("type")}
    if evento.get("subtype") == "init":
        servidores = evento.get("mcp_servers")
        resumo["mcp_servers"] = [
            {"name": servidor.get("name"), "status": servidor.get("status")}
            for servidor in (servidores if isinstance(servidores, list) else [])
            if isinstance(servidor, dict)
        ]
    mensagem = evento.get("message")
    conteudo = mensagem.get("content") if isinstance(mensagem, dict) else None
    if isinstance(conteudo, list):
        ferramentas = [
            bloco.get("name")
            for bloco in conteudo
            if isinstance(bloco, dict) and bloco.get("type") == "tool_use"
        ]
        if ferramentas:
            resumo["ferramentas"] = ferramentas
    return resumo


def _linhas(stdout: Any) -> Iterator[Progresso | Resultado]:
    for linha in stdout:
        try:
            evento = json.loads(linha)
        except (ValueError, RecursionError):
            continue
        if not isinstance(evento, dict):
            continue
        if evento.get("type") == "result":
            yield Resultado(evento, None)
        else:
            yield Progresso(_resumo(evento))


class _AtributosDeSeguranca(ctypes.Structure):
    _fields_ = [
        ("nLength", ctypes.c_ulong),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", ctypes.c_int),
    ]


@functools.cache
def _api_windows() -> tuple[Any, Any]:
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ponteiro = ctypes.POINTER(ctypes.c_void_p)
    assinaturas = [
        (advapi32.OpenProcessToken, [wintypes.HANDLE, wintypes.DWORD, ponteiro], wintypes.BOOL),
        (
            advapi32.GetTokenInformation,
            [
                wintypes.HANDLE,
                ctypes.c_int,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
            ],
            wintypes.BOOL,
        ),
        (advapi32.ConvertSidToStringSidW, [ctypes.c_void_p, ponteiro], wintypes.BOOL),
        (
            advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW,
            [wintypes.LPCWSTR, wintypes.DWORD, ponteiro, ctypes.c_void_p],
            wintypes.BOOL,
        ),
        (
            advapi32.GetSecurityInfo,
            [
                wintypes.HANDLE,
                ctypes.c_int,
                wintypes.DWORD,
                ponteiro,
                ponteiro,
                ponteiro,
                ponteiro,
                ponteiro,
            ],
            wintypes.DWORD,
        ),
        (advapi32.GetAce, [ctypes.c_void_p, wintypes.DWORD, ponteiro], wintypes.BOOL),
        (kernel32.GetCurrentProcess, [], wintypes.HANDLE),
        (kernel32.CloseHandle, [wintypes.HANDLE], wintypes.BOOL),
        (kernel32.CreateDirectoryW, [wintypes.LPCWSTR, ctypes.c_void_p], wintypes.BOOL),
        (
            kernel32.CreateFileW,
            [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ],
            wintypes.HANDLE,
        ),
        (kernel32.LocalFree, [ctypes.c_void_p], ctypes.c_void_p),
    ]
    for funcao, argumentos, retorno in assinaturas:
        funcao.argtypes = argumentos
        funcao.restype = retorno
    return advapi32, kernel32


def _conferir(ok: int) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def _texto_do_sid(sid: int) -> str:
    advapi32, kernel32 = _api_windows()
    texto = ctypes.c_void_p()
    _conferir(advapi32.ConvertSidToStringSidW(sid, ctypes.byref(texto)))
    try:
        return ctypes.wstring_at(texto.value)
    finally:
        kernel32.LocalFree(texto)


def _sid_do_usuario() -> str:
    advapi32, kernel32 = _api_windows()
    token = ctypes.c_void_p()
    _conferir(
        advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token))
    )
    try:
        tamanho = ctypes.c_ulong()
        advapi32.GetTokenInformation(token, TOKEN_USER, None, 0, ctypes.byref(tamanho))
        dados = ctypes.create_string_buffer(tamanho.value)
        _conferir(
            advapi32.GetTokenInformation(token, TOKEN_USER, dados, tamanho, ctypes.byref(tamanho))
        )
        return _texto_do_sid(ctypes.c_void_p.from_buffer(dados).value)
    finally:
        kernel32.CloseHandle(token)


def _abrir_sem_seguir(raiz: Path) -> int:
    import msvcrt

    _, kernel32 = _api_windows()
    handle = kernel32.CreateFileW(
        str(raiz),
        # O Windows só aplica o compartilhamento a quem pede também listar a pasta.
        READ_CONTROL | FILE_READ_ATTRIBUTES | FILE_LIST_DIRECTORY,
        COMPARTILHAR_SEM_APAGAR,
        None,
        OPEN_EXISTING,
        FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if handle == HANDLE_INVALIDO:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        kernel32.CloseHandle(handle)
        raise


def _quem_acessa(descritor_da_raiz: int) -> set[str]:
    import msvcrt

    advapi32, kernel32 = _api_windows()
    dono, dacl, descritor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    erro = advapi32.GetSecurityInfo(
        msvcrt.get_osfhandle(descritor_da_raiz),
        SE_FILE_OBJECT,
        OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
        ctypes.byref(dono),
        None,
        ctypes.byref(dacl),
        None,
        ctypes.byref(descritor),
    )
    if erro:
        raise ctypes.WinError(erro)
    try:
        sids = {_texto_do_sid(dono.value)}
        if not dacl.value:
            return sids | {TODOS}
        for indice in range(ctypes.c_ushort.from_address(dacl.value + 4).value):
            ace = ctypes.c_void_p()
            _conferir(advapi32.GetAce(dacl, indice, ctypes.byref(ace)))
            tipo = ctypes.c_ubyte.from_address(ace.value).value
            if tipo in ACES_QUE_NEGAM:
                continue
            if tipo not in ACES_QUE_PERMITEM:
                return sids | {TODOS}
            sids.add(_texto_do_sid(ace.value + 8))
        return sids
    finally:
        kernel32.LocalFree(descritor)


def _preparar_raiz_no_windows(raiz: Path) -> None:
    advapi32, kernel32 = _api_windows()
    usuario = _sid_do_usuario()
    raiz.parent.mkdir(parents=True, exist_ok=True)
    descritor = ctypes.c_void_p()
    _conferir(
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{usuario})",
            1,
            ctypes.byref(descritor),
            None,
        )
    )
    try:
        atributos = _AtributosDeSeguranca(ctypes.sizeof(_AtributosDeSeguranca), descritor.value, 0)
        if not kernel32.CreateDirectoryW(str(raiz), ctypes.byref(atributos)):
            erro = ctypes.get_last_error()
            if erro != ERRO_JA_EXISTE:
                raise ctypes.WinError(erro)
    finally:
        kernel32.LocalFree(descritor)
    # Um handle só, sem partilhar DELETE: quem criou ou abriu a raiz antes poderia trocá-la
    # durante a conferência ou depois dela.
    aberta = _abrir_sem_seguir(raiz)
    try:
        info = os.fstat(aberta)
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not _quem_acessa(aberta) <= SIDS_CONFIAVEIS | {usuario}
        ):
            raise PermissionError(errno.EPERM, "outro usuário pode acessar a raiz das chamadas")
    finally:
        os.close(aberta)


def _preparar_raiz(raiz: Path) -> None:
    if sys.platform == "win32":
        _preparar_raiz_no_windows(raiz)
        return
    raiz.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        info = raiz.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) & 0o022
        ):
            raise PermissionError(errno.EPERM, "outro usuário pode escrever na raiz das chamadas")


def _apagar_sobras(raiz: Path) -> None:
    """A morte à força deixa a pasta da chamada para trás. Só sai a pasta com o nome das
    chamadas, porque a raiz pode ser uma pasta do usuário."""
    limite = time.time() - IDADE_DA_SOBRA
    for pasta in raiz.glob(f"{PASTA}*"):
        with contextlib.suppress(OSError):
            if NOME_DA_PASTA.fullmatch(pasta.name) and pasta.lstat().st_mtime < limite:
                shutil.rmtree(pasta, ignore_errors=True)


def _criar_pasta(raiz: Path) -> Path:
    """O mkdtemp do Python 3.11 repete sem fim no Windows quando a raiz nega a criação."""
    pasta = raiz / f"{PASTA}{secrets.token_hex(8)}"
    pasta.mkdir(mode=0o700)
    return pasta


def _matar(processo: subprocess.Popen) -> None:
    if os.name == "posix":
        if processo.returncode is None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(processo.pid, signal.SIGKILL)
    elif processo.poll() is None:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(processo.pid)], capture_output=True, check=False
        )
        processo.kill()


def _esperar_sem_recolher(processo: subprocess.Popen) -> None:
    if os.name == "posix" and hasattr(os, "waitid"):
        try:
            os.waitid(os.P_PID, processo.pid, os.WEXITED | os.WNOWAIT)
        except ChildProcessError:
            # Com o SIGCHLD ignorado, o sistema já recolheu o claude. O wait marca o fim, e o
            # grupo não recebe sinal num PID que pode ser de outro processo.
            processo.wait()
    else:
        processo.wait()


class Cancelamento:
    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._parar: Callable[[], object] | None = None
        self._cancelada = False
        self._prazo: float | None = None
        self._cancelada_ao_recolher = False

    @property
    def cancelada(self) -> bool:
        return self._cancelada

    @property
    def cancelada_ao_recolher(self) -> bool:
        """Se o cancelamento chegou antes do recolher. Um prazo que vence depois do fim natural
        do claude não muda o motivo do fim."""
        return self._cancelada_ao_recolher

    def iniciou(self, parar: Callable[[], object]) -> None:
        with self._trava:
            self._parar = parar
            if self._cancelada:
                parar()

    def cancelar(self, prazo: float | None = None) -> None:
        """`prazo`: os segundos do prazo que venceu, quando é ele que cancela."""
        with self._trava:
            if not self._cancelada:
                self._prazo = prazo
            self._cancelada = True
            if self._parar is not None:
                self._parar()

    def motivo(self) -> PassouDoPrazo | EncerradoAntesDoResult:
        """Por que a chamada cancelada parou sem result."""
        return EncerradoAntesDoResult() if self._prazo is None else PassouDoPrazo(self._prazo)

    def recolher(self, processo: subprocess.Popen) -> int:
        with self._trava:
            self._parar = None
            self._cancelada_ao_recolher = self._cancelada
            _matar(processo)
            return processo.wait()


def executar(
    claude: Sequence[str],
    raiz: Path,
    pedido: Pedido | PedidoDeAgente,
    cancelamento: Cancelamento | None = None,
    fora_do_ambiente: Sequence[str] = (),
    avisar: Callable[[str], object] = lambda linha: None,
) -> Iterator[Evento]:
    """`avisar` recebe a linha de log de cada fim anormal do claude."""
    cancelamento = cancelamento or Cancelamento()
    raiz = raiz.absolute()
    ambiente = {k: v for k, v in os.environ.items() if k not in fora_do_ambiente}
    try:
        _preparar_raiz(raiz)
        _apagar_sobras(raiz)
        pasta = _criar_pasta(raiz)
    except OSError as exc:
        yield Erro(f"a pasta da chamada não foi criada: {_motivo(exc)}")
        return
    try:
        chamada = montar(claude, pasta, pedido)
        try:
            for arquivo, conteudo in chamada.arquivos.items():
                (pasta / arquivo).write_bytes(conteudo.encode("utf-8"))
            processo = subprocess.Popen(
                chamada.argv,
                cwd=pasta,
                env={**ambiente, **AMBIENTE},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=os.name == "posix",
            )
        except OSError as exc:
            yield Erro(f"o claude não iniciou: {_motivo(exc)}")
            return
        stderr: list[bytes] = []
        leitor = threading.Thread(target=lambda: stderr.append(processo.stderr.read()), daemon=True)
        leitor.start()
        cancelamento.iniciou(functools.partial(_matar, processo))
        resultado: Resultado | None = None
        try:
            try:
                processo.stdin.write(pedido.mensagem.encode("utf-8"))
                processo.stdin.close()
            except OSError:
                pass
            saida = io.TextIOWrapper(processo.stdout, encoding="utf-8", errors="replace")
            for evento in _linhas(saida):
                if isinstance(evento, Resultado):
                    resultado = evento
                    break
                yield evento
            _esperar_sem_recolher(processo)
        finally:
            codigo = cancelamento.recolher(processo)
        if resultado is not None:
            if cancelamento.cancelada_ao_recolher:
                avisar(linha_do_fim(pedido, TravouDepoisDoResult()))
            yield Resultado(resultado.evento, codigo)
        elif cancelamento.cancelada_ao_recolher:
            avisar(linha_do_fim(pedido, cancelamento.motivo()))
            yield falhou(cancelamento.motivo())
        else:
            avisar(linha_do_fim(pedido, SaiuSemResult(codigo)))
            leitor.join(ESPERA_DO_FIM)
            yield falhou(SaiuSemResult(codigo), _texto(stderr))
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def achar_claude(claude: str) -> str:
    caminho = os.path.abspath(shutil.which(claude) or claude)
    if caminho.lower().endswith((".cmd", ".bat")):
        raise ValueError("o claude precisa ser um executável, não um script .cmd ou .bat")
    if not os.path.isfile(caminho):
        raise ValueError(f"não achei o claude em {caminho!r}")
    return caminho


def versao_do_claude(claude: Sequence[str]) -> str:
    saida = subprocess.run(
        [*claude, "--version"],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=20,
        check=True,
    ).stdout
    return saida.decode("utf-8", errors="replace").strip()


@dataclass
class Ponte:
    claude: Sequence[str]
    raiz: Path
    token: str
    limite: int
    prazo: float
    keepalive: float = 15.0
    portas_mcp: Collection[int] = frozenset()
    _ativas: set[Cancelamento] = field(default_factory=set)
    _trava: threading.Lock = field(default_factory=threading.Lock)

    @property
    def em_uso(self) -> int:
        return len(self._ativas)

    def entrar(self, chamada: Cancelamento) -> bool:
        with self._trava:
            if len(self._ativas) >= self.limite:
                return False
            self._ativas.add(chamada)
            return True

    def sair(self, chamada: Cancelamento) -> None:
        with self._trava:
            self._ativas.discard(chamada)

    def encerrar(self) -> None:
        with self._trava:
            self.limite = 0
            ativas = list(self._ativas)
        for chamada in ativas:
            chamada.cancelar()
        fim = time.monotonic() + ESPERA_DO_FIM
        while self._ativas and time.monotonic() < fim:
            time.sleep(0.02)


def _em_blocos(arquivo: BinaryIO, tamanho: int, guardar: bool) -> bytes:
    """Lê `tamanho` bytes em blocos de 64 KiB. Sem `guardar`, descarta cada bloco: um corpo
    recusado não fica na memória."""
    partes = []
    while tamanho and (parte := arquivo.read(min(tamanho, 65536))):
        tamanho -= len(parte)
        if guardar:
            partes.append(parte)
    return b"".join(partes)


class _Repasse(BaseHTTPRequestHandler):
    """Fica entre o claude e o servidor MCP do worker. O claude segue um redirecionamento 307 ou
    308 para qualquer porta do host, e o worker pode mandar um."""

    timeout = 30
    server: "ServidorDeRepasse"

    def do_GET(self) -> None:
        self._recusar(405)

    do_DELETE = do_PUT = do_PATCH = do_OPTIONS = do_HEAD = do_GET

    def do_POST(self) -> None:
        tamanho = self.headers.get("Content-Length", "")
        if self.path != "/mcp":
            self._recusar(404)
        elif not (tamanho.isascii() and tamanho.isdecimal()):
            self._responder(411)
        elif len(tamanho) > 9 or int(tamanho) > CORPO_MAXIMO:
            self._responder(413)
        else:
            self._responder(*self._repassar(self.rfile.read(int(tamanho))))

    def _recusar(self, status: int) -> None:
        """Lê o corpo declarado antes de recusar. No Windows, um corpo que chega depois do
        fechamento faz o socket mandar RST, e o cliente perde a resposta já enviada."""
        tamanho = self.headers.get("Content-Length", "")
        if tamanho.isascii() and tamanho.isdecimal() and len(tamanho) <= 9:
            try:
                _em_blocos(self.rfile, min(int(tamanho), CORPO_MAXIMO), guardar=False)
            except OSError:
                self.close_connection = True
                return
        self._responder(status)

    def _repassar(self, corpo: bytes) -> tuple[int, bytes]:
        cabecalhos = {nome: self.headers[nome] for nome in REPASSADOS if nome in self.headers}
        prazo = PRAZO_DA_FERRAMENTA_MS / 1000
        conexao = http.client.HTTPConnection("127.0.0.1", self.server.destino, timeout=prazo)
        with contextlib.closing(conexao):
            try:
                conexao.request("POST", "/mcp", corpo, cabecalhos)
                resposta = conexao.getresponse()
                conteudo = resposta.read(CORPO_MAXIMO + 1)
            except (OSError, http.client.HTTPException):
                return 502, b""
        desviou = not (200 <= resposta.status < 300 or 400 <= resposta.status < 600)
        if desviou or len(conteudo) > CORPO_MAXIMO:
            return 502, b""
        return resposta.status, conteudo

    def _responder(self, status: int, corpo: bytes = b"") -> None:
        try:
            self.send_response(status)
            if corpo:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        except OSError:
            self.close_connection = True

    def log_message(self, *args: Any) -> None:
        pass


class ServidorDeRepasse(ThreadingHTTPServer):
    allow_reuse_address = os.name == "posix"
    daemon_threads = True

    def __init__(self, destino: int):
        self.destino = destino
        super().__init__(("127.0.0.1", 0), _Repasse)


@contextlib.contextmanager
def sem_desvio(pedido: Pedido | PedidoDeAgente) -> Iterator[Pedido | PedidoDeAgente]:
    if isinstance(pedido, Pedido):
        yield pedido
        return
    servidor = ServidorDeRepasse(int(URL_DO_MCP.fullmatch(pedido.mcp_url)[1]))
    threading.Thread(target=servidor.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield replace(pedido, mcp_url=f"http://127.0.0.1:{servidor.server_address[1]}/mcp")
    finally:
        servidor.shutdown()
        servidor.server_close()


class PedidoInvalido(ValueError):
    pass


CAMINHOS: dict[str, type[Pedido] | type[PedidoDeAgente]] = {
    "/responder_json": Pedido,
    "/executar_agente": PedidoDeAgente,
}


def _conferir_agente(dados: dict[str, Any], portas_mcp: Collection[int]) -> None:
    url = URL_DO_MCP.fullmatch(dados["mcp_url"])
    if not url:
        raise PedidoInvalido("mcp_url precisa ser http://127.0.0.1:<porta>/mcp")
    # Com qualquer porta, quem tem o token usaria o claude para chegar a outro servidor do host.
    if (porta := int(url[1])) not in portas_mcp:
        raise PedidoInvalido(
            f"a ponte não aceita o servidor MCP na porta {porta}; "
            f"suba a ponte com --porta-mcp {porta}"
        )
    if not TOKEN_DO_MCP.fullmatch(dados["mcp_token"]):
        raise PedidoInvalido("mcp_token tem caractere fora da lista")
    limite = dados.get("limite")
    if limite is not None and not (type(limite) in (int, float) and 0 < limite < float("inf")):
        raise PedidoInvalido("limite precisa ser um número maior que zero")


def ler_pedido(
    corpo: bytes,
    tipo: type[Pedido] | type[PedidoDeAgente] = Pedido,
    portas_mcp: Collection[int] = frozenset(),
) -> Pedido | PedidoDeAgente:
    try:
        dados = json.loads(corpo)
        json.dumps(dados, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError) as exc:
        raise PedidoInvalido("o corpo não é um JSON em UTF-8") from exc
    if not isinstance(dados, dict):
        raise PedidoInvalido("o corpo não é um objeto")
    if fora := sorted(dados.keys() - {campo.name for campo in fields(tipo)}):
        raise PedidoInvalido(f"campo fora da lista: {', '.join(fora)}")
    for campo in (campo.name for campo in fields(tipo) if campo.default is MISSING):
        if not isinstance(dados.get(campo), str):
            raise PedidoInvalido(f"{campo} precisa ser um texto")
    if not NOME_DE_MODELO.fullmatch(dados["modelo"]):
        raise PedidoInvalido("modelo não é um nome de modelo")
    if dados.get("effort") is not None and dados["effort"] not in EFFORTS:
        raise PedidoInvalido("effort fora da lista")
    if not isinstance(dados.get("json_schema"), dict | None):
        raise PedidoInvalido("json_schema precisa ser um objeto")
    if tipo is PedidoDeAgente:
        _conferir_agente(dados, portas_mcp)
    return tipo(**dados)


def _sse(evento: Evento) -> bytes:
    if isinstance(evento, Progresso):
        nome, dados = "progresso", evento.evento
    elif isinstance(evento, Resultado):
        nome, dados = "resultado", {"evento": evento.evento, "codigo": evento.codigo}
    else:
        nome, dados = "erro", {"texto": evento.texto, "motivo": evento.motivo}
    return f"event: {nome}\ndata: {json.dumps(dados)}\n\n".encode("ascii")


def _restantes(eventos: "queue.SimpleQueue[Evento | None]") -> Iterator[Evento]:
    while True:
        try:
            evento = eventos.get_nowait()
        except queue.Empty:
            return
        if evento is not None:
            yield evento


class _Handler(BaseHTTPRequestHandler):
    timeout = 30
    server: "ServidorDaPonte"

    def do_GET(self) -> None:
        if not self._autorizado():
            self._json(401, {"erro": "token errado"})
        elif self.path != "/saude":
            self._json(404, {"erro": "caminho desconhecido"})
        else:
            self._saude()

    def do_POST(self) -> None:
        tamanho = self.headers.get("Content-Length", "")
        if not tamanho.isdecimal():
            self._json(411, {"erro": "falta o Content-Length"})
            return
        if len(tamanho) > 9:
            self._json(413, {"erro": "corpo grande demais"})
            return
        autorizado = self._autorizado()
        if not autorizado and int(tamanho) > CORPO_SEM_TOKEN:
            # Quem não tem o token não faz a ponte ler um corpo grande.
            self._json(401, {"erro": "token errado"})
            self._descartar(int(tamanho))
            return
        if int(tamanho) > CORPO_MAXIMO:
            self._corpo(int(tamanho), guardar=False)
            self._json(413, {"erro": "corpo grande demais"})
            return
        corpo = self._corpo(int(tamanho), guardar=autorizado)
        if not autorizado:
            self._json(401, {"erro": "token errado"})
        elif (tipo := CAMINHOS.get(self.path)) is None:
            self._json(404, {"erro": "caminho desconhecido"})
        else:
            try:
                pedido = ler_pedido(corpo, tipo, self.server.ponte.portas_mcp)
            except PedidoInvalido as exc:
                self._json(400, {"erro": str(exc)})
            else:
                self._chamar(pedido)

    def _autorizado(self) -> bool:
        enviado = self.headers.get("Authorization", "").encode("utf-8", "surrogateescape")
        return hmac.compare_digest(enviado, f"Bearer {self.server.ponte.token}".encode())

    def _descartar(self, tamanho: int) -> None:
        """Fecha a escrita e descarta o corpo que ainda chega, até CORPO_MAXIMO bytes e
        DESCARTE_SEM_TOKEN segundos: fechar com bytes por ler manda um RST, que apaga do cliente
        o 401 que ele ainda não leu."""
        fim = time.monotonic() + DESCARTE_SEM_TOKEN
        resto = min(tamanho, CORPO_MAXIMO)
        with contextlib.suppress(OSError):
            self.connection.shutdown(socket.SHUT_WR)
            while resto > 0 and (espera := fim - time.monotonic()) > 0:
                self.connection.settimeout(espera)
                if not (parte := self.rfile.read1(min(resto, 65536))):
                    return
                resto -= len(parte)

    def _corpo(self, tamanho: int, guardar: bool) -> bytes:
        return _em_blocos(self.rfile, tamanho, guardar)

    def _json(self, status: int, dados: dict[str, Any]) -> None:
        corpo = json.dumps(dados).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _saude(self) -> None:
        ponte = self.server.ponte
        try:
            versao = versao_do_claude(ponte.claude)
        except (OSError, subprocess.SubprocessError) as exc:
            self._json(502, {"erro": f"o claude não informou a versão: {type(exc).__name__}"})
            return
        self._json(200, {"versao": versao, "limite": ponte.limite, "em_uso": ponte.em_uso})

    def _chamar(self, pedido: Pedido | PedidoDeAgente) -> None:
        ponte = self.server.ponte
        chamada = Cancelamento()
        if not ponte.entrar(chamada):
            self._json(503, {"erro": "a ponte está no limite de chamadas simultâneas"})
            return
        eventos: queue.SimpleQueue[Evento | None] = queue.SimpleQueue()

        def rodar() -> None:
            final: Evento | None = None
            avisar = functools.partial(self.log_message, "%s")
            try:
                with sem_desvio(pedido) as protegido:
                    for evento in executar(
                        ponte.claude, ponte.raiz, protegido, chamada, avisar=avisar
                    ):
                        if isinstance(evento, Progresso):
                            eventos.put(evento)
                        else:
                            final = evento
            finally:
                ponte.sair(chamada)
                eventos.put(final)
                eventos.put(None)

        execucao = threading.Thread(target=rodar, daemon=True)
        final = None
        try:
            try:
                execucao.start()
                final = self._transmitir(eventos)
            finally:
                chamada.cancelar(None if final is None else ponte.prazo)
                if execucao.is_alive():
                    execucao.join(ESPERA_DO_FIM)
                ponte.sair(chamada)
            if final is not None:
                final = next((e for e in _restantes(eventos) if isinstance(e, Resultado)), final)
                self.wfile.write(_sse(final))
        except OSError:
            self.close_connection = True

    def _transmitir(self, eventos: "queue.SimpleQueue[Evento | None]") -> Erro | None:
        ponte = self.server.ponte
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        escrita = time.monotonic()
        fim = escrita + ponte.prazo
        vigia = selectors.DefaultSelector()
        vigia.register(self.connection, selectors.EVENT_READ)
        with vigia:
            return self._repassar(eventos, vigia, escrita, fim)

    def _repassar(
        self,
        eventos: "queue.SimpleQueue[Evento | None]",
        vigia: selectors.BaseSelector,
        escrita: float,
        fim: float,
    ) -> Erro | None:
        ponte = self.server.ponte
        while not self._cliente_fechou(vigia):
            agora = time.monotonic()
            if agora >= fim:
                return falhou(PassouDoPrazo(ponte.prazo))
            if agora - escrita >= ponte.keepalive:
                self.wfile.write(b": keepalive\n\n")
                escrita = agora
            try:
                evento = eventos.get(timeout=0.1)
            except queue.Empty:
                continue
            if evento is None:
                return None
            self.wfile.write(_sse(evento))
            escrita = time.monotonic()
        return None

    def _cliente_fechou(self, vigia: selectors.BaseSelector) -> bool:
        return bool(vigia.select(0)) and self.connection.recv(1, socket.MSG_PEEK) == b""


class ServidorDaPonte(ThreadingHTTPServer):
    allow_reuse_address = os.name == "posix"
    request_queue_size = 128
    daemon_threads = True

    def __init__(self, endereco: str, porta: int, ponte: Ponte):
        ip = socket.gethostbyname(endereco)
        if ipaddress.ip_address(ip).is_unspecified:
            raise ValueError(f"a ponte não escuta em {endereco!r}: ficaria exposta à rede")
        self.ponte = ponte
        super().__init__((ip, porta), _Handler)

    @property
    def url(self) -> str:
        return f"http://{self.server_address[0]}:{self.server_address[1]}"


def _interromper(sinal: int, quadro: Any) -> None:
    raise KeyboardInterrupt


def main(argumentos: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Ponte entre a plataforma e o claude do host.")
    parser.add_argument("--endereco", default="127.0.0.1", help="endereço de escuta")
    parser.add_argument("--porta", type=int, default=8765)
    parser.add_argument("--claude", default="claude", help="executável do claude")
    parser.add_argument("--raiz", type=Path, help="raiz das chamadas")
    parser.add_argument("--limite", type=int, default=4, help="chamadas simultâneas")
    parser.add_argument("--prazo", type=float, default=PRAZO, help="segundos por chamada")
    parser.add_argument(
        "--porta-mcp",
        type=int,
        action="append",
        default=[],
        help="porta do servidor MCP que a ponte aceita: a porta das ferramentas do agente na "
        "plataforma, 8766 por padrão; repita para mais de uma. Sem ela, a ponte recusa o "
        "executar_agente",
    )
    opcoes = parser.parse_args(argumentos)
    if opcoes.limite < 1:
        parser.error("o limite precisa ser ao menos 1")
    if not opcoes.prazo > 0:
        parser.error("o prazo precisa ser um número de segundos maior que zero")
    if not all(0 < porta <= 65535 for porta in opcoes.porta_mcp):
        parser.error("a --porta-mcp precisa ser uma porta de 1 a 65535")
    try:
        claude = achar_claude(opcoes.claude)
    except ValueError as exc:
        parser.error(f"{exc}; use --claude")
    ponte = Ponte(
        claude=[claude],
        raiz=opcoes.raiz or raiz_padrao(),
        token=secrets.token_urlsafe(32),
        limite=opcoes.limite,
        prazo=opcoes.prazo,
        portas_mcp=frozenset(opcoes.porta_mcp),
    )
    try:
        servidor = ServidorDaPonte(opcoes.endereco, opcoes.porta, ponte)
    except (OSError, OverflowError, ValueError) as exc:
        parser.error(str(exc))
    for nome in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        sinal = getattr(signal, nome, None)
        if sinal and signal.getsignal(sinal) is not signal.SIG_IGN:
            signal.signal(sinal, _interromper)
    if hasattr(signal, "SIGCHLD"):
        # Com o SIGCHLD ignorado, o sistema recolhe o claude antes do waitid e o código se perde.
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    print(f"Endereço: {servidor.url}\nToken: {ponte.token}", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ponte.encerrar()
        servidor.server_close()


if __name__ == "__main__":
    main()
