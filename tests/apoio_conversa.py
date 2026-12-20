"""O que os testes de conversa pela API e pelo navegador repetem: os cadastros, o gateway falso
que chama ferramentas no formato OpenAI e a espera pela resposta."""

import json
import time

MAPA = {"rapido": "m-rapido", "padrao": "m-padrao", "forte": "m-forte"}
SITE = "https://acme.atlassian.net"
EMAIL = "ana@acme.com"

SKILL_FIXA = {
    "nome": "Critérios INVEST",
    "descricao": "Use para conferir se um card está pronto.",
    "instrucoes": "Confira os critérios INVEST do card.",
}
SKILL_DE_VOLUME = {
    "nome": "Estimativa de volume",
    "descricao": "Use quando o pedido falar de volume, pico ou carga.",
    "instrucoes": "Compare o pico com a média e diga a folga.",
}
SKILL_DE_OUTRA_COISA = {
    "nome": "Revisão de segurança",
    "descricao": "Use quando o pedido falar de autenticação ou segredos.",
    "instrucoes": "Procure segredo em código.",
}
MANDATE = {
    "titulo": "Eventos entre domínios só no Kafka",
    "categoria": "Integração",
    "texto": "Domínios diferentes trocam eventos pelo Kafka corporativo.",
}


def agente(
    nome="Curador de cards",
    *,
    mandates=False,
    jira=False,
    confluence=None,
    escolher=False,
    skills=(),
    nivel="rapido",
    instrucoes="Você é o curador de cards.",
    artefatos=(),
):
    return {
        "nome": nome,
        "descricao": "Lê o card e diz se está pronto.",
        "instrucoes": instrucoes,
        "fontes": {"mandates": mandates, "jira": jira, "confluence": confluence},
        "skills": list(skills),
        "escolher_skills": escolher,
        "artefatos": list(artefatos),
        "nivel": nivel,
    }


def criar(api, rota, conteudo):
    resposta = api.post(f"/api/{rota}", json={"conteudo": conteudo, "nota": ""})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()["numero"]


def usar_gateway(api, url, formato="openai"):
    corpo = {"modo": "gateway", "url": url, "chave": "sk-virtual-1", "formato": formato}
    resposta = api.put("/api/configuracoes/modelo", json={**corpo, "modelos": MAPA})
    assert resposta.status_code == 200, resposta.text


def usar_headless(api, url, token):
    corpo = {"modo": "headless", "url_da_ponte": url, "token": token}
    assert api.put("/api/configuracoes/modelo", json=corpo).status_code == 200


def usar_atlassian(api, atlassian):
    atlassian.conta()
    corpo = {"site": SITE, "email": EMAIL, "token": "token-atlassian"}
    assert api.put("/api/configuracoes/atlassian", json=corpo).status_code == 200


def chamadas(*pares, prompt=100, saida=20):
    """Um turno do gateway que chama ferramentas: pares (nome, argumentos)."""
    tool_calls = [
        {
            "id": f"t{n}",
            "type": "function",
            "function": {"name": nome, "arguments": json.dumps(argumentos)},
        }
        for n, (nome, argumentos) in enumerate(pares)
    ]
    message = {"role": "assistant", "content": None, "tool_calls": tool_calls}
    usage = {"prompt_tokens": prompt, "completion_tokens": saida}
    return {"choices": [{"message": message, "finish_reason": "tool_calls"}], "usage": usage}


def texto(conteudo, prompt=100, saida=20):
    message = {"role": "assistant", "content": conteudo}
    usage = {"prompt_tokens": prompt, "completion_tokens": saida}
    return {"choices": [{"message": message, "finish_reason": "stop"}], "usage": usage}


SEM_ACHADOS = texto(json.dumps({"divergencias": [], "limites": [], "criticas": []}))


def ate_o_mandate_12(api):
    for n in range(1, 13):
        criar(api, "mandates", {**MANDATE, "titulo": f"Regra {n}"})


def roteirizar(fake, *turnos):
    for turno in turnos:
        fake.reply(body=turno)


def esperar(api, id_, prazo=30.0):
    """A conversa quando a última mensagem sai de Pensando, como a tela faz."""
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        conversa = api.get(f"/api/conversas/{id_}").json()
        if conversa["mensagens"][-1]["tipo"] != "pensando":
            return conversa
        time.sleep(0.05)
    raise AssertionError(f"a conversa {id_} não terminou em {prazo:g} s")


def perguntar(api, numero, mensagem="O PSR-482 está pronto?"):
    resposta = api.post("/api/conversas", json={"agente": numero, "texto": mensagem})
    assert resposta.status_code == 201, resposta.text
    return esperar(api, resposta.json()["id"])


def corpos(fake):
    return [pedido["body"] for pedido in fake.requests]


def retornos(corpo):
    """O que as ferramentas devolveram ao modelo, na ordem, num pedido ao gateway OpenAI."""
    return [m["content"] for m in corpo["messages"] if m["role"] == "tool"]


def card(chave="PSR-482", resumo="Conciliação fora da janela noturna", descricao="Tirar a"):
    adf = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": f"{descricao} carga."}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "Pico de 1,2 milhão."}]},
        ],
    }
    comentario = {
        "author": {"displayName": "Bruno"},
        "created": "2026-12-01T10:00:00.000-0300",
        "body": {
            "type": "doc",
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": "E o DR?"}]}],
        },
    }
    vinculo = {
        "type": {"inward": "é bloqueado por", "outward": "bloqueia"},
        "outwardIssue": {"key": "PSR-455", "fields": {"summary": "Painel de exceções"}},
    }
    return {
        "key": chave,
        "fields": {
            "summary": resumo,
            "status": {"name": "Em análise"},
            "issuetype": {"name": "História"},
            "priority": {"name": "Alta"},
            "labels": ["conciliacao"],
            "description": adf,
            "comment": {"comments": [comentario]},
            "issuelinks": [vinculo],
        },
    }


def pagina_confluence(
    id_="123", espaco="ARQ", titulo="Padrões de mensageria", html="<p>Use o Kafka.</p>"
):
    return {
        "id": id_,
        "title": titulo,
        "space": {"key": espaco},
        "body": {"storage": {"value": html}},
    }
