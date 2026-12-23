import importlib.util
import json
from contextlib import nullcontext
from pathlib import Path

import pytest
from provedor_fake import ProvedorFake

from plataforma.citacoes import confere
from plataforma.modelo.provedor import Refused

SCRIPT = Path(__file__).parents[1] / "scripts" / "confronto" / "medir.py"
_spec = importlib.util.spec_from_file_location("medir_confronto", SCRIPT)
medir = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(medir)

CASOS = {c.id: c for c in medir.ler_casos()}
VAZIO = json.dumps({"divergencias": [], "limites": [], "criticas": []})


def achado(*trechos):
    divergencia = {
        "tipo": "papel",
        "trechos": [{"onde": onde, "trecho": trecho} for onde, trecho in trechos],
        "caso": "Um caso.",
        "pergunta": "Qual regra vale?",
    }
    return json.dumps({"divergencias": [divergencia], "limites": [], "criticas": []})


def medir_com(caso, *respostas):
    provedor = ProvedorFake(*respostas)
    modelo = medir.Modelo("falso", medir.SEM_PONTE, lambda _acesso, _esperar: nullcontext(provedor))
    return medir.medir(CASOS[caso], 1, modelo), provedor


def os_dois(caso):
    return [(lado.onde, lado.trecho) for lado in CASOS[caso].choque]


def test_every_type_has_as_many_cases_with_as_without_a_contradiction():
    assert len(CASOS) == len(medir.ler_casos()) == 76
    for tipo in medir.TIPOS:
        com = [c for c in CASOS.values() if c.tipo == tipo and c.choque]
        sem = [c for c in CASOS.values() if c.tipo == tipo and not c.choque]
        assert len(com) == len(sem) >= 4


@pytest.mark.parametrize("caso", [c for c in CASOS.values() if c.choque], ids=lambda c: c.id)
def test_the_two_expected_passages_are_in_the_mandates_and_the_twin_differs_in_one(caso):
    textos = {m.codigo: m.conteudo.texto for m in caso.mandates}
    gemeo = CASOS[caso.id.replace("-com", "-sem")]
    mudou = [a.codigo for a, b in zip(caso.mandates, gemeo.mandates, strict=True) if a != b]

    assert all(confere(lado.trecho, textos[lado.onde]) for lado in caso.choque)
    assert mudou == [caso.choque[1].onde]


def test_the_confrontation_receives_the_mandates_of_the_case_and_not_the_answer():
    _, provedor = medir_com("papel-1-com", VAZIO)

    mensagem = provedor.calls[0]["messages"][0]["content"]
    textos = {t["onde"] for t in json.loads(mensagem)["textos"]}
    assert textos == {"card", *(m.codigo for m in CASOS["papel-1-com"].mandates)}
    assert "papel-1" not in mensagem


def test_a_contradiction_counts_as_found_only_with_both_passages():
    a, b = os_dois("papel-1-com")

    assert medir_com("papel-1-com", achado(a, b))[0].achou
    outro, _ = medir_com("papel-1-com", achado(a, ("MAN-01", "usa hífen entre as palavras")))
    assert (outro.achou, outro.a_mais) == (False, 1)
    calado, _ = medir_com("papel-1-com", VAZIO)
    assert (calado.achou, calado.a_mais) == (False, 0)


def test_a_part_of_the_passage_is_enough():
    (onde_a, a), (onde_b, b) = os_dois("papel-2-com")
    pedacos = (onde_a, a[:40]), (onde_b, b[-45:])

    assert medir_com("papel-2-com", achado(*pedacos))[0].achou


def test_an_invented_passage_is_dropped_by_the_platform_and_is_not_a_hit():
    a, (onde, _) = os_dois("papel-1-com")
    falso = achado(a, (onde, "O arquiteto decide como quiser."))

    medida, _ = medir_com("papel-1-com", falso, falso)

    assert not medida.itens and "descartado" in medida.descartados


def test_any_item_in_a_case_without_a_contradiction_is_a_false_alarm():
    caso = CASOS["papel-1-sem"]
    trechos = [(m.codigo, m.conteudo.texto[:60]) for m in caso.mandates[:2]]

    medida, _ = medir_com(caso.id, achado(*trechos))

    assert (medida.achou, medida.a_mais) == (False, 1)
    assert "| papel | sem dado | sem dado | 0 | 1/1 (100%) | 0 |" in medir.relatorio("m", [medida])


def test_the_boundary_is_credited_to_the_code_and_not_to_the_model():
    medida, _ = medir_com("valor-1-com", VAZIO)

    assert [(i.por, i.esperado) for i in medida.itens] == [("código", True)]


def test_a_case_without_an_answer_stays_out_of_the_rates():
    medida, _ = medir_com("papel-1-com", Refused())

    texto = medir.relatorio("m", [medida])
    assert medida.falha.startswith("O modelo recusou")
    assert "| Total | sem dado | sem dado | 0 | sem dado | 0 |" in texto
    assert "Sem resposta, fora das taxas: 1." in texto


def test_the_same_output_runs_only_what_is_missing(tmp_path, capsys):
    saida = tmp_path / "medicao.jsonl"
    argumentos = ["--sem-modelo", "--saida", str(saida), "--tipo"]
    assert medir.main([*argumentos, "valor"]) == 0
    linhas = saida.read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 1 + 8

    assert medir.main([*argumentos, "valor"]) == 0
    assert saida.read_text(encoding="utf-8").splitlines() == linhas

    falhou = json.loads(linhas[-1]) | {"falha": "Caiu.", "itens": []}
    saida.write_text("\n".join([*linhas[:-1], json.dumps(falhou)]) + "\n", encoding="utf-8")
    assert medir.main([*argumentos, "valor"]) == 0
    assert "Sem resposta" not in capsys.readouterr().out.rsplit("Modelo:", 1)[1]


def test_an_output_of_another_measurement_is_refused(tmp_path):
    saida = tmp_path / "medicao.jsonl"
    saida.write_text(json.dumps({"modelo": "outro"}) + "\n", encoding="utf-8")

    with pytest.raises(SystemExit):
        medir.main(["--sem-modelo", "--saida", str(saida)])


def test_a_model_out_of_reach_stops_the_run_early(tmp_path, monkeypatch, capsys):
    def abrir(_acesso, _esperar):
        return nullcontext(ProvedorFake(Refused()))

    fora = medir.Modelo("fora", medir.SEM_PONTE, abrir)
    monkeypatch.setattr(medir, "escolher_modelo", lambda _args: fora)
    saida = tmp_path / "medicao.jsonl"

    assert medir.main(["--saida", str(saida), "--paralelo", "2"]) == 1
    assert len(saida.read_text(encoding="utf-8").splitlines()) == 1 + 2
    assert "Parei" in capsys.readouterr().err
