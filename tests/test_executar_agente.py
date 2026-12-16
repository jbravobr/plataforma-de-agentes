import functools
import http.client
import json
import os
import socket
import threading
import time
import tracemalloc
from contextlib import closing, contextmanager
from contextvars import ContextVar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httpx
import pytest
from apoio import FakeClient
from provedor_fake import USAGE, ProvedorFake
from pydantic import BaseModel
from roteiro_claude import CLAUDE, MODELOS
from test_gateway_openai import provedor
from test_headless import INIT, result
from test_ponte import espera

from plataforma.modelo import passo as modulo_passo
from plataforma.modelo import ponte_claude
from plataforma.modelo.gateway import FORA_DO_FORMATO, GatewayAnthropic, anthropic_client
from plataforma.modelo.headless import ESPERA_DO_RESULT, Headless
from plataforma.modelo.medidor import cobrar, medir, registrar
from plataforma.modelo.passo import ACEITA, Passo, Retorno
from plataforma.modelo.ponte_claude import PedidoDeAgente, montar, sem_desvio
from plataforma.modelo.ponte_claude import executar as executar_claude
from plataforma.modelo.provedor import (
    Entregue,
    ErroDoProvedor,
    Ferramenta,
    LimiteEsgotado,
    Refused,
    SemEntrega,
)
from plataforma.modelo.servidor_mcp import SO_O_HOST, TEXTO_MAXIMO, Escuta, servir
from plataforma.modelo.tipos import OutputError, Usage

CONECTADO = {**INIT, "mcp_servers": [{"name": "passo", "status": "connected"}]}
LER = {"chama": "ler", "argumentos": {"card": "PSR-1"}}
ENTREGAR = {"chama": "entregar", "argumentos": {"resumo": "pronto"}}
FIM = result(texto="fim", stop="end_turn")
CUSTO = Usage(input_tokens=2002, output_tokens=159, cost_usd=0.0125)
ZERO = Usage(input_tokens=0, output_tokens=0)


class Ler(BaseModel):
    card: str


class Entregar(BaseModel):
    resumo: str


def entregar(entrada):
    if entrada.resumo == "sem base":
        raise OutputError("falta a base")
    return Entregue(entrada.resumo)


def ferramentas(ler=lambda entrada: f"card {entrada.card}", entregar=entregar):
    return [
        Ferramenta("ler", "Lê um card.", Ler, ler),
        Ferramenta("entregar", "Entrega o trabalho.", Entregar, entregar),
    ]


def executar(provedor, lista=None, limite=None, mensagem="Resuma o card."):
    return provedor.executar_agente(
        "Você resume.", mensagem, lista or ferramentas(), "avaliacao-padrao", "low", limite
    )


def porta_livre():
    with socket.create_server(("127.0.0.1", 0)) as servidor:
        return servidor.getsockname()[1]


@pytest.fixture
def headless(roteiro, subir):
    def pela_ponte(prazo=30.0, **opcoes):
        porta = porta_livre()
        transporte = subir(prazo=prazo, portas_mcp={porta}).transporte()
        return Headless(transporte, MODELOS, Escuta("127.0.0.1", porta), **opcoes)

    return pela_ponte


def test_a_tool_outside_the_step_or_a_bad_argument_goes_back_to_the_model():
    lidos = []
    passo = Passo(ferramentas(ler=lambda entrada: lidos.append(entrada) or "ok"))

    assert passo.chamar("apagar", {}) == Retorno("A ferramenta 'apagar' não existe.", True)
    for argumentos in ({}, {"card": 3}, "{", "[]"):
        texto, erro = passo.chamar("ler", argumentos)
        assert erro and texto.startswith("Recusado: ")
    assert lidos == []
    assert passo.chamar("ler", '{"card": "PSR-1"}') == Retorno("ok")


@pytest.mark.parametrize(
    ("argumentos", "frase"),
    [
        ({}, "Recusado: card: falta este campo."),
        ({"card": 3}, "Recusado: card: use texto."),
        ({"card": "PSR-1", "nota": "x"}, "Recusado: nota: este campo não existe; tire-o."),
        ("{", "Recusado: a entrada não é um JSON válido."),
        ("[]", "Recusado: a entrada precisa ser um objeto JSON."),
    ],
)
def test_a_bad_argument_goes_back_as_a_short_sentence_in_portuguese(argumentos, frase):
    class Estrita(BaseModel):
        model_config = {"extra": "forbid"}
        card: str

    passo = Passo([Ferramenta("ler", "Lê um card.", Estrita, lambda e: "ok")])

    assert passo.chamar("ler", argumentos) == Retorno(frase, True)


def test_a_refused_delivery_names_each_field_and_hides_the_pydantic_text():
    from plataforma.agente import entrada_da_entrega

    passo = Passo([Ferramenta("entregar_adr", "Entrega.", entrada_da_entrega("adr"), str)])
    adr = {
        "titulo": "Fila",
        "card": "psr 482",
        "contexto": "x",
        "direcionamentos": [],
        "decisoes": [],
        "suposicoes": [{"suposicao": " ", "critica": "x"}],
        "perguntas": [],
        "pendencias": [],
        "consequencias": ["x" * 1_001],
        "substitui": None,
    }

    texto, erro = passo.chamar("entregar_adr", adr)

    assert erro
    assert texto.startswith("Recusado: ")
    assert "card: não segue o formato " in texto
    assert "decisoes: use ao menos 1 item" in texto
    assert "suposicoes.0.suposicao: escreva o texto, ele não pode ficar vazio" in texto
    assert "consequencias.0: use até 1000 caracteres" in texto
    for cru in ("validation error", "errors.pydantic.dev", "type=", "input_value", "Value error"):
        assert cru not in texto


