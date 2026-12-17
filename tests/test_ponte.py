import contextlib
import ctypes
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import types
from dataclasses import replace
from pathlib import Path
from typing import get_args

import httpx
import pytest
from apoio import VALID
from roteiro_claude import CLAUDE, MODELOS
from test_headless import INIT, ask, result

from plataforma.modelo import ponte_claude
from plataforma.modelo.headless import Headless
from plataforma.modelo.ponte_claude import (
    Cancelamento,
    Erro,
    Pedido,
    Ponte,
    Progresso,
    Resultado,
    ServidorDaPonte,
    executar,
    ler_pedido,
    main,
)
from plataforma.modelo.provedor import TEXTO, ErroDoProvedor
from plataforma.modelo.tipos import Effort, Usage
from plataforma.modelo.transporte_ponte import TransportePonte, ponte_client

PEDIDO = Pedido("Você é avaliador.", "Avalie o card ação.\n", "opus", "high", {"type": "object"})
LOTADA = "a ponte respondeu 503: a ponte está no limite de chamadas simultâneas"
CORPO = {"sistema": "s", "mensagem": "m", "modelo": "opus"}


def passou(prazo):
    motivo = (
        f"o claude travou: passou do prazo de {prazo} s e foi encerrado; "
        "por isso o custo da chamada não foi informado"
    )
    return Erro(motivo, motivo)


def ate_o_final(eventos):
    for evento in eventos:
        if not isinstance(evento, Progresso):
            eventos.close()
            return evento
    return None


def espera(condicao, segundos=10.0):
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        if condicao():
            return True
        time.sleep(0.02)
    return False


def test_the_bridge_answers_the_headless_provider(roteiro, subir):
    roteiro.passos({"linhas": [INIT, result(structured=json.loads(VALID))]})

    _, usage = ask(Headless(subir().transporte(), MODELOS))

    assert usage == Usage(input_tokens=2002, output_tokens=159, cost_usd=0.0125)
    assert espera(lambda: list(roteiro.raiz.iterdir()) == [])


def test_the_bridge_keeps_the_key_the_user_set_on_the_host(roteiro, subir, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-do-usuario")
    roteiro.passos({"linhas": [result(texto="ok")]})

    list(subir().transporte()(PEDIDO))

    assert roteiro.chamadas()[0]["chave"] == "chave-do-usuario"


def test_both_transports_run_the_same_command_with_the_same_files(roteiro, subir):
    passo = {"linhas": [INIT, result(texto="ok")], "codigo": 3}
    roteiro.passos(passo, passo)

    local = list(executar(CLAUDE, roteiro.raiz, PEDIDO))
    pela_ponte = list(subir().transporte()(PEDIDO))

    assert pela_ponte == local
    assert pela_ponte[-1].codigo == 3
    primeira, segunda = (
        json.loads(json.dumps(c).replace(json.dumps(c["cwd"])[1:-1], "PASTA"))
        for c in roteiro.chamadas()
    )
    assert primeira == segunda
    assert primeira["cwd"] == "PASTA"


def test_the_events_come_in_order_and_progress_hides_the_content(roteiro, subir):
    init = {**INIT, "mcp_servers": [{"name": "passo", "status": "failed", "x": 1}], "cwd": "C:/x"}
    uso = {"type": "tool_use", "name": "buscar", "input": {"q": "segredo do card"}}
    fala = {"type": "assistant", "message": {"content": [{"type": "text", "text": "oi"}, uso]}}
    torto = {"type": "user", "message": {"content": "texto"}}
    roteiro.passos({"linhas": [init, fala, torto, result(texto="ok")]})

    eventos = list(subir().transporte()(PEDIDO))

    assert eventos == [
        Progresso({"tipo": "system", "mcp_servers": [{"name": "passo", "status": "failed"}]}),
        Progresso({"tipo": "assistant", "ferramentas": ["buscar"]}),
        Progresso({"tipo": "user"}),
        Resultado(result(texto="ok"), 0),
    ]


def test_a_progress_event_arrives_before_the_claude_ends(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20})
    inicio = time.monotonic()

    eventos = subir().transporte()(PEDIDO)

    assert isinstance(next(eventos), Progresso)
    assert time.monotonic() - inicio < 10
    eventos.close()


def test_an_exit_without_result_reaches_the_provider_with_stderr(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "stderr": "schema recusado", "codigo": 1})

    with pytest.raises(ErroDoProvedor, match="código 1 sem result; .* no stderr: schema recusado"):
        ask(Headless(subir().transporte(), MODELOS), formato=TEXTO)


@pytest.mark.parametrize("token", ["errado", "segredo2", "segred"])
@pytest.mark.parametrize(
    ("metodo", "caminho"), [("POST", "/responder_json"), ("GET", "/saude"), ("GET", "/outro")]
)
def test_the_wrong_token_is_unauthorized_and_runs_nothing(
    roteiro,
    subir,
    token,
    metodo,
    caminho,
):
    roteiro.passos({"linhas": [result(texto="ok")]})

    resposta = subir().cliente(token).request(metodo, caminho, json=CORPO)

    assert resposta.status_code == 401
    assert roteiro.chamadas() == []


