import json

import pytest
from casos_de_documento import ADR, CURADORIA
from test_execucoes import Montagem, cadastro_do_agente, entrega, fase
from test_revisao import DEPOIS, refazer_o_adr, registrar

from plataforma import agente as agentes
from plataforma import confronto, execucoes
from plataforma.artefatos import Origem
from plataforma.execucoes import AO_REINICIAR, Acompanhamento, Execucao, executar, retomar
from plataforma.modelo.provedor import Refused
from plataforma.revisao import (
    ForaDaRevisao,
    aceitar,
    descartar,
    nao_saber,
    pedir_confronto,
    pendencias,
    responder,
    vista,
)

CARD = (
    "Decisão automática de indenização\n"
    "O aplicativo decide sozinho os pedidos até R$ 500 mil.\n"
    "Os demais pedidos vão para o comitê de sinistros.\n"
    "O valor do pedido é o valor da indenização."
)
PAGINA = (
    "<ul><li>Até R$ 500 mil: o gerente de sinistros decide.</li>"
    "<li>De R$ 500 mil a R$ 5 milhões: o comitê de sinistros decide.</li></ul>"
    "<p>Para a alçada, o valor do pedido é a indenização mais as despesas de salvamento.</p>"
)
GERENTE = "Até R$ 500 mil: o gerente de sinistros decide."
APP = "O aplicativo decide sozinho os pedidos até R$ 500 mil."
TERMO = {
    "tipo": "termo",
    "trechos": [
        {"onde": "card", "trecho": "O valor do pedido é o valor da indenização."},
        {"onde": "70201", "trecho": "o valor do pedido é a indenização mais as despesas"},
    ],
    "caso": "Indenização de R$ 490 mil com R$ 20 mil de salvamento.",
    "pergunta": "O valor do pedido inclui as despesas de salvamento?",
}


def achados(divergencias=(), limites=(), criticas=()):
    return json.dumps(
        {"divergencias": list(divergencias), "limites": list(limites), "criticas": list(criticas)}
    )


def limite(situacao, onde=None, trecho=None, motivo="Motivo."):
    citacao = None if onde is None else {"onde": onde, "trecho": trecho}
    return {"limite": "L1", "situacao": situacao, "citacao": citacao, "motivo": motivo}


class Confrontada:
    def __init__(self, tmp_path, monkeypatch, *depois, registros=(), card=CARD, adr=ADR):
        self.paginas = {"70201": PAGINA}

        def pedir(site, caminho, parametros, ausente):
            id_ = caminho.rsplit("/", 1)[-1]
            if id_ not in self.paginas:
                raise agentes.OutputError(ausente)
            return {
                "id": id_,
                "title": "Alçadas de indenização",
                "space": {"key": "SIN"},
                "body": {"storage": {"value": self.paginas[id_]}},
            }

        class Site:
            class conta:
                email = "ana@acme.com"

        monkeypatch.setattr(agentes, "_pedir", pedir)
        curador = cadastro_do_agente(1, "Curador", ["curadoria"])
        fontes = curador.conteudo.fontes.model_copy(update={"confluence": ["SIN"]})
        curador = curador.model_copy(
            update={"conteudo": curador.conteudo.model_copy(update={"fontes": fontes})}
        )
        self.montagem = Montagem(
            tmp_path,
            [("ler_pagina_confluence", {"id": "70201"})],
            [("entregar_curadoria", entrega(CURADORIA)), *registros],
            "Curadoria feita.",
            [("entregar_adr", entrega(adr))],
            "ADR entregue.",
            *depois,
            agentes_={1: curador, 2: cadastro_do_agente(2, "Redator", ["adr"])},
            site=Site(),
        )
        self.montagem.ambiente = self.montagem.ambiente._replace(confrontar=confronto.confrontar)
        self.ex = self.montagem.rodar(
            fase("Curadoria", 1, ["curadoria"]), fase("Artefatos", 2, ["adr"]), colado=card
        )
        assert self.ex.estado == "esperando_revisao", self.ex.motivo

    @property
    def artefatos(self):
        return self.montagem.artefatos.da_origem(Origem(tipo="execucao", id=self.ex.id))

    @property
    def divergencias(self):
        return [r for r in self.ex.registros if r.tipo == "divergencia"]

    def mudar(self, mudanca, *argumentos):
        self.ex = mudanca(self.ex, DEPOIS, self.artefatos, *argumentos)

    def confrontar_de_novo(self):
        self.mudar(pedir_confronto)
        assert self.ex.estado == "em_confronto"
        acompanhamento = Acompanhamento(self.ex, list().append)
        self.ex = confronto.confrontar(acompanhamento, self.montagem.ambiente.agente)

    def mensagem(self, n=-1):
        return json.loads(self.montagem.provedor.calls[n]["messages"][0]["content"])