def test_a_refused_delivery_keeps_the_step_open_and_an_accepted_one_ends_it():
    fins = []
    passo = Passo(ferramentas(), fins.append)

    assert passo.chamar("entregar", {"resumo": "sem base"}) == Retorno(
        "Recusado: falta a base", True
    )
    assert passo.fim is None and fins == []
    assert passo.chamar("entregar", {"resumo": "a"}) == Retorno(ACEITA)
    assert passo.chamar("entregar", {"resumo": "b"}) == Retorno("O passo já terminou.", True)
    assert passo.chamar("ler", {"card": "x"}).erro
    assert fins == [Entregue("a")] and passo.encerrar() == Entregue("a")


def test_a_closed_step_runs_nothing():
    passo = Passo(ferramentas())

    assert passo.encerrar() is None
    assert passo.chamar("entregar", {"resumo": "a"}) == Retorno("O passo já terminou.", True)
    assert passo.fim is None


def test_the_handlers_run_one_at_a_time_and_the_end_waits_for_the_running_one():
    dentro, maximo = [], []

    def ler(entrada):
        dentro.append(entrada)
        maximo.append(len(dentro))
        time.sleep(0.1)
        dentro.pop()
        return "ok"

    passo = Passo(ferramentas(ler=ler))
    threads = [
        threading.Thread(target=passo.chamar, args=("ler", {"card": str(n)})) for n in range(3)
    ]
    for thread in threads:
        thread.start()
    assert espera(lambda: bool(dentro))
    passo.encerrar()

    assert dentro == []
    for thread in threads:
        thread.join()
    assert set(maximo) == {1}


def test_the_calls_waiting_for_their_turn_do_not_run_after_the_end():
    comecou, rodaram, fila = threading.Event(), [], []

    def ler(entrada):
        rodaram.append(entrada.card)
        comecou.set()
        time.sleep(0.5)
        return "ok"

    passo = Passo(ferramentas(ler=ler))
    threads = [
        threading.Thread(target=lambda: fila.append(passo.chamar("ler", {"card": "x"})))
        for _ in range(6)
    ]
    for thread in threads:
        thread.start()
    assert comecou.wait(5)

    passo.encerrar()
    for thread in threads:
        thread.join()

    assert rodaram == ["x"]
    assert fila.count(Retorno("ok")) == 1
    assert fila.count(Retorno("O passo já terminou.", True)) == 5


def test_a_handler_error_is_not_taken_for_a_bad_argument():
    def ler(entrada):
        Ler.model_validate({})

    passo = Passo(ferramentas(ler=ler))

    assert passo.chamar("ler", {"card": "x"}) == Retorno("O passo falhou.", True)


@pytest.fixture
def mcp():
    with servir(Passo(ferramentas()), SO_O_HOST) as servidor:
        cabecalho = {"Authorization": f"Bearer {servidor.token}"}
        with httpx.Client(headers=cabecalho, trust_env=False) as cliente:
            yield SimpleNamespace(
                url=servidor.url,
                token=servidor.token,
                cliente=cliente,
                rpc=lambda metodo, **params: cliente.post(
                    servidor.url,
                    json={"jsonrpc": "2.0", "id": 7, "method": metodo, "params": params},
                ).json(),
            )


def test_the_server_lists_the_tools_with_their_strict_schema(mcp):
    resposta = mcp.rpc("tools/list")

    assert (resposta["jsonrpc"], resposta["id"]) == ("2.0", 7)
    ler, _ = resposta["result"]["tools"]
    assert (ler["name"], ler["description"]) == ("ler", "Lê um card.")
    assert ler["inputSchema"]["required"] == ["card"]
    assert ler["inputSchema"]["additionalProperties"] is False


@pytest.mark.parametrize(
    ("pedida", "dada"),
    [("2025-06-18", "2025-06-18"), ("2025-11-25", "2025-11-25"), ("2099-01-01", "2025-11-25")],
)
def test_the_handshake_answers_a_version_the_server_speaks(mcp, pedida, dada):
    resultado = mcp.rpc("initialize", protocolVersion=pedida)["result"]

    assert resultado["protocolVersion"] == dada
    assert resultado["capabilities"] == {"tools": {}}
    assert mcp.rpc("ping")["result"] == {}


def test_a_tool_call_carries_text_and_error_flag(mcp):
    ok = mcp.rpc("tools/call", name="ler", arguments={"card": "ação"})["result"]
    ruim = mcp.rpc("tools/call", name="ler", arguments={})["result"]

    assert ok == {"content": [{"type": "text", "text": "card ação"}], "isError": False}
    assert ruim["isError"] is True