def test_without_the_token_a_body_up_to_the_limit_still_gets_the_401(subir):
    url = subir().servidor.url + "/responder_json"
    corpo = b"m" * ponte_claude.CORPO_SEM_TOKEN

    status = [httpx.post(url, content=corpo, trust_env=False).status_code for _ in range(10)]

    assert status == [401] * 10


def _sem_token(subida, tamanho):
    """Um POST sem o token que declara `tamanho` bytes e ainda não mandou o corpo."""
    conexao = socket.create_connection(subida.servidor.server_address, timeout=5)
    conexao.sendall(
        f"POST /responder_json HTTP/1.1\r\nContent-Length: {tamanho}\r\n\r\n".encode("ascii")
    )
    return conexao


def _ate_fechar(conexao):
    """A resposta inteira, até a ponte fechar a conexão; TimeoutError se ela não fecha."""
    return b"".join(iter(lambda: conexao.recv(65536), b""))


def test_without_the_token_a_body_up_to_the_limit_is_read_before_the_401(subir):
    tamanho = ponte_claude.CORPO_SEM_TOKEN
    with _sem_token(subir(), tamanho) as conexao:
        conexao.settimeout(0.3)
        with pytest.raises(TimeoutError):
            conexao.recv(1)
        conexao.settimeout(5)
        conexao.sendall(b"m" * tamanho)
        resposta = _ate_fechar(conexao)

    assert resposta.split(b" ")[1] == b"401"


def test_without_the_token_a_bigger_body_gets_the_401_without_being_read(subir):
    with _sem_token(subir(), ponte_claude.CORPO_SEM_TOKEN + 1) as conexao:
        resposta = _ate_fechar(conexao)

    assert resposta.split(b" ")[1] == b"401"


def test_without_the_token_a_body_over_the_maximum_gets_the_401_without_being_read(subir):
    with _sem_token(subir(), ponte_claude.CORPO_MAXIMO + 1) as conexao:
        resposta = _ate_fechar(conexao)

    assert resposta.split(b" ")[1] == b"401"


@pytest.mark.parametrize("tamanho", [ponte_claude.CORPO_SEM_TOKEN + 1, 5_000_000])
def test_an_old_token_with_a_big_body_reaches_the_client_as_a_401(roteiro, subir, tamanho):
    roteiro.passos({"linhas": [result(texto="ok")]})
    transporte = TransportePonte(subir().cliente("velho"))

    eventos = list(transporte(replace(PEDIDO, mensagem="m" * tamanho)))

    assert eventos == [Erro("a ponte respondeu 401: token errado")]
    assert roteiro.chamadas() == []


@pytest.mark.parametrize(
    "corpo",
    [
        {**CORPO, "ferramentas": ["Bash"]},
        {**CORPO, "limite": 1},
        {"sistema": "s", "mensagem": "m"},
        {**CORPO, "mensagem": None},
        {**CORPO, "modelo": ""},
        {**CORPO, "modelo": "--dangerously-skip-permissions"},
        {**CORPO, "modelo": "opus\x00"},
        {**CORPO, "sistema": 3},
        {**CORPO, "modelo": 'x" & echo injetado & rem "'},
        {**CORPO, "effort": "--mcp-config"},
        {**CORPO, "effort": 3},
        {**CORPO, "json_schema": "x"},
        {**CORPO, "mensagem": "\ud800"},
        ["lista"],
    ],
)
def test_a_body_outside_the_accepted_fields_is_refused(roteiro, subir, corpo):
    roteiro.passos({"linhas": [result(texto="ok")]})

    resposta = subir().cliente().post("/responder_json", content=json.dumps(corpo))

    assert resposta.status_code == 400
    assert roteiro.chamadas() == []


@pytest.mark.parametrize("corpo", [b"", b"{", b"\xff", b"[" * 100_000])
def test_a_body_that_is_not_json_is_refused(subir, corpo):
    assert subir().cliente().post("/responder_json", content=corpo).status_code == 400


@pytest.mark.parametrize(
    ("tamanho", "status"), [(None, 411), ("-1", 411), ("x", 411), ("9" * 5000, 413)]
)
def test_a_body_without_an_acceptable_size_is_refused(subir, tamanho, status):
    conexao = http.client.HTTPConnection(*subir().servidor.server_address, timeout=10)
    conexao.putrequest("POST", "/responder_json")
    conexao.putheader("Authorization", "Bearer segredo")
    if tamanho:
        conexao.putheader("Content-Length", tamanho)
    conexao.endheaders()

    assert conexao.getresponse().status == status
    conexao.close()


def test_a_body_over_the_maximum_is_refused_with_413(subir):
    transporte = subir().transporte()

    eventos = list(transporte(replace(PEDIDO, mensagem="m" * 10_000_000)))

    assert eventos == [Erro("a ponte respondeu 413: corpo grande demais")]


@pytest.mark.parametrize(
    ("metodo", "caminho"), [("GET", "/"), ("POST", "/outro"), ("POST", "/saude")]
)
def test_an_unknown_path_is_not_found(subir, metodo, caminho):
    assert subir().cliente().request(metodo, caminho, json=CORPO).status_code == 404


def test_the_bridge_accepts_every_effort_of_the_platform():
    assert set(ponte_claude.EFFORTS) == set(get_args(Effort))


