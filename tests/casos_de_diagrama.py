"""Os casos de referência dos diagramas: a conciliação do PSR-482 do protótipo, nos três tipos.
Os testes puros conferem o texto gerado; o teste de navegador desenha cada um na tela. Um rótulo
de cada caso leva os caracteres que quebram o Mermaid: aspas, < >, # com ; e o ; sozinho."""

DIFICIL = 'Fila "liquidações" <RabbitMQ>; item #1;'

FLUXO = {
    "tipo": "fluxo",
    "titulo": "Conciliação por filas",
    "direcao": "LR",
    "nos": [
        {"id": "ADQ", "rotulo": "Adquirentes", "forma": "externo"},
        {"id": "ING", "rotulo": "Ingestão de liquidação", "forma": "processo"},
        {"id": "FILA", "rotulo": DIFICIL, "forma": "fila"},
        {"id": "CON", "rotulo": "Worker de conciliação", "forma": "processo"},
        {"id": "CASOU", "rotulo": "Casou com a transação?", "forma": "decisao"},
        {"id": "RAZ", "rotulo": "Razão de pagamentos", "forma": "banco"},
        {"id": "end", "rotulo": "Recebíveis", "forma": "externo"},
    ],
    "ligacoes": [
        {"de": "ADQ", "para": "ING", "rotulo": "arquivo de liquidação", "assincrona": False},
        {"de": "ING", "para": "FILA", "rotulo": "1 mensagem por linha", "assincrona": True},
        {"de": "FILA", "para": "CON", "rotulo": None, "assincrona": True},
        {"de": "CON", "para": "CASOU", "rotulo": None, "assincrona": False},
        {"de": "CASOU", "para": "RAZ", "rotulo": "sim", "assincrona": False},
        {"de": "CASOU", "para": "FILA", "rotulo": "não, de novo em 15 min", "assincrona": True},
        {"de": "RAZ", "para": "end", "rotulo": "PagamentoConciliado", "assincrona": True},
    ],
    "fronteiras": [
        {
            "id": "PAG",
            "rotulo": "Domínio de Pagamentos",
            "membros": ["ING", "FILA", "CON", "CASOU", "RAZ"],
        }
    ],
}

C4 = {
    "tipo": "c4",
    "titulo": "Contêineres da conciliação",
    "elementos": [
        {
            "id": "fin",
            "tipo": "pessoa",
            "rotulo": "Analista financeiro",
            "tecnologia": None,
            "descricao": "Trata as exceções",
        },
        {
            "id": "adq",
            "tipo": "sistema_externo",
            "rotulo": "Adquirentes",
            "tecnologia": None,
            "descricao": "Enviam o arquivo de liquidação",
        },
        {
            "id": "ing",
            "tipo": "conteiner",
            "rotulo": "Ingestão de liquidação",
            "tecnologia": "Java, Spring",
            "descricao": "Publica uma mensagem por linha",
        },
        {
            "id": "fila",
            "tipo": "fila",
            "rotulo": DIFICIL,
            "tecnologia": "RabbitMQ",
            "descricao": None,
        },
        {
            "id": "con",
            "tipo": "conteiner",
            "rotulo": "Worker de conciliação",
            "tecnologia": "Java, Spring",
            "descricao": "Casa liquidação e transação",
        },
        {
            "id": "raz",
            "tipo": "banco",
            "rotulo": "Razão de pagamentos",
            "tecnologia": "PostgreSQL",
            "descricao": None,
        },
        {
            "id": "rec",
            "tipo": "sistema_externo",
            "rotulo": "Recebíveis",
            "tecnologia": None,
            "descricao": "Consome PagamentoConciliado",
        },
    ],
    "relacoes": [
        {"de": "adq", "para": "ing", "rotulo": "Arquivo", "tecnologia": "SFTP"},
        {"de": "ing", "para": "fila", "rotulo": "Publica", "tecnologia": None},
        {"de": "fila", "para": "con", "rotulo": "Entrega", "tecnologia": "AMQP"},
        {"de": "con", "para": "raz", "rotulo": "Lê e grava", "tecnologia": None},
        {"de": "con", "para": "rec", "rotulo": "PagamentoConciliado", "tecnologia": "Kafka"},
        {"de": "fin", "para": "raz", "rotulo": "Consulta as exceções", "tecnologia": "HTTPS"},
    ],
    "fronteiras": [
        {"id": "pag", "rotulo": "Domínio de Pagamentos", "membros": ["ing", "fila", "con", "raz"]}
    ],
}

SEQUENCIA = {
    "tipo": "sequencia",
    "titulo": "Conciliação de uma linha",
    "participantes": [
        {"id": "ADQ", "rotulo": "Adquirente", "ator": False},
        {"id": "ING", "rotulo": "Ingestão", "ator": False},
        {"id": "FILA", "rotulo": "Fila conciliacao; RabbitMQ", "ator": False},
        {"id": "CON", "rotulo": "Worker de conciliação", "ator": False},
        {"id": "REC", "rotulo": "Recebíveis", "ator": False},
        {"id": "FIN", "rotulo": "Analista financeiro", "ator": True},
    ],
    "passos": [
        {
            "tipo": "mensagem",
            "de": "ADQ",
            "para": "ING",
            "texto": "arquivo de liquidação (SFTP)",
            "seta": "sincrona",
        },
        {"tipo": "mensagem", "de": "ING", "para": "FILA", "texto": DIFICIL, "seta": "assincrona"},
        {"tipo": "mensagem", "de": "ING", "para": "ADQ", "texto": "recebido", "seta": "resposta"},
        {
            "tipo": "bloco",
            "operador": "alt",
            "ramos": [
                {
                    "condicao": "casou com a transação",
                    "mensagens": [
                        {
                            "tipo": "mensagem",
                            "de": "CON",
                            "para": "CON",
                            "texto": "marca conciliada",
                            "seta": "sincrona",
                        },
                        {
                            "tipo": "mensagem",
                            "de": "CON",
                            "para": "REC",
                            "texto": "PagamentoConciliado",
                            "seta": "assincrona",
                        },
                    ],
                },
                {
                    "condicao": "divergência",
                    "mensagens": [
                        {
                            "tipo": "mensagem",
                            "de": "CON",
                            "para": "FIN",
                            "texto": "exceção no painel",
                            "seta": "assincrona",
                        }
                    ],
                },
            ],
        },
    ],
}

CASOS = {"fluxo": FLUXO, "c4": C4, "sequencia": SEQUENCIA}