@pytest.mark.parametrize(("sobra", "erro"), [(0, False), (1, True)])
def test_a_text_the_claude_would_save_to_a_file_is_refused(sobra, erro):
    # O emoji conta dois, como no claude.
    texto = "😀" + "x" * (TEXTO_MAXIMO - 2 + sobra)
    with servir(Passo(ferramentas(ler=lambda entrada: texto)), SO_O_HOST) as servidor:
        corpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        cabecalho = {"Authorization": f"Bearer {servidor.token}"}
        with httpx.Client(headers=cabecalho, trust_env=False) as cliente:
            lista = cliente.post(servidor.url, json=corpo).json()["result"]["tools"]
            corpo["method"] = "tools/call"
            corpo["params"] = {"name": "ler", "arguments": {"card": "x"}}
            resultado = cliente.post(servidor.url, json=corpo).json()["result"]

    assert [f["_meta"] for f in lista] == [{"anthropic/maxResultSizeChars": 500_000}] * 2
    assert TEXTO_MAXIMO < 500_000
    assert resultado["isError"] is erro
    recebido = resultado["content"][0]["text"]
    assert recebido == texto if not erro else recebido.startswith("O resultado tem 400001 ")


def test_the_server_refuses_what_it_does_not_speak(mcp):
    assert mcp.rpc("server/discover")["error"]["code"] == -32601
    assert mcp.rpc("tools/call", name=3)["error"]["code"] == -32602
    assert mcp.cliente.get(mcp.url).status_code == 405
    assert mcp.cliente.post(mcp.url, content=b"{").status_code == 400
    assert mcp.cliente.post(mcp.url, content=b"[]").status_code == 400
    aviso = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    resposta = mcp.cliente.post(mcp.url, json=aviso)
    assert (resposta.status_code, resposta.content) == (202, b"")


@pytest.mark.parametrize(("tamanho", "status"), [(None, 411), ("x", 411), ("9" * 11, 413)])
def test_a_body_without_an_acceptable_size_is_refused(mcp, tamanho, status):
    conexao = http.client.HTTPConnection("127.0.0.1", httpx.URL(mcp.url).port, timeout=10)
    conexao.putrequest("POST", "/mcp")
    conexao.putheader("Authorization", f"Bearer {mcp.token}")
    if tamanho:
        conexao.putheader("Content-Length", tamanho)
    conexao.endheaders()

    assert conexao.getresponse().status == status
    conexao.close()


@pytest.mark.parametrize("cabecalho", [{}, {"Authorization": "Bearer errado"}])
@pytest.mark.parametrize("metodo", ["GET", "POST", "DELETE"])
def test_without_the_step_token_nothing_is_answered(mcp, metodo, cabecalho):
    resposta = httpx.request(metodo, mcp.url, headers=cabecalho, trust_env=False)

    assert (resposta.status_code, resposta.content) == (401, b"")


def test_each_step_has_its_own_token_and_the_server_dies_with_it(mcp):
    with servir(Passo(ferramentas()), SO_O_HOST) as outro:
        url = outro.url
        assert outro.token != mcp.token
        assert outro.server_address[0] == "127.0.0.1"
        assert httpx.get(url, trust_env=False).status_code == 401

    with pytest.raises(httpx.ConnectError):
        httpx.get(url, trust_env=False)


def test_a_busy_port_is_a_provider_error(mcp):
    porta = httpx.URL(mcp.url).port

    with (
        pytest.raises(ErroDoProvedor, match=f"não abriu em 127.0.0.1:{porta}"),
        servir(Passo([]), Escuta("127.0.0.1", porta)),
    ):
        pass


def test_the_claude_always_reaches_the_server_by_the_host_loopback():
    with servir(Passo([]), Escuta("0.0.0.0", 0)) as servidor:
        assert servidor.url == f"http://127.0.0.1:{servidor.server_address[1]}/mcp"


def test_the_model_calls_the_platform_tools_until_the_delivery(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, LER, ENTREGAR, FIM]})
    lidos = []

    def ler(entrada):
        lidos.append(entrada.card)
        return "conteúdo do card"

    with medir(None) as medidor:
        cobrar("avaliacao-padrao")
        desfecho, usage = executar(headless(), ferramentas(ler=ler))

    assert (desfecho, usage) == (Entregue("pronto"), CUSTO)
    assert medidor.gasto()["usage"] == CUSTO
    assert lidos == ["PSR-1"]
    assert roteiro.retornos() == [("conteúdo do card", False), (ACEITA, False)]


def test_the_command_carries_the_step_server_and_keeps_the_fixed_options(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM]})

    executar(headless(), limite=0.25)

    [chamada] = roteiro.chamadas()
    pasta = chamada["cwd"]
    mcp = json.loads(chamada["arquivos"].pop("mcp.json"))
    assert chamada["arquivos"] == {"sistema.txt": "Você resume."}
    assert chamada["stdin"] == "Resuma o card."
    argv = chamada["argv"]
    assert tuple(argv[: len(ponte_claude.FIXAS)]) == ponte_claude.FIXAS
    caminho = argv[argv.index("--mcp-config") + 1]
    assert caminho.startswith(pasta) and caminho.endswith("mcp.json")
    assert argv[argv.index("--allowedTools") + 1] == "mcp__passo"
    assert argv[argv.index("--max-budget-usd") + 1] == "0.25"
    assert argv[argv.index("--model") + 1] == "opus"
    assert argv[argv.index("--effort") + 1] == "low"
    assert "--json-schema" not in argv
    servidor = mcp["mcpServers"]["passo"]
    assert list(mcp["mcpServers"]) == ["passo"]
    assert servidor["timeout"] == 600_000
    token = servidor["headers"]["Authorization"].removeprefix("Bearer ")
    assert len(token) > 30 and token not in " ".join(argv)


