import itertools
import operator

import pytest

from plataforma.citacoes import Citacao, confere, problema
from plataforma.limites import em_conflito, ler, valores

CARD = "- O aplicativo decide sozinho os pedidos até R$ 500 mil.\n- Os demais vão para o comitê."
PAGINA = (
    "Até R$ 500 mil: o gerente de sinistros decide.\n"
    "De R$ 500 mil a R$ 5 milhões: o comitê de sinistros decide.\n"
    "Acima de R$ 5 milhões: a diretoria decide."
)


def test_the_boundary_both_rules_claim_is_flagged_with_the_exact_excerpts():
    [conflito] = em_conflito({"card": CARD, "70201": PAGINA})

    assert conflito.valor == "R$ 500.000"
    assert conflito.valem == "mais de uma regra"
    assert [(c.onde, c.trecho) for c in conflito.trechos] == [
        ("card", "- O aplicativo decide sozinho os pedidos até R$ 500 mil."),
        ("70201", "Até R$ 500 mil: o gerente de sinistros decide."),
        ("70201", "De R$ 500 mil a R$ 5 milhões: o comitê de sinistros decide."),
    ]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("até R$ 500 mil, gerente; acima de R$ 500.000,00, comitê", []),
        ("menos de 10 dias, A; a partir de 10 dias, B", []),
        ("até 10 dias, A; 10 dias ou mais, B", [("10 dia", "mais de uma regra")]),
        ("abaixo de 5%, A; acima de 5%, B", [("5%", "nenhuma regra")]),
        (
            "até 30 dias no card; menos de 30 dias na página",
            [("30 dia", "regras que se contradizem")],
        ),
        ("até 31/12/2026, A; a partir de 2026-12-31, B", [("31/12/2026", "mais de uma regra")]),
        ("não mais de 3 tentativas, A; mais de 3 tentativas, B", []),
        ("até 3 tentativas, A; no mínimo 3 tentativas, B", [("3 tentativa", "mais de uma regra")]),
        ("de 1 a 5 itens, A; de 5 a 9 itens, B", [("5 item", "mais de uma regra")]),
        ("até 5 itens, exclusive, A; a partir de 5 itens, B", []),
        ("acima de 5 milhões de reais, A; até R$ 5 mi, B", []),
        ("até 5 dias, A; a partir de 5 horas, B", []),
        ("[riscado: até 5 dias, A]; a partir de 5 dias, B", []),
        ("| até 100 | gerente\n| 100 ou mais | comitê", [("100", "mais de uma regra")]),
        ("limite máximo de 24h; superior ou igual a 24 horas", [("24 hora", "mais de uma regra")]),
    ],
)
def test_only_the_sides_that_do_not_complete_each_other_are_flagged(texto, esperado):
    assert [(c.valor, c.valem) for c in em_conflito({"card": texto})] == esperado


def test_text_without_limits_has_none():
    assert ler("card", "A fila entrega 1,2 milhão de linhas em 2 fases. Veja PSR-455.") == []


def test_a_quote_is_checked_word_by_word_against_its_source():
    textos = {"70201": PAGINA, "card": "[riscado: Até R$ 100 mil decide o analista.] Ou não."}

    def vale(onde, trecho):
        return problema(Citacao(onde=onde, trecho=trecho), textos) is None

    assert vale("70201", "até R$ 500 mil: o  gerente de sinistros decide")
    assert not vale("70201", "Até R$ 500 mil: o comitê de sinistros decide")
    assert not vale("70201", "Até R$ 500 mil … o comitê de sinistros decide")
    assert not vale("70202", "Até R$ 500 mil: o gerente")
    assert not vale("70201", "Até")
    assert not vale("card", "Até R$ 100 mil decide o analista."), "o riscado não sustenta nada"


def test_table_marks_and_quotes_do_not_break_a_quote():
    assert confere("até R$ 500 mil gerente", "| até R$ 500 mil | gerente")
    assert confere('o "gerente" decide', "- o “gerente”  decide")


VALE = {"ate": operator.le, "abaixo": operator.lt, "desde": operator.ge, "acima": operator.gt}
ESCRITAS = {
    "ate": ("até {}", "no máximo {}", "menor ou igual a {}"),
    "abaixo": ("abaixo de {}", "menos de {}", "inferior a {}"),
    "desde": ("a partir de {}", "no mínimo {}", "{} ou mais"),
    "acima": ("acima de {}", "mais de {}", "superior a {}"),
}
VALORES = {"R$ 500 mil": "500 mil reais", "30 dias": "30 dias", "2,5%": "2,5 por cento"}


@pytest.mark.parametrize(("um", "outro"), [*itertools.product(VALE, VALE)])
def test_any_two_limits_are_flagged_exactly_when_the_rules_do_not_split_the_values(um, outro):
    em_volta = (-1, 0, 1)
    convivem = um == outro or all(VALE[um](x, 0) + VALE[outro](x, 0) == 1 for x in em_volta)

    for a, b, valor in itertools.product(ESCRITAS[um], ESCRITAS[outro], VALORES):
        textos = {
            "card": f"O gerente decide {a.format(valor)}.",
            "70201": f"O comitê decide {b.format(VALORES[valor])}.",
        }
        for ordem in (textos, dict(reversed(textos.items()))):
            assert bool(em_conflito(ordem)) is not convivem, textos


@pytest.mark.parametrize("valor", ["R$ 500 mil", "30 dias", "2,5%", "1.200 linhas", "31/12/2026"])
def test_the_value_of_a_conflict_is_the_value_that_a_text_about_it_cites(valor):
    [conflito] = em_conflito({"card": f"Até {valor}, A. A partir de {valor}, B."})

    assert conflito.valor in valores(f"Em {valor} exatos, decide o comitê.")
