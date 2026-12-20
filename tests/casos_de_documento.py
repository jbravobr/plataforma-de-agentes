from datetime import UTC, datetime

from plataforma.cadastros import Cadastro, Mandate


def mandates_citados():
    return [
        Cadastro[Mandate](
            numero=numero,
            codigo=f"MAN-{numero:02d}",
            versao=1,
            em=datetime(2026, 12, 1, tzinfo=UTC),
            conteudo=Mandate(titulo=titulo, categoria="Integração", texto=texto),
        )
        for numero, titulo, texto in (
            (7, "Kafka entre domínios", "Domínios diferentes trocam eventos pelo Kafka."),
            (12, "Consumidor idempotente", "Todo consumidor de fila é idempotente."),
        )
    ]


ADR = {
    "tipo": "adr",
    "titulo": "Conciliação de pagamentos assíncrona por filas",
    "card": "PSR-482",
    "contexto": (
        "Hoje a conciliação roda em lote às 2h e lê 1,2 milhão de linhas.\n\n"
        "No fim do mês o lote passa de 4 horas e estoura a janela (PSR-455)."
    ),
    "direcionamentos": [
        "Priorize o RabbitMQ gerenciado que já temos em produção.",
        "O Financeiro continua vendo as exceções no painel atual.",
    ],
    "decisoes": [
        {
            "decisao": "Cada linha vira uma mensagem na fila.",
            "porque": "A fila tira a conciliação da janela noturna.",
            "mandates": [],
        },
        {
            "decisao": "O worker é idempotente.",
            "porque": "A fila entrega mais de uma vez.",
            "mandates": ["MAN-12"],
        },
    ],
    "suposicoes": [
        {
            "suposicao": "O pico de fim de mês é de 1,2 milhão de linhas.",
            "critica": "Na Black Friday o volume pode triplicar.",
        }
    ],
    "perguntas": [
        {
            "quem_perguntou": "arquiteto",
            "pergunta": "Por que não Kafka?",
            "resposta": "O time não opera Kafka em produção e o MAN-07 vale só entre domínios.",
        },
        {
            "quem_perguntou": "agente",
            "pergunta": "Qual pico a fila precisa aguentar?",
            "resposta": None,
        },
    ],
    "pendencias": ["Confirmar a retenção da DLQ com o time de plataforma."],
    "consequencias": ["O time de Pagamentos passa a operar fila e DLQ."],
}

MARKDOWN_DO_ADR = """# Conciliação de pagamentos assíncrona por filas

ADR · Proposto · card PSR-482 · versão 1

## Contexto do card

Hoje a conciliação roda em lote às 2h e lê 1,2 milhão de linhas.

No fim do mês o lote passa de 4 horas e estoura a janela (PSR-455).

## Direcionamentos do arquiteto

- Priorize o RabbitMQ gerenciado que já temos em produção.
- O Financeiro continua vendo as exceções no painel atual.

## Decisões

1. **Cada linha vira uma mensagem na fila.** Por quê: A fila tira a conciliação da janela noturna.
2. **O worker é idempotente.** Por quê: A fila entrega mais de uma vez. Mandates: MAN-12.

## Suposições do agente

- O pico de fim de mês é de 1,2 milhão de linhas.
  - Crítica: Na Black Friday o volume pode triplicar.

## Perguntas e respostas

- **Pergunta do arquiteto:** Por que não Kafka?
  - **Resposta do agente:** O time não opera Kafka em produção e o MAN-07 vale só entre domínios.
- **Pergunta do agente:** Qual pico a fila precisa aguentar?
  - _Sem resposta._

## Pendências

- Confirmar a retenção da DLQ com o time de plataforma.
- Responder à pergunta do agente: Qual pico a fila precisa aguentar?

## Consequências

- O time de Pagamentos passa a operar fila e DLQ.
"""

CURADORIA = {
    "tipo": "curadoria",
    "titulo": "Curadoria do PSR-482",
    "card": "PSR-482",
    "pedido": "Conciliar cada linha do arquivo assim que ele chega, por fila.",
    "criterios": [
        {
            "criterio": "Cada linha é conciliada em até 5 minutos.",
            "avaliacao": "Testável.",
        }
    ],
    "lacunas": ["O card não diz o pico de fim de mês."],
    "mandates": [{"codigo": "MAN-12", "motivo": "O consumidor da fila precisa ser idempotente."}],
    "suposicoes": [],
    "perguntas": [],
}

MARKDOWN_DA_CURADORIA = """# Curadoria do PSR-482

Relatório de curadoria · card PSR-482 · versão 3

## O que o card pede

Conciliar cada linha do arquivo assim que ele chega, por fila.

## Critérios de aceite

- Cada linha é conciliada em até 5 minutos. Avaliação: Testável.

## Lacunas

- O card não diz o pico de fim de mês.

## Mandates que se aplicam

- **MAN-12**: O consumidor da fila precisa ser idempotente.

## Suposições do agente

O agente não registrou suposições.

## Perguntas e respostas

Nenhuma pergunta registrada.
"""