def test_health_shows_version_limit_and_calls_in_use(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20})
    subida = subir()
    saude = subida.cliente().get

    assert saude("/saude").json() == {"versao": "9.9.9 (Claude Falso)", "limite": 2, "em_uso": 0}
    eventos = subida.transporte()(PEDIDO)
    next(eventos)
    assert saude("/saude").json()["em_uso"] == 1
    eventos.close()
    assert espera(lambda: saude("/saude").json()["em_uso"] == 0)


def test_health_without_a_claude_is_a_bad_gateway(subir, tmp_path):
    resposta = subir(claude=[str(tmp_path / "nao-existe.exe")]).cliente().get("/saude")

    assert resposta.status_code == 502
    assert tmp_path.name not in resposta.text


def test_closing_the_connection_kills_the_claude_and_its_children(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20, "filho": True})
    subida = subir()
    pulso = roteiro.pasta / "pulso"
    eventos = subida.transporte()(PEDIDO)
    next(eventos)
    assert espera(pulso.exists)

    inicio = time.monotonic()
    eventos.close()

    assert espera(lambda: subida.ponte.em_uso == 0, 5)
    assert time.monotonic() - inicio < 5
    parado = pulso.read_text()
    time.sleep(0.5)
    assert pulso.read_text() == parado
    assert list(roteiro.raiz.iterdir()) == []


def test_a_call_cancelled_before_the_claude_starts_is_killed_at_the_start(roteiro):
    roteiro.passos({"linhas": [], "dorme": 20})
    chamada = Cancelamento()
    chamada.cancelar()

    inicio = time.monotonic()
    list(executar(CLAUDE, roteiro.raiz, PEDIDO, chamada))

    assert time.monotonic() - inicio < 5


def test_a_call_past_the_deadline_is_an_error_and_is_killed(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20, "filho": True})
    subida = subir(prazo=1.0)
    pulso = roteiro.pasta / "pulso"
    inicio = time.monotonic()

    eventos = list(subida.transporte()(PEDIDO))

    assert time.monotonic() - inicio < 4
    assert eventos[-1] == passou(1)
    assert subida.ponte.em_uso == 0
    parado = pulso.read_text()
    time.sleep(0.5)
    assert pulso.read_text() == parado


def test_the_deadline_counts_from_the_start_of_the_call(roteiro, subir):
    roteiro.passos({"linhas": [INIT] * 200 + [result(texto="ok")], "intervalo": 0.02})
    inicio = time.monotonic()

    eventos = list(subir(prazo=1.0).transporte()(PEDIDO))

    assert eventos[-1] == passou(1)
    assert time.monotonic() - inicio < 2.5


def test_a_result_read_before_the_deadline_is_not_lost(roteiro, subir):
    roteiro.passos({"linhas": [result(texto="ok")], "dorme": 20})
    inicio = time.monotonic()

    ultimo = list(subir(prazo=1.0).transporte()(PEDIDO))[-1]

    assert time.monotonic() - inicio < 4
    assert isinstance(ultimo, Resultado)
    assert ultimo.evento == result(texto="ok")


def test_a_stuck_call_gives_the_slot_back(roteiro, subir, monkeypatch):
    monkeypatch.setattr(ponte_claude, "ESPERA_DO_FIM", 0.5)
    preso = {"linhas": [INIT], "filho": True, "solto": True, "codigo": 1}
    roteiro.passos(preso, {"linhas": [result(texto="ok")]})
    transporte = subir(limite=1, prazo=1.0).transporte()
    inicio = time.monotonic()
    try:
        assert ate_o_final(transporte(PEDIDO)) == passou(1)
        assert time.monotonic() - inicio < 4
        assert isinstance(ate_o_final(transporte(PEDIDO)), Resultado)
    finally:
        filho = roteiro.pasta / "pulso.pid"
        if filho.exists():
            with contextlib.suppress(OSError):
                os.kill(int(filho.read_text()), signal.SIGTERM)


def test_a_malformed_init_is_handled_alike_by_both_transports(roteiro, subir):
    passo = {"linhas": [{**INIT, "mcp_servers": 3}, result(texto="ok")]}
    roteiro.passos(passo, passo)

    assert list(subir().transporte()(PEDIDO)) == list(executar(CLAUDE, roteiro.raiz, PEDIDO))


def test_text_outside_ascii_reaches_the_client_intact(roteiro, subir):
    passo = {"linhas": [result(texto="linha um\u2028linha dois \x85 fim ação")]}
    roteiro.passos(passo, passo)

    assert list(subir().transporte()(PEDIDO)) == list(executar(CLAUDE, roteiro.raiz, PEDIDO))


def test_the_call_after_a_deadline_finds_the_slot_free(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20}, {"linhas": [result(texto="ok")]})
    transporte = subir(limite=1, prazo=0.5).transporte()

    assert ate_o_final(transporte(PEDIDO)) == passou(0.5)
    assert isinstance(ate_o_final(transporte(PEDIDO)), Resultado)


def test_a_silent_call_sends_keepalives(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 1.5})
    subida = subir(keepalive=0.2)

    with subida.cliente().stream("POST", "/responder_json", json=CORPO) as resposta:
        linhas = list(resposta.iter_lines())

    assert resposta.headers["content-type"] == "text/event-stream"
    assert linhas.count(": keepalive") >= 3