@pytest.fixture
def montar(tmp_path, monkeypatch):
    return lambda *depois, **mais: Confrontada(tmp_path, monkeypatch, *depois, **mais)


def test_the_page_read_warns_the_agent_of_the_boundary_at_once(montar):
    c = montar(achados())

    devolvido = c.montagem.provedor.calls[1]["messages"][-1]["content"][0].texto
    assert "Em R$ 500.000 exatos, mais de uma regra" in devolvido
    assert APP in devolvido.split("[Aviso da plataforma", 1)[1]


def test_a_model_that_says_nothing_about_the_boundary_does_not_silence_it(montar):
    c = montar(achados())

    [d] = c.divergencias
    assert (d.codigo, d.texto, d.limite) == (
        "D1",
        "Em R$ 500.000 exatos, mais de uma regra vale ao mesmo tempo. Qual delas decide?",
        "R$ 500.000",
    )
    assert [(t.onde, t.trecho) for t in d.trechos] == [
        ("card", APP),
        ("70201", GERENTE),
        ("70201", "De R$ 500 mil a R$ 5 milhões: o comitê de sinistros decide."),
    ]
    assert "Decidir a divergência D1." in pendencias(c.ex, c.artefatos)


@pytest.mark.parametrize(
    "veredito",
    [
        limite("decidido", "70201", GERENTE),
        limite("decidido", "card", APP),
        limite("decidido", "70201", "Em R$ 500 mil decide o gerente, sem dúvida."),
        limite("decidido", "card", "Os demais pedidos vão para o comitê de sinistros."),
        limite("decidido", "artefato 2", "Cada linha vira uma mensagem na fila."),
        limite("decidido"),
    ],
    ids=["um dos trechos", "o outro", "inventado", "sem o valor", "artefato", "sem citação"],
)
def test_the_model_cannot_close_the_boundary_without_a_passage_that_decides_it(montar, veredito):
    c = montar(achados(limites=[veredito]), achados(limites=[veredito]))

    assert [d.limite for d in c.divergencias] == ["R$ 500.000"]
    assert c.mensagem()["recusados"][0]["item"] == veredito
    assert "1 achado descartado" in c.ex.confronto.notas[0]


def test_a_passage_that_decides_the_boundary_closes_it_in_sight_of_the_architect(montar):
    regra = "Em R$ 500 mil exatos, decide o gerente."
    c = montar(achados(limites=[limite("decidido", "card", regra)]), card=f"{CARD}\n{regra}")

    assert c.divergencias == []
    assert c.ex.confronto.notas == [f"Em R$ 500.000 exatos, já decidido por card: “{regra}”"]


def test_the_passages_shown_are_the_sources_and_not_the_adr_that_repeats_them(montar):
    repete = "\n".join(f"O card diz: até R$ 500 mil, o aplicativo ({n})." for n in range(8))
    c = montar(achados(), adr={**ADR, "contexto": repete})

    assert "o aplicativo (7)" in c.artefatos[1].versoes[-1].arquivos[0].texto
    [d] = c.divergencias
    assert [t.onde for t in d.trechos] == ["card", "70201", "70201"]


def test_an_adr_that_contradicts_the_source_is_flagged_with_both_passages(montar):
    adr = {**ADR, "consequencias": ["Em menos de R$ 5 milhões, decide a diretoria."]}
    c = montar(achados(), adr=adr)

    d = next(d for d in c.divergencias if d.limite == "R$ 5.000.000")
    assert [t.onde for t in d.trechos] == ["70201", "artefato 2"]


def test_the_model_cannot_dismiss_the_boundary_as_a_different_subject(montar):
    c = montar(achados(limites=[limite("outro_assunto", motivo="Um é auto, o outro é vida.")]))

    [d] = c.divergencias
    assert d.limite == "R$ 500.000" and c.ex.confronto.notas == []
    assert "o modelo entendeu que os trechos tratam de assuntos diferentes" in d.texto
    assert "Um é auto, o outro é vida." in d.texto
    assert "Decidir a divergência D1." in pendencias(c.ex, c.artefatos)


def test_a_direction_that_does_not_speak_of_the_value_does_not_close_the_boundary(montar):
    veredito = limite("decidido", "direcionamento", "Priorize o RabbitMQ que já temos.")
    c = montar(achados(limites=[veredito]), achados(limites=[veredito]))

    assert [d.limite for d in c.divergencias] == ["R$ 500.000"]


def test_a_divergence_reaches_the_architect_with_both_passages_and_the_case(montar):
    c = montar(achados([TERMO]))

    d = c.divergencias[1]
    assert d.texto == TERMO["pergunta"] and d.caso == TERMO["caso"]
    assert [t.model_dump() for t in d.trechos] == TERMO["trechos"]
    assert vista(c.ex, c.artefatos).divergencias[1].trechos == d.trechos