def test_both_transports_run_the_same_agent_command_with_the_same_files(
    roteiro,
    subir,
):
    roteiro.passos({"linhas": [FIM]}, {"linhas": [FIM]})
    pedido = PedidoDeAgente("s", "m", "opus", "http://127.0.0.1:9/mcp", "t", "high", 0.5)

    local = list(executar_claude(CLAUDE, roteiro.raiz, pedido))
    pela_ponte = list(subir(portas_mcp={9}).transporte()(pedido))

    assert pela_ponte == local
    primeira, segunda = (
        json.loads(json.dumps(c).replace(json.dumps(c["cwd"])[1:-1], "PASTA"))
        for c in roteiro.chamadas()
    )
    do_worker, do_repasse = (json.loads(c["arquivos"].pop("mcp.json")) for c in (primeira, segunda))
    assert primeira == segunda
    assert do_worker["mcpServers"]["passo"].pop("url") == "http://127.0.0.1:9/mcp"
    assert do_repasse["mcpServers"]["passo"].pop("url") != "http://127.0.0.1:9/mcp"
    assert do_worker == do_repasse


def test_without_a_ceiling_the_call_has_no_budget(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM]})

    executar(headless())

    assert "--max-budget-usd" not in roteiro.chamadas()[0]["argv"]


@pytest.mark.parametrize("limite", [0, 0.0, -0.0025])
def test_without_room_in_the_ceiling_the_claude_does_not_run(roteiro, headless, limite):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM]})

    with pytest.raises(LimiteEsgotado):
        executar(headless(), limite=limite)

    assert roteiro.chamadas() == []


def test_the_budget_cut_before_the_delivery_is_a_budget_failure_with_its_cost(roteiro, headless):
    corte = result(is_error=True, subtype="error_max_budget_usd")
    roteiro.passos({"linhas": [CONECTADO, LER, corte], "codigo": 1})

    with medir(None) as medidor, pytest.raises(LimiteEsgotado, match="error_max_budget_usd"):
        cobrar("avaliacao-padrao")
        executar(headless(), limite=0.01)

    assert medidor.gasto()["usage"] == CUSTO


@pytest.mark.parametrize(
    ("final", "codigo"),
    [
        (result(is_error=True, subtype="error_max_budget_usd"), 1),
        (result(stop="refusal"), 0),
        (FIM, 3),
    ],
)
def test_the_accepted_delivery_wins_over_what_comes_after(roteiro, headless, final, codigo):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, final], "codigo": codigo})

    assert executar(headless()) == (Entregue("pronto"), CUSTO)


@pytest.mark.parametrize("linhas", [[], [{"type": "result", "subtype": "success"}]])
def test_a_delivery_without_a_readable_result_keeps_only_the_known_usage(roteiro, headless, linhas):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, *linhas], "codigo": 1})

    assert executar(headless()) == (Entregue("pronto"), ZERO)


def test_a_call_after_the_delivery_is_refused(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, LER, ENTREGAR, FIM]})
    lidos = []

    desfecho, _ = executar(headless(), ferramentas(ler=lambda entrada: lidos.append(1) or "x"))

    assert desfecho == Entregue("pronto")
    assert roteiro.retornos()[1:] == [("O passo já terminou.", True)] * 2
    assert lidos == []


def test_a_claude_that_hangs_after_the_delivery_is_killed_after_the_wait(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR], "dorme": 60, "filho": True})
    pulso = roteiro.pasta / "pulso"
    inicio = time.monotonic()

    desfecho = executar(headless(espera_do_result=1.0))

    assert 1.0 <= time.monotonic() - inicio < 12
    assert desfecho == (Entregue("pronto"), ZERO)
    assert espera(lambda: list(roteiro.raiz.iterdir()) == [])
    if pulso.exists():
        parado = pulso.read_text()
        time.sleep(0.5)
        assert pulso.read_text() == parado


def test_a_result_that_comes_inside_the_wait_brings_the_cost(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, CONECTADO, FIM], "intervalo": 0.3})

    assert executar(headless(espera_do_result=20.0))[1] == CUSTO
    assert ESPERA_DO_RESULT == 30.0


def test_a_handler_failure_kills_the_claude_and_reaches_the_caller(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, LER], "dorme": 60})
    falha = RuntimeError("o Jira caiu")

    def ler(entrada):
        raise falha

    inicio = time.monotonic()
    with pytest.raises(RuntimeError) as erro:
        executar(headless(), ferramentas(ler=ler))

    assert erro.value is falha
    assert time.monotonic() - inicio < 15
    assert espera(lambda: list(roteiro.raiz.iterdir()) == [])


@pytest.mark.parametrize("servidores", [[], [{"name": "passo", "status": "failed"}]])
def test_a_claude_without_the_step_server_is_a_provider_error(roteiro, headless, servidores):
    roteiro.passos({"linhas": [{**INIT, "mcp_servers": servidores}, FIM]})

    with pytest.raises(ErroDoProvedor, match="não conectou ao servidor MCP do passo"):
        executar(headless())


def test_a_server_still_connecting_at_the_init_is_not_an_error(roteiro, headless):
    init = {**INIT, "mcp_servers": [{"name": "passo", "status": "pending"}]}
    roteiro.passos({"linhas": [init, ENTREGAR, FIM]})

    assert executar(headless())[0] == Entregue("pronto")