def test_calls_over_the_limit_are_refused_and_the_slot_comes_back(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20}, {"linhas": [result(texto="ok")]})
    subida = subir(limite=1)
    primeira = subida.transporte()(PEDIDO)
    next(primeira)

    assert list(subida.transporte()(PEDIDO)) == [Erro(LOTADA)]

    primeira.close()
    assert espera(lambda: subida.ponte.em_uso == 0, 5)
    assert isinstance(list(subida.transporte()(PEDIDO))[-1], Resultado)


def test_a_bridge_that_is_down_is_a_provider_error(subir):
    subida = subir()
    transporte = subida.transporte()
    subida.parar()

    with pytest.raises(ErroDoProvedor) as erro:
        ask(Headless(transporte, MODELOS), formato=TEXTO)

    texto = str(erro.value)
    assert texto.startswith(f"sem conexão com a ponte em {subida.servidor.url} (Connect")


@pytest.mark.parametrize(
    "corpo",
    [
        "event: outro\ndata: {}\n\n",
        "event: resultado\ndata: {}\n\n",
        "event: resultado\ndata: [\n\n",
        "event: erro\ndata: []\n\n",
    ],
)
def test_a_stream_out_of_shape_is_an_error(corpo):
    transporte = httpx.MockTransport(lambda pedido: httpx.Response(200, text=corpo))
    cliente = httpx.Client(base_url="http://ponte", transport=transporte)

    assert list(TransportePonte(cliente)(PEDIDO)) == [
        Erro("a resposta da ponte não está no formato esperado")
    ]


@pytest.mark.parametrize(
    "modelo", ["opus[1m]", "us.anthropic.claude-opus-4-5:0", "claude-opus-4-5@20251101", "a/b"]
)
def test_the_model_names_of_the_providers_are_accepted(modelo):
    assert ler_pedido(json.dumps({**CORPO, "modelo": modelo}).encode()).modelo == modelo


def test_a_connection_cut_in_the_middle_is_an_error():
    def cortar(pedido):
        raise httpx.ReadError("corte")

    cliente = httpx.Client(base_url="http://ponte", transport=httpx.MockTransport(cortar))

    assert list(TransportePonte(cliente)(PEDIDO)) == [
        Erro("sem conexão com a ponte em http://ponte (ReadError)")
    ]


@pytest.mark.parametrize(
    ("resposta", "texto"),
    [
        (httpx.Response(400, json={"erro": "effort fora da lista"}), "400: effort fora da lista"),
        (httpx.Response(502, text="<html>"), "502"),
        (httpx.Response(500, json=["erro"]), "500"),
        (httpx.Response(500, json={"erro": {"a": 1}}), "500"),
    ],
)
def test_a_refused_call_says_why(resposta, texto):
    transporte = httpx.MockTransport(lambda pedido: resposta)
    cliente = httpx.Client(base_url="http://ponte", transport=transporte)

    assert list(TransportePonte(cliente)(PEDIDO)) == [Erro(f"a ponte respondeu {texto}")]


def test_a_call_whose_thread_does_not_start_gives_the_slot_back(subir, monkeypatch):
    class SemThread:
        def __init__(self, **opcoes):
            pass

        def start(self):
            raise RuntimeError("can't start new thread")

        def is_alive(self):
            return False

    subida = subir(limite=1)
    falsa = types.SimpleNamespace(Thread=SemThread, Lock=threading.Lock)
    monkeypatch.setattr(ponte_claude, "threading", falsa)

    assert list(subida.transporte()(PEDIDO))[-1].texto.startswith("sem conexão com a ponte")
    assert subida.ponte.em_uso == 0


def test_a_stream_cut_before_the_result_is_a_provider_error():
    corte = "event: progresso\ndata: {}\n\n: keepalive\n\n"
    transporte = httpx.MockTransport(lambda pedido: httpx.Response(200, text=corte))
    cliente = httpx.Client(base_url="http://ponte", transport=transporte)

    with pytest.raises(ErroDoProvedor, match="sem result nem erro"):
        ask(Headless(TransportePonte(cliente), MODELOS), formato=TEXTO)


