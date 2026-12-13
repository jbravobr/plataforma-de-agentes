"""Quando o claude trava ou falha, a ponte e o transporte local registram o que aconteceu, e o
erro que chega ao worker diz que o custo da chamada não foi informado por isso."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from builders import sqlite_engine, user_id
from roteiro_claude import CLAUDE, MODELOS
from test_executar_agente import (
    CONECTADO,
    CUSTO,
    ENTREGAR,
    FIM,
    ZERO,
    executar,
    porta_livre,
)
from test_headless import ask, result
from test_ponte import PEDIDO, espera, subir  # noqa: F401

from plataforma.modelo.headless import Headless
from plataforma.modelo.medidor import cobrar
from plataforma.modelo.ponte_claude import Cancelamento, Erro, Resultado
from plataforma.modelo.ponte_claude import executar as executar_na_ponte
from plataforma.modelo.provedor import TEXTO, Entregue, ErroDoProvedor
from plataforma.modelo.servidor_mcp import Escuta
from plataforma.modelo.transporte_local import TransporteLocal
from plataforma.runs.queue import RunQueue
from plataforma.runs.types import AgentRunInput
from plataforma.runs.worker import Worker

PRAZO = 1.0
SEM_CUSTO = "por isso o custo da chamada não foi informado"
TRAVOU_DEPOIS = "o claude travou depois do result e foi encerrado"
PASSOU = "o claude travou: passou do prazo de 1 s e foi encerrado"
SAIU = "o claude falhou: saiu com código 1 sem result"

TRAVA_DEPOIS_DO_RESULT = {"linhas": [CONECTADO, result(texto="ok")], "dorme": 20}
TRAVA_SEM_RESULT = {"linhas": [CONECTADO], "dorme": 20}
SAI_SEM_RESULT = {"linhas": [CONECTADO], "stderr": "caiu", "codigo": 1}

CASOS = [
    pytest.param(TRAVA_DEPOIS_DO_RESULT, TRAVOU_DEPOIS, "sim", id="travou-depois-do-result"),
    pytest.param(TRAVA_SEM_RESULT, PASSOU, "não", id="passou-do-prazo"),
    pytest.param(SAI_SEM_RESULT, SAIU, "não", id="saiu-sem-result"),
]
FALHAS = [
    pytest.param(TRAVA_SEM_RESULT, f"{PASSOU}; {SEM_CUSTO}", "", id="passou-do-prazo"),
    pytest.param(
        SAI_SEM_RESULT, f"{SAIU}; {SEM_CUSTO}", ". O claude escreveu no stderr: caiu", id="saiu"
    ),
]


@pytest.fixture(params=["local", "ponte"])
def provedor(request, roteiro):
    if request.param == "local":
        return lambda **opcoes: Headless(
            TransporteLocal(CLAUDE, roteiro.raiz, PRAZO), MODELOS, {}, **opcoes
        )
    subida = request.getfixturevalue("subir")

    def pela_ponte(**opcoes):
        porta = porta_livre()
        transporte = subida(prazo=PRAZO, portas_mcp={porta}).transporte()
        return Headless(transporte, MODELOS, {}, Escuta("127.0.0.1", porta), **opcoes)

    return pela_ponte


def linha_da_ponte(capsys, texto):
    """A linha que a ponte escreve no stderr dela, com a hora na frente."""
    padrao = re.compile(rf"\[\d\d/\w{{3}}/\d{{4}} \d\d:\d\d:\d\d\] {re.escape(texto)}$", re.M)
    lido = []

    def achou():
        lido.append(capsys.readouterr().err)
        return padrao.search("".join(lido)) is not None

    return espera(achou, 10)


def avisos(caplog, mensagem):
    return [r.cause for r in caplog.records if r.getMessage() == mensagem]


@pytest.mark.parametrize(("passo", "frase", "lido"), CASOS)
def test_the_bridge_logs_how_the_claude_ended(
    roteiro, subir, capsys, passo, frase, lido  # noqa: F811
):
    roteiro.passos(passo)

    list(subir(prazo=PRAZO).transporte()(PEDIDO))

    assert linha_da_ponte(capsys, f"responder_json: {frase}; result lido: {lido}")


@pytest.mark.parametrize(("passo", "frase", "lido"), CASOS)
def test_the_local_transport_logs_how_the_claude_ended(roteiro, caplog, passo, frase, lido):
    roteiro.passos(passo)
    caplog.set_level("WARNING")

    list(TransporteLocal(CLAUDE, roteiro.raiz, PRAZO)(PEDIDO))

    assert avisos(caplog, "o claude terminou fora do normal") == [
        f"responder_json: {frase}; result lido: {lido}"
    ]


@pytest.mark.parametrize("modo", ["responder_json", "executar_agente"])
@pytest.mark.parametrize(("passo", "motivo", "stderr"), FALHAS)
def test_the_failed_run_says_the_claude_hung_or_failed_and_gave_no_cost(
    roteiro, provedor, tmp_path, caplog, modo, passo, motivo, stderr
):
    roteiro.passos(passo)
    headless = provedor()
    engine = sqlite_engine(tmp_path / "fila.sqlite")
    fila = RunQueue(
        engine, clock=lambda: datetime.now(UTC), lease=timedelta(seconds=30), max_attempts=1
    )
    job = AgentRunInput(agent_id="solution_architect", issue_key="PSR-1")
    run, _ = fila.enqueue(user_id(engine, "ana"), job, None)

    def handler(claim):
        cobrar("avaliacao-padrao")
        ask(headless, formato=TEXTO) if modo == "responder_json" else executar(headless)

    caplog.set_level("WARNING")
    Worker(fila, {"agent_run": handler}, heartbeat_every=60).run_once()

    falha = fila.events(run.id)[-1]
    assert (falha.kind, falha.detail.get("reason")) == ("failed", motivo)
    assert avisos(caplog, "execução falhou") == [motivo + stderr]
    engine.dispose()


@pytest.mark.parametrize(("passo", "motivo", "stderr"), FALHAS)
def test_the_error_from_the_provider_says_the_cost_was_not_reported(
    roteiro, provedor, passo, motivo, stderr
):
    roteiro.passos(passo)

    with pytest.raises(ErroDoProvedor) as erro:
        ask(provedor(), formato=TEXTO)

    assert str(erro.value) == motivo + stderr


@pytest.mark.parametrize(
    ("depois", "motivo"),
    [
        pytest.param({"dorme": 20}, f"{PASSOU}; {SEM_CUSTO}", id="travou"),
        pytest.param(
            {"stderr": "caiu", "codigo": 1},
            f"{SAIU}; {SEM_CUSTO}. O claude escreveu no stderr: caiu",
            id="saiu",
        ),
    ],
)
def test_a_delivery_without_the_cost_is_logged_by_the_worker(
    roteiro, provedor, caplog, depois, motivo
):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR], **depois})
    caplog.set_level("WARNING")

    assert executar(provedor(espera_do_result=PRAZO)) == (Entregue("pronto"), ZERO)
    assert avisos(caplog, "passo entregue sem o custo da chamada") == [motivo]


def test_a_result_read_by_the_bridge_after_the_delivery_is_logged_on_both_sides(
    roteiro, subir, capsys, caplog  # noqa: F811
):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM], "dorme": 20})
    porta = porta_livre()
    transporte = subir(portas_mcp={porta}).transporte()
    headless = Headless(transporte, MODELOS, {}, Escuta("127.0.0.1", porta), espera_do_result=1.0)
    caplog.set_level("WARNING")

    assert executar(headless) == (Entregue("pronto"), ZERO)
    assert linha_da_ponte(capsys, f"executar_agente: {TRAVOU_DEPOIS}; result lido: sim")
    assert avisos(caplog, "passo entregue sem o custo da chamada") == [f"{PASSOU}; {SEM_CUSTO}"]


def test_the_local_transport_keeps_the_cost_of_a_result_read_before_the_hang(roteiro, caplog):
    roteiro.passos({"linhas": [CONECTADO, ENTREGAR, FIM], "dorme": 20})
    headless = Headless(
        TransporteLocal(CLAUDE, roteiro.raiz, 30.0), MODELOS, {}, espera_do_result=1.0
    )
    caplog.set_level("WARNING")

    assert executar(headless) == (Entregue("pronto"), CUSTO)
    assert avisos(caplog, "o claude terminou fora do normal") == [
        f"executar_agente: {TRAVOU_DEPOIS}; result lido: sim"
    ]
    assert avisos(caplog, "passo entregue sem o custo da chamada") == []


class _PrazoDepoisDoRecolher(Cancelamento):
    """O prazo vence logo depois do recolher: o claude já saiu sozinho e foi recolhido."""

    def recolher(self, processo):
        codigo = super().recolher(processo)
        self.cancelar(5.0)
        return codigo


def test_a_late_deadline_does_not_rename_a_natural_exit_without_result(roteiro):
    roteiro.passos({"linhas": [CONECTADO], "stderr": "caiu", "codigo": 1})
    linhas = []
    eventos = list(
        executar_na_ponte(
            CLAUDE, roteiro.raiz, PEDIDO, _PrazoDepoisDoRecolher(), avisar=linhas.append
        )
    )
    assert isinstance(eventos[-1], Erro)
    assert eventos[-1].motivo.startswith("o claude falhou: saiu com código 1 sem result")
    assert "caiu" in eventos[-1].texto


def test_a_late_deadline_does_not_log_a_natural_exit_with_result_as_a_hang(roteiro):
    roteiro.passos({"linhas": [CONECTADO, result(texto="ok")]})
    linhas = []
    eventos = list(
        executar_na_ponte(
            CLAUDE, roteiro.raiz, PEDIDO, _PrazoDepoisDoRecolher(), avisar=linhas.append
        )
    )
    assert isinstance(eventos[-1], Resultado)
    assert linhas == []