def test_the_end_without_a_delivery_gives_the_text_back(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, LER, FIM]})

    assert executar(headless()) == (SemEntrega("fim"), CUSTO)


def test_a_refusal_is_a_refusal_in_the_agent_too(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, result(stop="refusal")]})

    desfecho, usage = executar(headless())

    assert isinstance(desfecho, Refused)
    assert usage == CUSTO


def test_an_exit_without_result_before_the_delivery_is_an_error(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, LER], "stderr": "caiu", "codigo": 1})

    with (
        medir(USAGE) as medidor,
        pytest.raises(ErroDoProvedor, match="código 1 sem result; .* no stderr: caiu"),
    ):
        cobrar("avaliacao-padrao")
        executar(headless())

    assert medidor.gasto()["usage"] == USAGE


def test_the_deadline_of_the_call_ends_the_step(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, LER], "dorme": 60})

    with pytest.raises(ErroDoProvedor, match="passou do prazo de 2 s"):
        executar(headless(prazo=2.0))


def test_a_message_like_a_command_is_wrapped_in_the_agent_too(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM]})

    executar(headless(), mensagem="/context")

    assert roteiro.chamadas()[0]["stdin"] == "Mensagem:\n/context"


def test_a_handler_sees_the_context_of_the_caller_and_bills_the_same_meter(roteiro, headless):
    quem = ContextVar("quem", default="ninguém")
    roteiro.passos({"linhas": [CONECTADO, LER, ENTREGAR, FIM]})

    def ler(entrada):
        registrar("avaliacao-padrao", USAGE)
        return quem.get()

    quem.set("o run 7")
    with medir(None) as medidor:
        cobrar("avaliacao-padrao")
        executar(headless(), ferramentas(ler=ler))

    assert roteiro.retornos()[0] == ("o run 7", False)
    assert medidor.gasto()["usage"] == USAGE + CUSTO


def test_the_step_leaves_no_thread_behind(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM]})
    provedor = headless()
    antes = set(threading.enumerate())

    executar(provedor)

    assert espera(lambda: set(threading.enumerate()) <= antes, 5)


AGENTE = {
    "sistema": "s",
    "mensagem": "m",
    "modelo": "opus",
    "mcp_url": "http://127.0.0.1:8766/mcp",
    "mcp_token": "abc_-1",
}


@pytest.mark.parametrize(
    "troca",
    [
        {"mcp_url": None},
        {"mcp_token": ""},
        {"mcp_token": "a\r\nX: b"},
        {"mcp_url": "http://10.0.0.1:80/mcp"},
        {"mcp_url": "http://127.0.0.1:80@evil.com/mcp"},
        {"mcp_url": "http://127.0.0.1.evil.com:80/mcp"},
        {"mcp_url": "https://127.0.0.1:80/mcp"},
        {"mcp_url": "http://127.0.0.1:80/mcp\n"},
        {"mcp_url": "http://localhost:80/mcp"},
        {"limite": 0},
        {"limite": -1},
        {"limite": True},
        {"limite": "1"},
        {"limite": float("inf")},
        {"limite": float("nan")},
        {"json_schema": {}},
        {"allowedTools": "Bash"},
        {"modelo": "--dangerously-skip-permissions"},
        {"effort": "--mcp-config"},
    ],
)
def test_the_bridge_refuses_an_agent_request_outside_the_list(
    roteiro,
    subir,
    troca,
):
    roteiro.passos({"linhas": [FIM]})
    corpo = json.dumps({**AGENTE, **troca})

    resposta = subir(portas_mcp={80, 8766}).cliente().post("/executar_agente", content=corpo)

    assert resposta.status_code == 400
    assert roteiro.chamadas() == []


def test_the_bridge_accepts_the_agent_request_and_each_path_has_its_fields(
    roteiro,
    subir,
):
    roteiro.passos({"linhas": [FIM]})
    cliente = subir(portas_mcp={8766}).cliente()

    assert cliente.post("/executar_agente", json={**AGENTE, "limite": 1}).status_code == 200
    assert cliente.post("/responder_json", json=AGENTE).status_code == 400


@pytest.mark.parametrize("portas", [set(), {8765, 8767}])
def test_the_bridge_refuses_a_step_server_on_a_port_the_operator_did_not_give(
    roteiro,
    subir,
    portas,
):
    roteiro.passos({"linhas": [FIM]})
    cliente = subir(portas_mcp=portas).cliente()

    resposta = cliente.post("/executar_agente", json=AGENTE)

    assert resposta.status_code == 400
    assert resposta.json()["erro"] == (
        "a ponte não aceita o servidor MCP na porta 8766; suba a ponte com --porta-mcp 8766"
    )
    assert roteiro.chamadas() == []
    corpo = {"sistema": "s", "mensagem": "m", "modelo": "opus"}
    assert cliente.post("/responder_json", json=corpo).status_code == 200


def test_a_step_on_a_port_outside_the_bridge_says_what_to_fix(roteiro, subir):
    roteiro.passos({"linhas": [FIM]})

    with pytest.raises(ErroDoProvedor, match="--porta-mcp"):
        executar(Headless(subir().transporte(), MODELOS))
    assert roteiro.chamadas() == []