def test_the_client_ignores_the_proxy_of_the_environment(roteiro, subir, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    roteiro.passos({"linhas": [result(texto="ok")]})

    assert isinstance(list(subir().transporte()(PEDIDO))[-1], Resultado)


@pytest.mark.parametrize("endereco", ["0.0.0.0", ""])
def test_the_bridge_refuses_to_listen_on_every_interface(endereco, capsys):
    with pytest.raises(SystemExit) as saida:
        main(["--endereco", endereco, "--porta", "0", "--claude", sys.executable])

    assert saida.value.code == 2
    assert "ficaria exposta à rede" in capsys.readouterr().err


@pytest.mark.parametrize(
    "claude",
    [
        "C:/x/claude.cmd",
        "C:/x/CLAUDE.BAT",
        pytest.param(
            "C:/x/claude.cmd ",
            marks=pytest.mark.skipif(os.name != "nt", reason="só o Windows tira o espaço do fim"),
        ),
        pytest.param(
            "C:/x/claude.bat.",
            marks=pytest.mark.skipif(os.name != "nt", reason="só o Windows tira o ponto do fim"),
        ),
    ],
)
def test_the_bridge_refuses_a_batch_script_as_claude(claude, capsys):
    with pytest.raises(SystemExit):
        main(["--claude", claude])

    assert "não um script .cmd ou .bat" in capsys.readouterr().err


def test_the_bridge_starts_from_the_clone_and_shows_address_and_token(tmp_path):
    comando = [sys.executable, "-S", "-X", "utf8", ponte_claude.__file__, "--porta", "0"]
    processo = subprocess.Popen(
        [*comando, "--claude", sys.executable],
        stdout=subprocess.PIPE,
        cwd=tmp_path,
    )
    try:
        endereco = processo.stdout.readline().decode().removeprefix("Endereço: ").strip()
        token = processo.stdout.readline().decode().removeprefix("Token: ").strip()
        with ponte_client(endereco, token) as cliente:
            saude = cliente.get("/saude")
    finally:
        processo.kill()
        processo.wait()
        processo.stdout.close()

    assert endereco.startswith("http://127.0.0.1:")
    assert len(token) >= 32
    assert saude.json()["versao"].startswith("Python 3.")


@pytest.mark.skipif(os.name != "posix", reason="dono e modo só existem no POSIX")
@pytest.mark.parametrize("caso", ["grupo-escreve", "outros-escrevem", "link", "outro-dono"])
def test_a_root_another_user_could_write_is_refused(roteiro, monkeypatch, caso):
    roteiro.passos({"linhas": [result(texto="ok")]})
    raiz = roteiro.raiz
    if caso == "link":
        (roteiro.pasta / "alvo").mkdir(mode=0o700)
        raiz.symlink_to(roteiro.pasta / "alvo")
    else:
        raiz.mkdir(mode=0o700)
    if caso == "grupo-escreve":
        raiz.chmod(0o720)
    if caso == "outros-escrevem":
        raiz.chmod(0o702)
    if caso == "outro-dono":
        monkeypatch.setattr(ponte_claude.os, "geteuid", lambda: os.getuid() + 1)

    assert list(executar(CLAUDE, raiz, PEDIDO)) == [
        Erro(
            "a pasta da chamada não foi criada: PermissionError: "
            "outro usuário pode escrever na raiz das chamadas"
        )
    ]
    assert roteiro.chamadas() == []


@pytest.mark.skipif(os.name != "posix", reason="dono e modo só existem no POSIX")
def test_the_root_is_created_private(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})

    list(executar(CLAUDE, roteiro.raiz, PEDIDO))

    assert Path(roteiro.raiz).stat().st_mode & 0o777 == 0o700


def _icacls(*argumentos: str) -> subprocess.CompletedProcess:
    return subprocess.run(["icacls", *argumentos], capture_output=True, text=True)


def _sddl(caminho: Path) -> str:
    salvo = caminho.parent / f"{caminho.name}.acl"
    assert _icacls(str(caminho), "/save", str(salvo)).returncode == 0
    return salvo.read_bytes().decode("utf-16-le").splitlines()[1]


def _criar_com(raiz: Path, sddl: str) -> None:
    advapi32, kernel32 = ponte_claude._api_windows()
    descritor = ctypes.c_void_p()
    assert advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        sddl, 1, ctypes.byref(descritor), None
    )
    atributos = ponte_claude._AtributosDeSeguranca(
        ctypes.sizeof(ponte_claude._AtributosDeSeguranca), descritor.value, 0
    )
    assert kernel32.CreateDirectoryW(str(raiz), ctypes.byref(atributos))
    kernel32.LocalFree(descritor)


@pytest.mark.skipif(sys.platform != "win32", reason="ACL só existe no Windows")
@pytest.mark.parametrize(
    "caso",
    [
        "usuarios-leem",
        "usuarios-leem-no-segundo-ace",
        "herdada-do-pai",
        "sem-dacl",
        "juncao",
        "trocada-na-conferencia",
        "outro-dono",
        "outro-dono-sem-elevacao",
    ],
)
def test_a_root_another_windows_user_could_access_is_refused(roteiro, monkeypatch, caso):
    import _winapi

    roteiro.passos({"linhas": [result(texto="ok")]})
    raiz = Path(roteiro.raiz)
    if caso == "juncao":
        (roteiro.pasta / "alvo").mkdir()
        _winapi.CreateJunction(str(roteiro.pasta / "alvo"), str(raiz))
    elif caso == "herdada-do-pai":
        assert _icacls(str(roteiro.pasta), "/grant", "*S-1-5-32-545:(OI)(CI)(RX)").returncode == 0
        raiz.mkdir()
    elif caso == "sem-dacl":
        _criar_com(raiz, "D:NO_ACCESS_CONTROL")
    elif caso == "trocada-na-conferencia":
        raiz.mkdir()
        assert _icacls(str(raiz), "/grant", "*S-1-5-32-545:(R)").returncode == 0
        quem_acessa = ponte_claude._quem_acessa

        def tentar_trocar_e_conferir(conferida):
            with pytest.raises(PermissionError):
                raiz.rename(roteiro.pasta / "velha")
            return quem_acessa(conferida)

        monkeypatch.setattr(ponte_claude, "_quem_acessa", tentar_trocar_e_conferir)
    elif caso == "outro-dono-sem-elevacao":
        # O dono vai fixo: sem ele, a pasta nasce com o dono padrão do token, que num console
        # elevado pode ser BUILTIN\Administrators, um SID confiável.
        usuario, outro = ponte_claude._sid_do_usuario(), "S-1-5-21-1-2-3-1001"
        _criar_com(raiz, f"O:{usuario}D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{outro})")
        monkeypatch.setattr(ponte_claude, "_sid_do_usuario", lambda: outro)
    else:
        ponte_claude._preparar_raiz(raiz)
    if caso.startswith("usuarios-leem"):
        assert _icacls(str(raiz), "/grant", "*S-1-5-32-545:(R)").returncode == 0
    if caso == "usuarios-leem-no-segundo-ace":
        assert _icacls(str(raiz), "/grant", "*S-1-3-4:(R)").returncode == 0
        assert "D:PAI(A;;FR;;;OW)(A;;FR;;;BU)" in _sddl(raiz)
    if caso == "outro-dono" and _icacls(str(raiz), "/setowner", "*S-1-5-32-545").returncode:
        pytest.skip("trocar o dono pede um console elevado")

    assert list(executar(CLAUDE, raiz, PEDIDO)) == [
        Erro(
            "a pasta da chamada não foi criada: PermissionError: "
            "outro usuário pode acessar a raiz das chamadas"
        )
    ]
    assert roteiro.chamadas() == []


