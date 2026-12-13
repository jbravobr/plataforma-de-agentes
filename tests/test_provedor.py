import pytest
from apoio import VALID, Avaliacao, FakeClient, response
from provedor_fake import USAGE, ProvedorFake

from plataforma.modelo.gateway import GatewayAnthropic
from plataforma.modelo.medidor import cobrar, medir
from plataforma.modelo.provedor import TEXTO, Formato, Pergunta, Refused, formato_json
from plataforma.modelo.tipos import OutputError, Usage


def perguntar(provedor):
    pergunta = Pergunta(provedor, system="Você revisa.", alias="avaliacao", effort="low")
    return pergunta.ask("Avalie o card.", formato_json(Avaliacao))


def test_the_question_runs_on_any_provider():
    provedor = ProvedorFake(VALID)

    answer, usage = perguntar(provedor)

    assert isinstance(answer, Avaliacao)
    assert usage == USAGE
    [call] = provedor.calls
    assert (call["system"], call["alias"], call["effort"]) == ("Você revisa.", "avaliacao", "low")
    assert call["schema"] is Avaliacao


def test_a_json_format_validates_with_the_schema_it_sends():
    formato = formato_json(Avaliacao, lambda output: len(output.findings))

    assert formato.schema is Avaliacao
    assert formato.validar('{"findings": []}') == 0
    with pytest.raises(OutputError):
        formato.validar('{"findings": [{"mandate_id": "A"}]}')
    assert TEXTO.schema is None and TEXTO.validar("qualquer texto") == "qualquer texto"


def test_the_meter_keeps_the_first_answer_when_the_repair_raises():
    provedor = ProvedorFake("não é json")
    prior = Usage(input_tokens=1, output_tokens=1)

    with medir(prior) as medidor:
        cobrar("avaliacao")
        with pytest.raises(IndexError):
            perguntar(provedor)

    assert medidor.gasto() == {"model_alias": "avaliacao", "usage": prior + USAGE}


def test_the_meter_counts_only_the_billed_alias():
    with medir(None) as medidor:
        perguntar(ProvedorFake(VALID))
        cobrar("outro")
        perguntar(ProvedorFake(VALID))

    assert medidor.gasto() == {}


def test_the_repair_is_one_new_turn_with_the_previous_answer_and_sums_the_usage():
    provedor = ProvedorFake("não é json", VALID)

    answer, usage = perguntar(provedor)

    assert isinstance(answer, Avaliacao)
    assert usage == USAGE + USAGE
    first, repair = (call["messages"] for call in provedor.calls)
    assert [m["role"] for m in repair] == ["user", "assistant", "user"]
    assert repair[0] == first[0]
    assert repair[1]["content"] == "não é json"


@pytest.mark.parametrize("replies", [(Refused(),), ("x", Refused())])
def test_a_refusal_stops_without_another_call(replies):
    provedor = ProvedorFake(*replies)

    answer, _ = perguntar(provedor)

    assert isinstance(answer, Refused)
    assert len(provedor.calls) == len(replies)


def test_the_validation_error_after_the_repair_is_the_answer():
    def never(text: str) -> str:
        raise OutputError(f"recusado: {text}")

    answer, usage = Pergunta(ProvedorFake("a", "b"), system="s", alias="x", effort=None).ask(
        "pergunta", Formato(None, never)
    )

    assert str(answer) == "recusado: b"
    assert usage == USAGE + USAGE


def test_the_anthropic_gateway_asks_the_model_of_the_level():
    client = FakeClient(response(VALID))
    gateway = GatewayAnthropic(client, {"rapido": "claude-haiku"}, max_tokens=10)

    Pergunta(gateway, system="s", alias="rapido", effort=None).ask("pergunta", TEXTO)

    assert client.calls[0]["model"] == "claude-haiku"
    assert client.calls[0]["max_tokens"] == 10