@contextmanager
def servidor_http(responder):
    recebidos = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            corpo = self.rfile.read(int(self.headers["Content-Length"]))
            recebidos.append((self.path, dict(self.headers), corpo))
            responder(self)

        do_GET = do_DELETE = lambda self: recebidos.append(self.path)

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=servidor.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield servidor.server_address[1], recebidos
    finally:
        servidor.shutdown()
        servidor.server_close()


def responde(status, corpo=b"", **cabecalhos):
    def responder(pedido):
        pedido.send_response(status)
        for nome, valor in cabecalhos.items():
            pedido.send_header(nome.replace("_", "-"), valor)
        pedido.send_header("Content-Length", str(len(corpo)))
        pedido.end_headers()
        pedido.wfile.write(corpo)

    return responder


def pedido_para(porta):
    return PedidoDeAgente("s", "m", "opus", f"http://127.0.0.1:{porta}/mcp", "t")


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_of_the_step_server_does_not_reach_another_host_server(status):
    with servidor_http(responde(200, b"segredo")) as (vitima, da_vitima):
        desvio = responde(status, Location=f"http://127.0.0.1:{vitima}/outro")
        with servidor_http(desvio) as (permitida, _), sem_desvio(pedido_para(permitida)) as pedido:
            resposta = httpx.post(pedido.mcp_url, json={}, trust_env=False, follow_redirects=True)

    assert (resposta.status_code, resposta.content, da_vitima) == (502, b"", [])
    assert "Location" not in resposta.headers


def test_the_relay_passes_only_the_mcp_post_and_drops_the_other_headers():
    resposta_do_worker = responde(
        401, b"{}", WWW_Authenticate='Bearer resource_metadata="http://127.0.0.1:1/x"'
    )
    with (
        servidor_http(resposta_do_worker) as (porta, recebidos),
        sem_desvio(pedido_para(porta)) as pedido,
        httpx.Client(trust_env=False) as cliente,
    ):
        origem = pedido.mcp_url.removesuffix("/mcp")
        assert cliente.get(f"{origem}/.well-known/oauth-protected-resource").status_code == 405
        assert cliente.delete(pedido.mcp_url).status_code == 405
        assert cliente.post(f"{origem}/outro", json={}).status_code == 404
        assert recebidos == []
        resposta = cliente.post(
            pedido.mcp_url, content=b"[1]", headers={"Authorization": "Bearer t"}
        )

    assert (resposta.status_code, resposta.content) == (401, b"{}")
    assert "WWW-Authenticate" not in resposta.headers
    ((caminho, cabecalhos, corpo),) = recebidos
    assert (caminho, cabecalhos["Authorization"], corpo) == ("/mcp", "Bearer t", b"[1]")


@pytest.mark.parametrize(
    ("metodo", "caminho", "status"),
    [
        (b"POST", b"/outro", b"404"),
        *((m, b"/mcp", b"405") for m in (b"GET", b"DELETE", b"PUT", b"PATCH", b"OPTIONS", b"HEAD")),
    ],
)
def test_the_relay_answers_a_refused_request_whose_body_comes_late(metodo, caminho, status):
    with (
        servidor_http(responde(200)) as (porta, recebidos),
        sem_desvio(pedido_para(porta)) as pedido,
    ):
        destino = httpx.URL(pedido.mcp_url)
        with socket.create_connection((destino.host, destino.port), timeout=5) as conexao:
            conexao.sendall(metodo + b" " + caminho + b" HTTP/1.1\r\nContent-Length: 2\r\n\r\n")
            time.sleep(0.3)
            conexao.sendall(b"{}")
            resposta = conexao.recv(65536)

    assert resposta.split(b" ")[1] == status
    assert recebidos == []


def test_the_relay_drains_a_refused_body_in_blocks_without_holding_it():
    bloco = b"m" * 65536
    blocos = 150
    with (
        servidor_http(responde(200)) as (porta, recebidos),
        sem_desvio(pedido_para(porta)) as pedido,
    ):
        destino = httpx.URL(pedido.mcp_url)
        with socket.create_connection((destino.host, destino.port), timeout=10) as conexao:
            tracemalloc.start()
            try:
                cabecalho = f"GET /mcp HTTP/1.1\r\nContent-Length: {len(bloco) * blocos}\r\n\r\n"
                conexao.sendall(cabecalho.encode("ascii"))
                for _ in range(blocos):
                    conexao.sendall(bloco)
                resposta = conexao.recv(65536)
                _, pico = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()

    assert resposta.split(b" ")[1] == b"405"
    assert recebidos == []
    assert pico < 2_000_000


def test_the_relay_answers_502_without_the_step_server_and_ends_with_the_call():
    antes = set(threading.enumerate())
    with sem_desvio(pedido_para(porta_livre())) as pedido:
        assert httpx.post(pedido.mcp_url, json={}, trust_env=False).status_code == 502

    with pytest.raises(httpx.ConnectError):
        httpx.post(pedido.mcp_url, json={}, trust_env=False)
    assert espera(lambda: set(threading.enumerate()) <= antes, 5)


@pytest.mark.skipif(
    os.name != "nt", reason="o SO_REUSEADDR do Windows deixa outro socket tomar a porta"
)
def test_no_other_socket_takes_the_relay_port():
    with sem_desvio(pedido_para(porta_livre())) as pedido, socket.socket() as intruso:
        intruso.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            intruso.bind(("127.0.0.1", httpx.URL(pedido.mcp_url).port))