@pytest.mark.skipif(sys.platform != "win32", reason="ACL só existe no Windows")
def test_the_root_is_created_private_on_windows(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})
    usuario = ponte_claude._sid_do_usuario()

    eventos = list(executar(CLAUDE, roteiro.raiz, PEDIDO))
    sddl = _sddl(Path(roteiro.raiz))

    assert isinstance(eventos[-1], Resultado)
    assert sddl.split("D:", 1)[1] == f"P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{usuario})"


@pytest.mark.skipif(sys.platform != "win32", reason="ACL só existe no Windows")
def test_a_root_someone_can_still_move_is_refused(roteiro):
    roteiro.passos({"linhas": [result(texto="ok")]})
    raiz = Path(roteiro.raiz)
    ponte_claude._preparar_raiz(raiz)
    _, kernel32 = ponte_claude._api_windows()
    apagar, tudo, existente, pasta = 0x10000, 0x7, 3, 0x2000000
    handle = kernel32.CreateFileW(str(raiz), apagar, tudo, None, existente, pasta, None)
    assert handle != ponte_claude.HANDLE_INVALIDO
    try:
        eventos = list(executar(CLAUDE, raiz, PEDIDO))
    finally:
        kernel32.CloseHandle(handle)

    assert [type(evento) for evento in eventos] == [Erro]
    assert eventos[0].texto.startswith("a pasta da chamada não foi criada: PermissionError")
    assert roteiro.chamadas() == []


@pytest.mark.skipif(sys.platform != "win32", reason="ACL só existe no Windows")
def test_the_root_handle_is_closed_on_windows(roteiro, monkeypatch):
    abertas = []
    abrir = ponte_claude._abrir_sem_seguir
    monkeypatch.setattr(
        ponte_claude, "_abrir_sem_seguir", lambda raiz: abertas.append(abrir(raiz)) or abertas[-1]
    )

    ponte_claude._preparar_raiz(Path(roteiro.raiz))

    with pytest.raises(OSError):
        os.fstat(abertas[0])


def test_a_call_finished_for_the_client_no_longer_holds_the_slot(subir, monkeypatch):
    def lento_para_limpar(*args, **opcoes):
        yield Progresso({"tipo": "system"})
        yield Resultado({"type": "result"}, 0)
        time.sleep(0.3)

    monkeypatch.setattr(ponte_claude, "executar", lento_para_limpar)
    transporte = subir(limite=1).transporte()

    for _ in range(3):
        assert isinstance(ate_o_final(transporte(PEDIDO)), Resultado)


def test_a_child_that_outlives_the_claude_does_not_hold_the_result(roteiro, subir):
    roteiro.passos({"linhas": [INIT, result(texto="ok")], "filho": True, "dorme": 1, "codigo": 3})
    subida = subir()
    pulso = roteiro.pasta / "pulso"
    inicio = time.monotonic()

    eventos = list(subida.transporte()(PEDIDO))

    assert time.monotonic() - inicio < 5
    assert eventos[-1] == Resultado(result(texto="ok"), 3)
    assert subida.ponte.em_uso == 0
    if os.name == "posix":
        parado = pulso.read_text()
        time.sleep(0.5)
        assert pulso.read_text() == parado


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="lê o /proc do Linux")
@pytest.mark.parametrize("com_waitid", [True, False])
def test_the_group_is_never_signalled_after_the_claude_is_reaped(
    roteiro, subir, monkeypatch, com_waitid
):
    if not com_waitid:
        monkeypatch.delattr(ponte_claude.os, "waitid")
    roteiro.passos({"linhas": [INIT, result(texto="ok")]}, {"linhas": [INIT], "dorme": 20})
    sinais = []
    killpg = os.killpg

    def vigiado(grupo, sinal):
        sinais.append(Path(f"/proc/{grupo}").exists())
        killpg(grupo, sinal)

    monkeypatch.setattr(ponte_claude.os, "killpg", vigiado)
    subida = subir(prazo=0.5)

    assert isinstance(list(subida.transporte()(PEDIDO))[-1], Resultado)
    assert list(subida.transporte()(PEDIDO))[-1] == passou(0.5)
    assert sinais
    assert all(sinais)


