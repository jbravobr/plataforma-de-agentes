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


def _ligacao(de: str, para: str, rotulo: str | None = None) -> dict:
    return {"de": de, "para": para, "rotulo": rotulo, "assincrona": False}


# Um fluxo feito para o roteamento do draw.io, fora de CASOS: ligações que pulam camadas, que
# voltam para trás (inclusive para a primeira camada), um laço no próprio nó, um cruzamento
# A->D e B->C entre duas linhas, um losango com três saídas e duas fronteiras com várias linhas.
EMARANHADO = {
    "tipo": "fluxo",
    "titulo": "Roteamento difícil",
    "direcao": "LR",
    "nos": [
        {"id": "IN", "rotulo": "Início", "forma": "inicio_fim"},
        {"id": "A", "rotulo": "Lê o arquivo", "forma": "processo"},
        {"id": "B", "rotulo": "Lê a API", "forma": "processo"},
        {"id": "C", "rotulo": "Fila de entrada", "forma": "fila"},
        {"id": "D", "rotulo": "Base de apoio", "forma": "banco"},
        {"id": "E", "rotulo": "Casou?", "forma": "decisao"},
        {"id": "F", "rotulo": "Grava", "forma": "processo"},
        {"id": "G", "rotulo": "Sistema de exceções", "forma": "externo"},
        {"id": "H", "rotulo": "Revisão manual", "forma": "processo"},
        {"id": "FIM", "rotulo": "Fim", "forma": "inicio_fim"},
    ],
    "ligacoes": [
        _ligacao("IN", "A"),
        _ligacao("IN", "B"),
        _ligacao("A", "C"),
        _ligacao("A", "D"),
        _ligacao("B", "C"),
        _ligacao("B", "D"),
        _ligacao("C", "E"),
        _ligacao("D", "E"),
        _ligacao("E", "F", "sim"),
        _ligacao("E", "G", "não"),
        _ligacao("E", "H", "talvez"),
        _ligacao("F", "FIM"),
        _ligacao("G", "FIM"),
        _ligacao("H", "FIM"),
        _ligacao("E", "A", "de novo"),
        _ligacao("F", "F", "repete"),
        _ligacao("IN", "FIM", "nada a fazer"),
        _ligacao("G", "IN", "recomeça"),
        _ligacao("A", "E", "atalho"),
        _ligacao("H", "C", "devolve"),
        _ligacao("B", "H", "direto"),
    ],
    "fronteiras": [
        {"id": "X", "rotulo": "Entrada", "membros": ["A", "B", "C", "D"]},
        {"id": "Y", "rotulo": "Saídas", "membros": ["F", "G", "H"]},
    ],
}