def test_the_relay_refuses_a_body_without_length_or_too_big():
    with (
        servidor_http(responde(200)) as (porta, recebidos),
        sem_desvio(pedido_para(porta)) as pedido,
    ):
        destino = httpx.URL(pedido.mcp_url)
        for tamanho, status in ((None, 411), ("x", 411), ("99999999", 413)):
            with closing(http.client.HTTPConnection(destino.host, destino.port)) as conexao:
                conexao.putrequest("POST", "/mcp")
                if tamanho:
                    conexao.putheader("Content-Length", tamanho)
                conexao.endheaders()
                assert conexao.getresponse().status == status
    assert recebidos == []


def test_the_ceiling_reaches_the_command_as_a_plain_number(tmp_path):
    pedido = PedidoDeAgente("s", "m", "opus", "http://127.0.0.1:1/mcp", "t", None, 0.1 + 0.2)

    argv = montar(["claude"], tmp_path, pedido).argv

    assert float(argv[argv.index("--max-budget-usd") + 1]) == 0.1 + 0.2


MAPA = {"avaliacao-padrao": "avaliacao-padrao"}


class Anthropico:
    uso = Usage(input_tokens=100, output_tokens=20)

    def __init__(self, *turnos, stop="end_turn"):
        self.cliente = FakeClient(*(self._resposta(t, stop) for t in turnos))
        self.provedor = GatewayAnthropic(self.cliente, MAPA, max_tokens=1000)

    def _resposta(self, turno, stop):
        if isinstance(turno, str):
            blocos = [SimpleNamespace(type="text", text=turno)]
        else:
            blocos = [SimpleNamespace(type="thinking", thinking="")] + [
                SimpleNamespace(type="tool_use", id=f"t{n}", name=nome, input=argumentos)
                for n, (nome, argumentos) in enumerate(turno)
            ]
        usage = SimpleNamespace(input_tokens=100, output_tokens=20)
        return SimpleNamespace(stop_reason=stop, content=blocos, usage=usage)

    @property
    def pedidos(self):
        return self.cliente.calls


class OpenAI:
    uso = Usage(input_tokens=100, output_tokens=20)

    def __init__(self, gateway, *turnos, stop="stop"):
        self.gateway = gateway
        for turno in turnos:
            gateway.reply(body=self._resposta(turno, stop))
        self.provedor = provedor(gateway, MAPA)

    def _resposta(self, turno, stop):
        message = {"role": "assistant", "content": turno if isinstance(turno, str) else None}
        if not isinstance(turno, str):
            message["tool_calls"] = [
                {
                    "id": f"t{n}",
                    "type": "function",
                    "function": {"name": nome, "arguments": json.dumps(argumentos)},
                }
                for n, (nome, argumentos) in enumerate(turno)
            ]
        usage = {"prompt_tokens": 100, "completion_tokens": 20}
        return {"choices": [{"message": message, "finish_reason": stop}], "usage": usage}

    @property
    def pedidos(self):
        return [pedido["body"] for pedido in self.gateway.requests]


class Falso:
    uso = USAGE

    def __init__(self, *turnos, stop=None):
        self.provedor = ProvedorFake(*([Refused()] if stop else turnos))

    @property
    def pedidos(self):
        return self.provedor.calls


@pytest.fixture(params=["anthropic", "openai", "fake"])
def laco(request):
    if request.param == "openai":
        gateway = request.getfixturevalue("fake")
        return functools.partial(OpenAI, gateway)
    return {"anthropic": Anthropico, "fake": Falso}[request.param]


L = ("ler", {"card": "PSR-1"})
E = ("entregar", {"resumo": "pronto"})


def test_the_loop_runs_the_tools_and_sums_the_usage_of_the_turns(laco):
    modelo = laco([L, ("ler", {"card": "PSR-2"})], [("entregar", {"resumo": "sem base"})], [E])
    lidos = []

    with medir(None) as medidor:
        cobrar("avaliacao-padrao")
        desfecho, usage = executar(
            modelo.provedor, ferramentas(ler=lambda entrada: lidos.append(entrada.card) or "ok")
        )

    assert (desfecho, lidos) == (Entregue("pronto"), ["PSR-1", "PSR-2"])
    assert usage == modelo.uso + modelo.uso + modelo.uso == medidor.gasto()["usage"]
    assert len(modelo.pedidos) == 3


def test_a_call_after_the_delivery_in_the_same_turn_does_not_run(laco):
    lidos = []

    desfecho, _ = executar(
        laco([E, L]).provedor, ferramentas(ler=lambda entrada: lidos.append(1) or "ok")
    )

    assert (desfecho, lidos) == (Entregue("pronto"), [])


def test_the_loop_ends_without_a_delivery_when_the_model_stops_calling(laco):
    modelo = laco([L], "acabei")

    assert executar(modelo.provedor) == (SemEntrega("acabei"), modelo.uso + modelo.uso)


def test_the_loop_stops_at_a_handler_failure_with_the_usage_on_the_meter(laco):
    modelo = laco([L])

    def ler(entrada):
        raise RuntimeError("o Jira caiu")

    with medir(None) as medidor, pytest.raises(RuntimeError, match="o Jira caiu"):
        cobrar("avaliacao-padrao")
        executar(modelo.provedor, ferramentas(ler=ler))

    assert medidor.gasto()["usage"] == modelo.uso