def test_killing_a_process_that_already_ended_is_harmless():
    processo = subprocess.Popen([sys.executable, "-c", ""], start_new_session=os.name == "posix")
    if os.name == "posix":
        os.waitpid(processo.pid, 0)
    else:
        processo.wait()

    ponte_claude._matar(processo)


def test_closing_the_local_events_kills_the_children(roteiro):
    roteiro.passos({"linhas": [INIT], "dorme": 20, "filho": True})
    pulso = roteiro.pasta / "pulso"
    eventos = executar(CLAUDE, roteiro.raiz, PEDIDO)
    next(eventos)
    assert espera(pulso.exists)

    inicio = time.monotonic()
    eventos.close()

    assert time.monotonic() - inicio < 5
    parado = pulso.read_text()
    time.sleep(0.5)
    assert pulso.read_text() == parado


def test_shutting_down_kills_the_calls_and_accepts_no_more(roteiro, subir):
    roteiro.passos({"linhas": [INIT], "dorme": 20})
    subida = subir()
    eventos = subida.transporte()(PEDIDO)
    next(eventos)

    subida.ponte.encerrar()

    assert subida.ponte.em_uso == 0
    assert list(roteiro.raiz.iterdir()) == []
    assert list(subida.transporte()(PEDIDO)) == [Erro(LOTADA)]


def test_an_idle_connection_does_not_hold_the_shutdown(subir):
    subida = subir()
    ociosa = socket.create_connection(subida.servidor.server_address)
    time.sleep(0.3)

    inicio = time.monotonic()
    subida.parar()

    assert time.monotonic() - inicio < 5
    ociosa.close()


def test_the_keepalive_comes_before_the_client_gives_up(subir):
    subida = subir()

    assert subida.cliente().timeout.read >= 2 * subida.ponte.keepalive


def test_the_options_reach_the_bridge(monkeypatch, tmp_path):
    subidas = []

    class Servidor:
        url = "http://teste"

        def __init__(self, *argumentos):
            subidas.append(argumentos)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setattr(ponte_claude, "ServidorDaPonte", Servidor)
    monkeypatch.setattr(ponte_claude.signal, "signal", lambda *args: None)
    encerradas = []
    monkeypatch.setattr(Ponte, "encerrar", lambda ponte: encerradas.append(ponte))
    argumentos = ["--endereco", "10.0.0.1", "--porta", "9", "--claude", sys.executable]
    argumentos += ["--raiz", str(tmp_path), "--limite", "7", "--prazo", "3.5"]
    argumentos += ["--porta-mcp", "8766", "--porta-mcp", "8767"]

    main(argumentos)
    main(argumentos)

    endereco, porta, ponte = subidas[0]
    assert (endereco, porta) == ("10.0.0.1", 9)
    assert (ponte.claude, ponte.raiz) == ([os.path.abspath(sys.executable)], tmp_path)
    assert (ponte.limite, ponte.prazo, ponte.portas_mcp) == (7, 3.5, {8766, 8767})
    assert ponte.token != subidas[1][2].token
    assert encerradas == [ponte, subidas[1][2]]


def test_without_options_the_defaults_and_the_claude_of_the_path_apply(monkeypatch, tmp_path):
    subidas = []

    class Servidor:
        url = "http://teste"

        def __init__(self, *argumentos):
            subidas.append(argumentos)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    claude = tmp_path / ("claude.exe" if os.name == "nt" else "claude")
    claude.write_bytes(b"")
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("PROGRAMDATA", raising=False)
    monkeypatch.chdir(tmp_path.parent)
    monkeypatch.setattr(ponte_claude, "ServidorDaPonte", Servidor)
    monkeypatch.setattr(ponte_claude.signal, "signal", lambda *args: None)
    monkeypatch.setattr(Ponte, "encerrar", lambda ponte: None)

    main(["--raiz", str(tmp_path / "raiz")])

    endereco, porta, ponte = subidas[0]
    (achado,) = ponte.claude
    assert Path(achado).samefile(claude)
    assert (endereco, porta) == ("127.0.0.1", 8765)
    assert (ponte.limite, ponte.prazo, ponte.keepalive) == (4, 600.0, 15.0)
    assert ponte.portas_mcp == set()


def test_the_help_names_the_tools_port_of_the_platform(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])

    ajuda = " ".join(capsys.readouterr().out.split())
    assert "LLM_MCP_PORTA" not in ajuda
    assert "a porta das ferramentas do agente na plataforma, 8766 por padrão" in ajuda


def test_a_second_bridge_on_the_same_port_is_refused(subir):
    subida = subir()

    with pytest.raises(OSError):
        ServidorDaPonte("127.0.0.1", subida.servidor.server_address[1], subida.ponte)