def test_an_invented_passage_gets_one_chance_and_is_dropped_by_code(montar):
    falsa = {**TERMO, "trechos": [TERMO["trechos"][0], {"onde": "70201", "trecho": "Não inclui."}]}
    corrigida = montar(achados([falsa]), achados([TERMO]))
    assert [d.texto for d in corrigida.divergencias][1:] == [TERMO["pergunta"]]
    assert corrigida.ex.confronto.notas == []

    calls = corrigida.montagem.provedor.calls
    assert (
        "não está em 70201"
        in json.loads(calls[-1]["messages"][0]["content"])["recusados"][0]["problema"]
    )


def test_an_invented_passage_that_stays_invented_never_reaches_the_architect(montar):
    falsa = {**TERMO, "trechos": [TERMO["trechos"][0], {"onde": "70201", "trecho": "Não inclui."}]}
    c = montar(achados([falsa]), achados([falsa]))

    assert [d.limite for d in c.divergencias] == ["R$ 500.000"]
    assert c.ex.confronto.notas[0].startswith("1 achado descartado")


def test_the_confrontation_sees_every_text_and_runs_on_the_strongest_model(montar):
    c = montar(achados())

    chamada = c.montagem.provedor.calls[-1]
    assert chamada["alias"] == "forte" and chamada["system"] == confronto.SISTEMA
    papeis = {t["onde"]: t["papel"] for t in c.mensagem()["textos"]}
    assert papeis == {
        "card": "fonte",
        "direcionamento": "arquiteto",
        "artefato 1": "artefato",
        "artefato 2": "artefato",
        "70201": "fonte",
        "MAN-12": "fonte",
    }


CRITICA = registrar("critica", "Falta tratar mensagem repetida.")


def test_a_critique_holds_the_delivery_until_it_is_treated_or_decided(montar):
    c = montar(achados(), registros=[CRITICA])
    assert "Decidir a crítica C1." in pendencias(c.ex, c.artefatos)

    c.mudar(descartar, "C1", "A fila atual não repete.")

    assert "C1" not in str(pendencias(c.ex, c.artefatos))
    assert "Descartou a crítica C1" in vista(c.ex, c.artefatos).artefatos[1].documento


def test_a_critique_is_resolved_only_by_a_passage_of_an_artifact(montar):
    def situacao(onde, trecho):
        citacao = {"onde": onde, "trecho": trecho}
        return {"codigo": "C1", "situacao": "resolvida", "citacao": citacao, "motivo": "Trata."}

    pela_fonte = achados(criticas=[situacao("card", APP)])
    pelo_adr = achados(criticas=[situacao("artefato 2", "O worker é idempotente.")])
    c = montar(pela_fonte, pelo_adr, registros=[CRITICA])

    assert "C1" not in str(pendencias(c.ex, c.artefatos))
    [critica] = vista(c.ex, c.artefatos).criticas
    assert critica.resolvida.trecho == "O worker é idempotente." and not critica.aberta


def test_the_model_cannot_resolve_a_critique_raised_by_the_platform(montar):
    citacao = {"onde": "artefato 2", "trecho": "O worker é idempotente."}
    resolvida = {"codigo": "C1", "situacao": "resolvida", "citacao": citacao, "motivo": "Trata."}
    c = montar(Refused(), achados(criticas=[resolvida]))
    c.ex = execucoes.registrar(
        c.ex, DEPOIS, 0, "critica", "O portão não foi atendido.", execucoes.PLATAFORMA
    )

    c.confrontar_de_novo()

    assert "Decidir a crítica C1." in pendencias(c.ex, c.artefatos)


def test_a_text_that_does_not_fit_is_declared_and_holds_the_delivery(montar, monkeypatch):
    monkeypatch.setattr(confronto, "LIMITE_DOS_TEXTOS", 1_500)
    c = montar(achados())

    criticas = [r.texto for r in c.ex.registros if r.tipo == "critica"]
    assert any("O confronto não leu" in t and "não coube" in t for t in criticas)
    assert "Decidir a crítica" in " ".join(pendencias(c.ex, c.artefatos))


def test_a_source_that_is_gone_is_declared_and_holds_the_delivery(montar):
    c = montar(Refused(), achados())
    c.paginas.clear()

    c.confrontar_de_novo()

    [critica] = [r for r in c.ex.registros if r.tipo == "critica"]
    assert critica.texto.startswith("O confronto não leu a fonte 70201. A página 70201 não existe")
    assert "Decidir a crítica C1." in pendencias(c.ex, c.artefatos)


def decidir(c):
    c.mudar(responder, "D1", "Em R$ 500 mil exatos, decide o gerente.")
    refazer_o_adr(c)
    for a in c.artefatos:
        c.mudar(aceitar, a.id, a.versoes[-1].versao)


