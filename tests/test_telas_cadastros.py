"""Mandates, skills e agentes no navegador: o que o arquiteto vê ao criar, editar e excluir.

Usa a web compilada (npm --prefix web run build) e o Chrome instalado na máquina."""

from playwright.sync_api import Page, expect

SITE = "https://acme.atlassian.net"
SKILL = "Checagem de mandates"
AGENTE = "Curador de cards"


def criar_skill(pagina: Page, endereco: str, nome=SKILL):
    pagina.goto(f"{endereco}/#skills")
    pagina.get_by_role("button", name="Nova skill").click()
    dialogo = pagina.get_by_role("dialog", name="Nova skill")
    dialogo.get_by_label("Nome").fill(nome)
    dialogo.get_by_label("Descrição").fill("Use quando a proposta cruzar domínios.")
    dialogo.get_by_label("Instruções").fill("Liste os mandates que se aplicam.")
    dialogo.get_by_role("button", name="Criar skill").click()
    expect(pagina.get_by_text(f"Skill {nome} salva.")).to_be_visible()


def test_the_first_mandate_starts_from_the_empty_screen_and_the_edit_shows_what_changed(
    pagina, endereco
):
    pagina.goto(f"{endereco}/#mandates")
    expect(pagina.get_by_role("heading", name="Nenhum mandate ainda")).to_be_visible()
    expect(pagina.get_by_role("button", name="Novo mandate")).to_be_hidden()

    pagina.get_by_role("button", name="Criar o primeiro mandate").click()
    pagina.get_by_role("button", name="Criar mandate").click()
    expect(pagina.locator("#titulo-erro")).to_have_text("Dê um título ao mandate.")
    expect(pagina.locator("#texto-erro")).to_have_text("Escreva o texto do mandate.")

    pagina.get_by_label("Título").fill("Comunicação entre domínios só por eventos")
    pagina.get_by_label("Categoria").select_option("Integração")
    pagina.get_by_label("Texto").fill(
        "Domínios diferentes não chamam as APIs internas uns dos outros. "
        "A integração usa eventos no barramento corporativo."
    )
    pagina.get_by_role("button", name="Criar mandate").click()

    expect(pagina.get_by_text("MAN-01 criado.")).to_be_visible()
    expect(pagina.get_by_role("heading", name="MAN-01 · versão 1")).to_be_visible()
    expect(pagina.locator(".hist li")).to_have_count(1)

    pagina.get_by_label("Texto").fill(
        "Domínios diferentes não chamam as APIs internas uns dos outros. "
        "A integração usa eventos no Kafka corporativo."
    )
    pagina.get_by_label("O que mudou").fill("O Kafka substitui o barramento antigo")
    pagina.get_by_role("button", name="Salvar nova versão").click()

    expect(pagina.get_by_text("MAN-01 ganhou a versão 2.")).to_be_visible()
    expect(pagina.get_by_role("heading", name="MAN-01 · versão 2")).to_be_visible()
    mudou = pagina.get_by_role("group", name="O que mudou da versão 1 para a 2")
    expect(mudou.locator("del")).to_have_text("barramento")
    expect(mudou.locator("ins")).to_have_text("Kafka")
    expect(pagina.locator(".hist li").first).to_contain_text("O Kafka substitui o barramento")

    pagina.get_by_role("button", name="Salvar nova versão").click()
    expect(pagina.get_by_text("Nada mudou, então nenhuma versão nova foi criada.")).to_be_visible()
    expect(pagina.locator(".hist li")).to_have_count(2)

    pagina.get_by_role("button", name="Esconder").click()
    expect(mudou).to_be_hidden()


def test_a_mandate_is_deleted_only_after_the_confirmation(pagina, endereco):
    pagina.goto(f"{endereco}/#mandates")
    pagina.get_by_role("button", name="Criar o primeiro mandate").click()
    pagina.get_by_label("Título").fill("Segredos só no cofre")
    pagina.get_by_label("Texto").fill("Nenhum segredo em código.")
    pagina.get_by_role("button", name="Criar mandate").click()
    expect(pagina.get_by_text("MAN-01 criado.")).to_be_visible()

    pagina.get_by_role("button", name="Excluir").click()
    confirmar = pagina.get_by_role("group", name="Confirmar exclusão")
    expect(confirmar).to_contain_text("Excluir o MAN-01 e todo o histórico dele?")
    confirmar.get_by_role("button", name="Cancelar").click()
    expect(pagina.get_by_role("heading", name="MAN-01 · versão 1")).to_be_visible()

    pagina.get_by_role("button", name="Excluir").click()
    pagina.get_by_role("button", name="Sim, excluir").click()

    expect(pagina.get_by_text("MAN-01 excluído.")).to_be_visible()
    expect(pagina.get_by_role("heading", name="Nenhum mandate ainda")).to_be_visible()