def test_a_relative_root_works(roteiro, monkeypatch):
    monkeypatch.chdir(roteiro.pasta)
    roteiro.passos({"linhas": [result(texto="ok")]})

    list(executar(CLAUDE, Path("relativa"), PEDIDO))

    argv = roteiro.chamadas()[0]["argv"]
    assert Path(argv[argv.index("--system-prompt-file") + 1]).is_absolute()


@pytest.mark.parametrize(
    "argumentos",
    [
        ["--porta", "70000"],
        ["--claude", "nao-existe-claude"],
        ["--prazo", "nan"],
        ["--prazo", "0"],
        ["--limite", "0"],
        ["--porta-mcp", "0"],
        ["--porta-mcp", "65536"],
    ],
)
def test_a_bad_option_is_a_usage_error(argumentos, monkeypatch):
    monkeypatch.setattr(ponte_claude.signal, "signal", lambda *args: None)
    monkeypatch.setattr(ServidorDaPonte, "serve_forever", lambda self: pytest.fail("a ponte subiu"))

    with pytest.raises(SystemExit) as saida:
        main(["--claude", sys.executable, *argumentos])

    assert saida.value.code == 2


@pytest.mark.skipif(os.name != "posix", reason="o Windows não entrega SIGTERM ao processo")
@pytest.mark.parametrize("sinal", ["SIGTERM", "SIGHUP"])
def test_a_signal_ends_the_calls_and_cleans_the_folder(roteiro, sinal):
    roteiro.passos({"linhas": [INIT], "dorme": 20})
    claude = roteiro.pasta / "claude"
    claude.write_text(f'#!/bin/sh\nexec "{CLAUDE[0]}" "{CLAUDE[1]}" "$@"\n')
    claude.chmod(0o755)
    processo = subprocess.Popen(
        [sys.executable, "-X", "utf8", ponte_claude.__file__]
        + ["--porta", "0", "--claude", "./claude", "--raiz", "raiz"],
        stdout=subprocess.PIPE,
        cwd=roteiro.pasta,
    )
    try:
        endereco = processo.stdout.readline().decode().removeprefix("Endereço: ").strip()
        token = processo.stdout.readline().decode().removeprefix("Token: ").strip()
        with ponte_client(endereco, token) as cliente:
            eventos = TransportePonte(cliente)(PEDIDO)
            assert isinstance(next(eventos), Progresso)
            processo.send_signal(getattr(signal, sinal))
            processo.wait(10)
            eventos.close()
    finally:
        processo.kill()
        processo.wait()
        processo.stdout.close()

    assert list(roteiro.raiz.iterdir()) == []


@pytest.mark.skipif(os.name != "nt", reason="o Ctrl+Break só existe no Windows")
def test_ctrl_break_ends_the_calls_and_cleans_the_folder(roteiro):
    roteiro.passos({"linhas": [INIT], "dorme": 20})
    saida = roteiro.pasta / "ctrl_break.json"
    janela = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)

    subprocess.run(
        [sys.executable, "-X", "utf8", str(Path(__file__).with_name("ctrl_break.py"))]
        + [str(roteiro.pasta), str(saida)],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        startupinfo=janela,
        timeout=60,
        check=True,
    )

    assert json.loads(saida.read_text(encoding="utf-8")) == {"codigo": 0, "pastas": []}


@pytest.mark.skipif(os.name != "posix", reason="o SIGHUP só existe no POSIX")
def test_a_bridge_started_under_nohup_survives_the_hangup(tmp_path):
    processo = subprocess.Popen(
        [sys.executable, "-X", "utf8", ponte_claude.__file__, "--porta", "0"]
        + ["--claude", sys.executable, "--raiz", str(tmp_path / "raiz")],
        stdout=subprocess.PIPE,
        preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN),
    )
    try:
        processo.stdout.readline()
        processo.stdout.readline()
        processo.send_signal(signal.SIGHUP)
        time.sleep(0.5)
        assert processo.poll() is None
    finally:
        processo.kill()
        processo.wait()
        processo.stdout.close()


@pytest.mark.skipif(os.name != "posix", reason="o SIGCHLD só existe no POSIX")
def test_a_bridge_started_with_sigchld_ignored_still_answers(roteiro):
    roteiro.passos({"linhas": [INIT, result(texto="ok")], "codigo": 3})
    claude = roteiro.pasta / "claude"
    claude.write_text(f'#!/bin/sh\nexec "{CLAUDE[0]}" "{CLAUDE[1]}" "$@"\n')
    claude.chmod(0o755)
    processo = subprocess.Popen(
        [sys.executable, "-X", "utf8", ponte_claude.__file__, "--porta", "0"]
        + ["--claude", str(claude), "--raiz", str(roteiro.raiz)],
        stdout=subprocess.PIPE,
        preexec_fn=lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN),
    )
    try:
        endereco = processo.stdout.readline().decode().removeprefix("Endereço: ").strip()
        token = processo.stdout.readline().decode().removeprefix("Token: ").strip()
        with ponte_client(endereco, token) as cliente:
            eventos = list(TransportePonte(cliente)(PEDIDO))
    finally:
        processo.kill()
        processo.wait()
        processo.stdout.close()

    assert eventos[-1] == Resultado(result(texto="ok"), 3)
