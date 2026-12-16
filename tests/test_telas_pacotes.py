"""Pacotes no navegador: o arquivo baixa de verdade e volta pela importação, com os conflitos.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina."""

import json

from playwright.sync_api import Page, expect

SKILL = {
    "nome": "Checagem de mandates",
    "descricao": "Use quando a proposta cruzar domínios.",
    "instrucoes": "Liste os mandates que se aplicam.",
}
AGENTE = {
    "nome": "Curador de cards",
    "descricao": "Lê o card e diz se está pronto.",
    "instrucoes": "Você é o curador de cards.",
    "fontes": {"mandates": True, "jira": True, "confluence": None},
    "skills": [1],
    "escolher_skills": True,
    "artefatos": ["curadoria"],
    "nivel": "padrao",
}


def criar(pagina: Page, endereco: str, rota: str, conteudo: dict):
    assert pagina.request.post(f"{endereco}/api/{rota}", data={"conteudo": conteudo}).ok


def test_the_architect_exports_a_real_file_and_imports_it_back_choosing_each_conflict(
    pagina, endereco, tmp_path
):
    criar(pagina, endereco, "skills", SKILL)
    criar(pagina, endereco, "agentes", AGENTE)
    pagina.goto(f"{endereco}/#pacotes")
    expect(pagina.get_by_role("group", name="Workflows")).to_contain_text("Nenhum cadastrado.")

    pagina.get_by_role("checkbox", name="Checagem de mandates").uncheck()
    with pagina.expect_download() as baixando:
        pagina.get_by_role("button", name="Exportar pacote").click()
    arquivo = tmp_path / baixando.value.suggested_filename
    baixando.value.save_as(arquivo)

    pacote = json.loads(arquivo.read_text(encoding="utf-8"))
    assert arquivo.name.startswith("pacote-agentes-") and arquivo.suffix == ".json"
    assert [s["nome"] for s in pacote["skills"]] == ["Checagem de mandates"]
    pronto = pagina.get_by_role("status").filter(has_text="baixado")
    expect(pronto).to_contain_text(f"{arquivo.name} · baixado")
    expect(pronto).to_contain_text("1 agente, 1 skill e 0 workflows.")
    expect(pronto).to_contain_text("Entraram junto porque são usados: Checagem de mandates.")

    mudada = {**SKILL, "instrucoes": "Instruções editadas depois da exportação."}
    assert pagina.request.put(f"{endereco}/api/skills/1", data={"conteudo": mudada}).ok
    pagina.get_by_label("Arquivo do pacote").set_input_files(arquivo)
    linhas = pagina.locator("tbody tr")
    expect(linhas).to_have_count(2)
    expect(linhas.nth(0)).to_contain_text("Curador de cards")
    expect(linhas.nth(0)).to_contain_text("Já existe")
    pagina.get_by_label("O que fazer com Curador de cards").select_option(label="Manter os dois")
    pagina.get_by_label("O que fazer com Checagem de mandates").select_option(label="Substituir")
    pagina.get_by_role("button", name="Importar", exact=True).click()

    expect(pagina.get_by_text("Pacote importado: 2 itens.")).to_be_visible()
    resultado = pagina.get_by_role("table", name="Resultado da importação")
    expect(resultado).to_contain_text("Importado como “Curador de cards (importado)” (2)")
    expect(resultado).to_contain_text("Substituiu S1 com uma versão nova")
    pagina.goto(f"{endereco}/#agentes")
    expect(pagina.get_by_role("heading", name="Curador de cards (importado)")).to_be_visible()


def test_a_file_that_is_not_a_package_is_refused_on_the_screen(pagina, endereco):
    pagina.goto(f"{endereco}/#pacotes")

    pagina.get_by_label("Arquivo do pacote").set_input_files(
        {"name": "planilha.json", "mimeType": "application/json", "buffer": b"nao e json"}
    )

    expect(pagina.get_by_role("alert")).to_have_text(
        "Este arquivo não é um pacote da plataforma de agentes: não é JSON."
    )
    expect(pagina.locator("tbody tr")).to_have_count(0)


def test_a_workflow_goes_out_with_its_agent_and_comes_back_as_a_workflow(
    pagina, endereco, tmp_path
):
    criar(pagina, endereco, "skills", SKILL)
    criar(pagina, endereco, "agentes", AGENTE)
    fase = {
        "nome": "Curadoria",
        "agente": 1,
        "instrucao": "Cure o card.",
        "artefatos": ["curadoria"],
        "portao": {"criterio": "O card está pronto."},
    }
    workflow = {"nome": "Só curadoria", "descricao": "Cura o card.", "fases": [fase]}
    criar(pagina, endereco, "workflows", workflow)
    pagina.goto(f"{endereco}/#pacotes")

    pagina.get_by_role("checkbox", name="Curador de cards").uncheck()
    pagina.get_by_role("checkbox", name="Checagem de mandates").uncheck()
    with pagina.expect_download() as baixando:
        pagina.get_by_role("button", name="Exportar pacote").click()
    arquivo = tmp_path / baixando.value.suggested_filename
    baixando.value.save_as(arquivo)

    pronto = pagina.get_by_role("status").filter(has_text="baixado")
    expect(pronto).to_contain_text("1 agente, 1 skill e 1 workflow.")
    expect(pronto).to_contain_text(
        "Entraram junto porque são usados: Curador de cards, Checagem de mandates."
    )
    pagina.get_by_label("Arquivo do pacote").set_input_files(arquivo)
    linha = pagina.locator("tbody tr").filter(has_text="Só curadoria")
    expect(linha).to_contain_text("Workflow")
    expect(linha).to_contain_text("Já existe")