def test_an_agent_uses_a_skill_and_the_skill_in_use_cannot_be_deleted(pagina, endereco, atlassian):
    atlassian.espacos([("PAG", "Pagamentos"), ("ARQ", "Arquitetura")])
    conta = {"site": SITE, "email": "ana@acme.com", "token": "token-atlassian"}
    assert pagina.request.put(f"{endereco}/api/configuracoes/atlassian", data=conta).ok
    criar_skill(pagina, endereco)
    expect(pagina.get_by_text("Nenhum agente a fixa")).to_be_visible()

    pagina.goto(f"{endereco}/#agentes")
    expect(pagina.get_by_text("Nenhum agente ainda.")).to_be_visible()
    pagina.get_by_role("link", name="Novo agente").click()
    expect(pagina.get_by_role("heading", name="Novo agente")).to_be_visible()
    pagina.get_by_label("Nome", exact=True).fill(AGENTE)
    pagina.get_by_label("Descrição", exact=True).fill("Lê o card e diz se está pronto.")
    pagina.get_by_label("Instruções", exact=True).fill("Você é o curador de cards.")
    pagina.get_by_role("switch", name="Confluence").check()
    pagina.get_by_role("button", name="Criar agente").click()
    expect(pagina.locator("#fontes-confluence-erro")).to_have_text(
        "Marque ao menos um espaço do Confluence, ou desligue a fonte."
    )

    pagina.get_by_role("checkbox", name="ARQ · Arquitetura").check()
    pagina.get_by_role("checkbox", name=SKILL).check()
    pagina.get_by_role("checkbox", name="ADR", exact=True).check()
    pagina.get_by_role("radio", name="Forte").check()
    expect(pagina.get_by_text("Configure o modelo em Configurações")).to_be_visible()
    pagina.get_by_role("button", name="Criar agente").click()

    expect(pagina.get_by_text(f"Agente {AGENTE} salvo.")).to_be_visible()
    item = pagina.locator(".item", has_text=AGENTE)
    expect(item).to_contain_text(
        "Nível forte · lê Mandates, Jira, Confluence (ARQ) · 1 skill fixa e escolhe sozinho"
        " · produz adr"
    )
    expect(item.get_by_role("link", name=f"Conversar com {AGENTE}")).to_have_attribute(
        "href", "#conversa/nova/1"
    )
    expect(item.get_by_role("button", name=f"Testar {AGENTE}")).to_be_enabled()

    item.get_by_role("link", name=f"Editar {AGENTE}").click()
    expect(pagina.get_by_role("heading", name=AGENTE)).to_be_visible()
    expect(pagina.get_by_role("link", name=f"Conversar com {AGENTE}")).to_be_visible()
    expect(pagina.get_by_role("checkbox", name="ARQ · Arquitetura")).to_be_checked()
    expect(pagina.get_by_role("checkbox", name=SKILL)).to_be_checked()

    pagina.goto(f"{endereco}/#skills")
    expect(pagina.get_by_text("Fixa em 1 agente")).to_be_visible()
    pagina.get_by_role("button", name=f"Editar {SKILL}").click()
    dialogo = pagina.get_by_role("dialog", name="Editar skill")
    dialogo.get_by_role("button", name="Excluir").click()
    dialogo.get_by_role("button", name="Sim, excluir").click()

    expect(dialogo.get_by_role("alert")).to_have_text(
        f"A skill “{SKILL}” é fixa no agente {AGENTE}. Tire a skill desse agente antes de excluir."
    )
    dialogo.get_by_role("button", name="Cancelar").last.click()
    expect(pagina.get_by_role("heading", name=SKILL)).to_be_visible()


def test_the_level_hint_names_the_model_that_serves_it(pagina, endereco):
    acesso = {"modo": "headless", "url_da_ponte": "http://192.168.80.1:8765", "token": "t"}
    assert pagina.request.put(f"{endereco}/api/configuracoes/modelo", data=acesso).ok

    pagina.goto(f"{endereco}/#agente")
    pagina.get_by_role("radio", name="Rápido").check()

    expect(pagina.get_by_text("Rápido usa “haiku” em Claude Code (headless).")).to_be_visible()
    expect(pagina.get_by_text("Configure o Atlassian em Configurações")).to_be_hidden()
    pagina.get_by_role("switch", name="Confluence").check()
    expect(pagina.get_by_text("Configure o Atlassian em Configurações")).to_be_visible()