def test_after_the_answers_the_rules_are_confronted_once_more_and_no_more_than_that(montar):
    c = montar(achados(), achados([TERMO]))
    with pytest.raises(ForaDaRevisao, match="O último confronto espera o resto da revisão"):
        c.mudar(responder, "D1", "Em R$ 500 mil exatos, decide o gerente.")
        c.mudar(pedir_confronto)

    decidir(c)
    assert pendencias(c.ex, c.artefatos) == [
        "Confrontar as regras de novo: houve mudança depois do último confronto."
    ]
    assert c.ex.estado == "esperando_revisao"

    c.confrontar_de_novo()
    mensagem = c.mensagem()
    assert mensagem["limites_em_conflito"] == [], "o limite que já virou D1 não volta"
    assert {t["onde"]: t["texto"] for t in mensagem["textos"]}["D1"] == (
        "Em R$ 500 mil exatos, decide o gerente."
    )
    assert c.ex.estado == "esperando_revisao" and c.ex.confronto.passadas == 2
    assert pendencias(c.ex, c.artefatos) == ["Decidir a divergência D2."]

    c.mudar(descartar, "D2", "O salvamento é pago à parte.")
    c.mudar(aceitar, 2, 2)
    assert c.ex.estado == "pronta_para_entrega"
    c.mudar(responder, "D1", "Em R$ 500 mil exatos, decide o comitê.")
    refazer_o_adr(c)
    c.mudar(aceitar, 2, 3)
    assert c.ex.estado == "pronta_para_entrega", "a terceira passada não existe"
    assert vista(c.ex, c.artefatos).confronto.mudou, "mas a tela avisa"


def test_a_second_confrontation_without_findings_opens_the_delivery(montar):
    c = montar(achados(), achados())
    decidir(c)

    c.confrontar_de_novo()

    assert c.ex.estado == "pronta_para_entrega" and c.ex.motivo is None
    assert len(c.divergencias) == 1


def test_not_knowing_the_answer_keeps_the_divergence_open(montar):
    c = montar(achados())

    c.mudar(nao_saber, "D1")

    assert "Levar D1 a quem sabe: você respondeu “não sei”." in pendencias(c.ex, c.artefatos)


def test_a_confrontation_that_fails_stays_pending_and_can_be_asked_again(montar):
    c = montar(Refused(), achados())
    assert c.ex.estado == "esperando_revisao" and c.ex.confronto.passadas == 0
    assert c.ex.linha_do_tempo[-2].texto.startswith("O modelo recusou o confronto")
    assert "Confrontar as regras: o confronto do fim das fases não saiu." in pendencias(
        c.ex, c.artefatos
    )
    assert vista(c.ex, c.artefatos).confronto.pode

    c.confrontar_de_novo()

    assert c.ex.confronto.passadas == 1 and [d.codigo for d in c.divergencias] == ["D1"]


def test_a_restart_during_the_confrontation_returns_to_the_review(montar):
    c = montar(Refused())
    c.mudar(pedir_confronto)

    voltou = AO_REINICIAR["em_confronto"](c.ex, DEPOIS)

    assert voltou.estado == "esperando_revisao" and "reiniciou durante o confronto" in voltou.motivo


def test_an_execution_from_before_the_confrontation_asks_for_none(montar):
    c = montar(achados(), registros=[CRITICA])
    dados = c.ex.model_dump(mode="json", exclude={"marcada", "confronto"})
    antiga = Execucao.model_validate(dados)

    faltam = str(pendencias(antiga, c.artefatos))

    assert "Confrontar" not in faltam and "crítica" not in faltam


def test_a_restart_during_the_first_confrontation_confronts_again_without_repeating_phases(montar):
    class Caiu(BaseException):
        pass

    c = montar(achados(), achados())
    em_andamento = []

    def cair(acompanhamento, _ambiente):
        em_andamento.append(acompanhamento.atual)
        raise Caiu

    ambiente = c.montagem.ambiente
    c.montagem.ambiente = ambiente._replace(confrontar=cair)
    antes = c.ex.model_copy(update={"estado": "em_andamento", "registros": [], "confronto": None})
    with pytest.raises(Caiu):
        executar(Acompanhamento(antes, list().append), None, c.montagem.ambiente)
    chamadas = len(c.montagem.provedor.calls)

    parada = AO_REINICIAR["em_andamento"](em_andamento[0], DEPOIS)
    retomada = retomar(parada, DEPOIS, [1, 2])
    c.ex = executar(Acompanhamento(retomada, list().append), None, ambiente)

    assert c.ex.estado == "esperando_revisao" and c.ex.confronto.passadas == 1
    assert [d.codigo for d in c.divergencias] == ["D1"]
    assert len(c.montagem.provedor.calls) == chamadas + 1
