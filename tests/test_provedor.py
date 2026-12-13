import pytest
from builders import evaluation_agent, mandate, snapshot
from provedor_fake import USAGE, ProvedorFake
from test_llm_evaluator import CONFIG, VALID, FakeClient, response

from plataforma.config import ConfigError, ModelsConfig, load_platform_config
from plataforma.evaluation.llm import LlmEvaluator, build_llm_evaluator
from plataforma.evaluation.ports import Claims, EvaluatorFailure, Usage
from plataforma.evaluation.prompt import ModelOutput, OutputError
from plataforma.modelo.gateway import GatewayAnthropic
from plataforma.modelo.medidor import cobrar, medir
from plataforma.modelo.provedor import TEXTO, Formato, Pergunta, Refused, formato_json

SNAP = snapshot("PSR-1")
MANDATES = [mandate("ARQ-014", version=3)]


def evaluator(provedor: ProvedorFake) -> LlmEvaluator:
    question = Pergunta(provedor, system="Você revisa.", alias="avaliacao", effort="low")
    return LlmEvaluator(question, prompt_version="teste@v1")


def test_the_evaluator_runs_on_any_provider():
    provedor = ProvedorFake(VALID)

    result = evaluator(provedor).evaluate(SNAP, MANDATES)

    assert isinstance(result, Claims)
    assert result.usage == USAGE
    [call] = provedor.calls
    assert (call["system"], call["alias"], call["effort"]) == ("Você revisa.", "avaliacao", "low")
    assert call["schema"] is ModelOutput


def test_a_json_format_validates_with_the_schema_it_sends():
    formato = formato_json(ModelOutput, lambda output: len(output.findings))

    assert formato.schema is ModelOutput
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
            evaluator(provedor).evaluate(SNAP, MANDATES)

    assert medidor.gasto() == {"model_alias": "avaliacao", "usage": prior + USAGE}


def test_the_meter_counts_only_the_billed_alias():
    with medir(None) as medidor:
        evaluator(ProvedorFake(VALID)).evaluate(SNAP, MANDATES)
        cobrar("outro")
        evaluator(ProvedorFake(VALID)).evaluate(SNAP, MANDATES)

    assert medidor.gasto() == {}


def test_the_repair_is_one_new_turn_with_the_previous_answer_and_sums_the_usage():
    provedor = ProvedorFake("não é json", VALID)

    result = evaluator(provedor).evaluate(SNAP, MANDATES)

    assert isinstance(result, Claims)
    assert result.usage == USAGE + USAGE
    first, repair = (call["messages"] for call in provedor.calls)
    assert [m["role"] for m in repair] == ["user", "assistant", "user"]
    assert repair[0] == first[0]
    assert repair[1]["content"] == "não é json"


@pytest.mark.parametrize("replies", [(Refused(),), ("x", Refused())])
def test_a_refusal_stops_without_another_call(replies):
    provedor = ProvedorFake(*replies)

    result = evaluator(provedor).evaluate(SNAP, MANDATES)

    assert isinstance(result, EvaluatorFailure) and result.reason == "llm_refusal"
    assert len(provedor.calls) == len(replies)


def test_the_validation_error_after_the_repair_is_the_answer():
    def never(text: str) -> str:
        raise OutputError(f"recusado: {text}")

    answer, usage = Pergunta(ProvedorFake("a", "b"), system="s", alias="x", effort=None).ask(
        "pergunta", Formato(None, never)
    )

    assert str(answer) == "recusado: b"
    assert usage == USAGE + USAGE


def test_the_model_of_the_alias_is_resolved_when_the_consumer_is_built():
    agent = evaluation_agent("revisor", proposals=False, role="r", model={"alias": "outro"})
    env = {"LLM_BASE_URL": "", "LLM_API_KEY": "k"}

    with pytest.raises(ConfigError, match="'outro' não está em"):
        build_llm_evaluator(load_platform_config(CONFIG), env, agent)


def test_the_gateway_keeps_the_environment_it_was_built_with():
    client = FakeClient(response(VALID))
    env = {"LLM_BASE_URL": "http://gw", "LLM_API_KEY": "k"}
    gateway = GatewayAnthropic(client, ModelsConfig(evaluation="a"), env, max_tokens=10)
    question = Pergunta(gateway, system="s", alias="a", effort=None)

    env["LLM_MODEL"] = "outro"
    question.ask("pergunta", TEXTO)

    assert client.calls[0]["model"] == question.model == "a"
