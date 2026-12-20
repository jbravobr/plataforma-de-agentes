from plataforma.agente import FUNDO_DEMAIS, PROFUNDIDADE, texto_do_adf, texto_do_html


def paragrafo(*nos):
    return {"type": "paragraph", "content": list(nos)}


def texto(valor, *marcas):
    return {"type": "text", "text": valor, "marks": [{"type": m} for m in marcas]}


def test_struck_text_is_marked_and_never_reads_as_a_rule():
    adf = paragrafo(texto("Até R$ 500 mil, o aplicativo.", "strike"), texto("Só o gerente."))
    html = "<p><del>Até R$ 500 mil, o aplicativo.</del>Só o gerente.</p>"

    esperado = "[riscado: Até R$ 500 mil, o aplicativo.] Só o gerente."
    assert texto_do_adf(adf).strip() == esperado
    assert texto_do_html(html) == esperado


def test_a_date_keeps_its_value():
    adf = paragrafo(texto("Vale até "), {"type": "date", "attrs": {"timestamp": "1798675200000"}})

    assert texto_do_adf(adf) == "Vale até 2026-12-31\n"
    assert texto_do_html('<p>Vale até <time datetime="2026-12-31" /></p>') == "Vale até 2026-12-31"
    sem_valor = {"type": "date", "attrs": {"timestamp": "x"}}
    assert texto_do_adf(sem_valor) == "[data: conteúdo não lido]"


def test_the_cells_of_a_table_row_stay_apart_and_on_one_line():
    html = (
        "<table><tr><td><p>até R$ 500 mil</p></td><td>gerente</td></tr>"
        "<tr><td>acima disso</td><td><p>comitê</p></td></tr></table>"
    )
    linha = [
        {"type": "tableCell", "content": [paragrafo(texto(v))]}
        for v in ("até R$ 500 mil", "gerente")
    ]

    assert texto_do_html(html).splitlines() == [
        "| até R$ 500 mil | gerente",
        "| acima disso | comitê",
    ]
    assert texto_do_adf({"type": "tableRow", "content": linha}) == "| até R$ 500 mil | gerente \n"


def test_what_is_not_read_says_so():
    imagem = {"type": "mediaSingle", "content": [{"type": "media", "attrs": {"id": "1"}}]}
    macro = {"type": "extension", "attrs": {"extensionKey": "jira"}}

    assert "[imagem ou anexo: conteúdo não lido]" in texto_do_adf(imagem)
    assert "[macro jira: conteúdo não lido]" in texto_do_adf(macro)
    assert "[imagem: conteúdo não lido]" in texto_do_html(
        '<ac:image><ri:attachment ri:filename="alcadas.png" /></ac:image>'
    )
    assert "[macro include: conteúdo não lido]" in texto_do_html(
        '<ac:structured-macro ac:name="include"></ac:structured-macro>'
    )


def test_a_task_says_if_it_was_done_and_the_code_of_a_macro_is_read():
    tarefa = {"type": "taskItem", "attrs": {"state": "DONE"}, "content": [texto("Aprovar")]}
    bloco = "<ac:plain-text-body><![CDATA[limite = 500]]></ac:plain-text-body>"

    assert texto_do_adf(tarefa) == "[feito] Aprovar\n"
    assert texto_do_html(bloco) == "limite = 500"


def test_text_nested_too_deep_is_declared_cut():
    no = texto("fundo")
    for _ in range(PROFUNDIDADE + 2):
        no = {"type": "blockquote", "content": [no]}

    assert FUNDO_DEMAIS in texto_do_adf(no)