def test_without_room_in_the_ceiling_the_loop_does_not_start(laco):
    modelo = laco([E])

    with pytest.raises(LimiteEsgotado):
        executar(modelo.provedor, limite=0)

    assert modelo.pedidos == []


def test_the_loop_has_a_deadline(laco, monkeypatch):
    monkeypatch.setattr(modulo_passo, "PRAZO", 0.3)
    modelo = laco([L], [L])

    with medir(None) as medidor, pytest.raises(ErroDoProvedor, match="não terminou em 0.3 s"):
        cobrar("avaliacao-padrao")
        executar(modelo.provedor, ferramentas(ler=lambda entrada: time.sleep(0.4) or "ok"))

    assert medidor.gasto()["usage"] == modelo.uso


@pytest.mark.parametrize("formato", ["anthropic", "openai", "fake"])
def test_a_refusal_ends_the_loop(formato, request):
    if formato == "openai":
        modelo = OpenAI(request.getfixturevalue("fake"), "não", stop="content_filter")
    else:
        modelo = {"anthropic": Anthropico, "fake": Falso}[formato]("não", stop="refusal")

    desfecho, usage = executar(modelo.provedor)

    assert isinstance(desfecho, Refused)
    assert usage == modelo.uso


def test_the_anthropic_turns_keep_the_content_and_answer_every_call():
    modelo = Anthropico([L, ("ler", {})], [E])

    executar(modelo.provedor)

    primeiro, segundo = modelo.pedidos
    assert primeiro["system"] == "Você resume."
    assert primeiro["output_config"] == {"effort": "low"}
    assert [t["name"] for t in primeiro["tools"]] == ["ler", "entregar"]
    assert primeiro["tools"][0]["input_schema"]["required"] == ["card"]
    pergunta, resposta, resultados = segundo["messages"]
    assert pergunta == {"role": "user", "content": "Resuma o card."}
    assert [b.type for b in resposta["content"]] == ["thinking", "tool_use", "tool_use"]
    assert resultados["role"] == "user"
    ok, ruim = resultados["content"]
    assert ok == {
        "type": "tool_result",
        "tool_use_id": "t0",
        "content": "card PSR-1",
        "is_error": False,
    }
    assert (ruim["tool_use_id"], ruim["is_error"]) == ("t1", True)


FORA_DO_CONTRATO = [
    pytest.param({"raw": b"<html>login</html>"}, id="html"),
    pytest.param({"body": {}}, id="json-vazio"),
    pytest.param(
        {
            "body": {
                "type": "message",
                "role": "assistant",
                "stop_reason": "tool_use",
                "content": [{"type": "tool_use"}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        },
        id="tool-use-sem-campos",
    ),
]


@pytest.mark.parametrize("resposta_200", FORA_DO_CONTRATO)
def test_an_anthropic_gateway_answering_outside_the_contract_is_a_provider_error(
    fake, resposta_200
):
    fake.reply(**resposta_200)
    cliente = anthropic_client(fake.url, "chave").with_options(max_retries=0)

    with pytest.raises(ErroDoProvedor, match=FORA_DO_FORMATO):
        executar(GatewayAnthropic(cliente, MAPA, max_tokens=1000))

    assert len(fake.requests) == 1


@pytest.mark.parametrize("formato", ["anthropic", "openai"])
def test_without_tools_the_gateways_send_no_tool_list(formato, request):
    if formato == "openai":
        modelo = OpenAI(request.getfixturevalue("fake"), "pronto")
    else:
        modelo = Anthropico("pronto")

    desfecho, _ = modelo.provedor.executar_agente(
        "Você conversa.", "Oi.", [], "avaliacao-padrao", None, None
    )

    assert desfecho == SemEntrega("pronto")
    assert "tools" not in modelo.pedidos[0]


def test_the_openai_turns_resend_the_calls_and_answer_each_one(fake):
    modelo = OpenAI(fake, [L, ("ler", {})], [E])

    executar(modelo.provedor)

    primeiro, segundo = modelo.pedidos
    assert primeiro["reasoning_effort"] == "low"
    assert "response_format" not in primeiro
    ler = primeiro["tools"][0]
    assert (ler["type"], ler["function"]["name"]) == ("function", "ler")
    assert ler["function"]["strict"] is True
    assert ler["function"]["parameters"]["required"] == ["card"]
    sistema, pergunta, resposta, ok, ruim = segundo["messages"]
    assert (sistema["role"], pergunta["content"]) == ("system", "Resuma o card.")
    assert resposta["role"] == "assistant"
    assert [c["id"] for c in resposta["tool_calls"]] == ["t0", "t1"]
    assert json.loads(resposta["tool_calls"][0]["function"]["arguments"]) == {"card": "PSR-1"}
    assert ok == {"role": "tool", "tool_call_id": "t0", "content": "card PSR-1"}
    assert ruim["tool_call_id"] == "t1" and ruim["content"].startswith("Recusado: ")


def test_the_wait_for_the_running_handler_survives_a_dead_claude(roteiro, headless):
    roteiro.passos({"linhas": [CONECTADO, LER], "dorme": 60})
    estado = []

    def ler(entrada):
        estado.append("começou")
        time.sleep(5)
        estado.append("acabou")
        return "tarde"

    with pytest.raises(ErroDoProvedor, match="passou do prazo"):
        executar(headless(prazo=4.0), ferramentas(ler=ler))

    assert estado == ["começou", "acabou"]
