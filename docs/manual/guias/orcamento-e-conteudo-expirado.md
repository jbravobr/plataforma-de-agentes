# Lidar com orçamento esgotado e conteúdo expirado

Este guia cobre duas situações em que a plataforma recusa ou esconde algo de propósito: o orçamento diário de um agente acabou, ou a retenção apagou o conteúdo de uma execução antiga.

## Quando o orçamento diário acabou

Cada agente tem um teto de gasto por dia com o modelo de linguagem. O assistente do Construtor tem o dele. Quando o gasto do dia chega ao teto, a plataforma recusa pedidos novos daquele agente com o aviso **Orçamento diário esgotado**.

![Formulário Executar agente com o Arquiteto de Soluções e a PSR-740, e o aviso vermelho destacado: Orçamento diário esgotado. O orçamento diário de solution_architect acabou: US$ 25.0000 gastos hoje (UTC), de um limite de US$ 20.0000 (valores provisórios). O teto de gasto vale por dia em UTC e zera à 0h UTC. O que já está na fila continua. Código budget_exceeded.](../imagens/limites-04-orcamento-esgotado.png)

Na imagem, o gasto de US$ 25 é de exemplo.

O aviso pode aparecer quando você:

- executa um agente
- executa um fluxo, se o orçamento de um dos agentes dos passos acabou
- pede uma proposta de correção
- executa um gabarito, que roda o agente uma vez por caso aceito
- manda uma mensagem ao Construtor

A plataforma conta também o que está pendente. Cada execução na fila, em andamento ou esperando decisão reserva uma parte do orçamento. Um pedido pode ser recusado antes de o gasto real chegar ao teto.

Para seguir:

1. Leia no aviso qual agente esgotou o orçamento.
2. Use outro agente, se ele resolve o seu caso.
3. Espere o orçamento zerar à 0h UTC, que é 21h no horário de Brasília. Depois, peça de novo.
4. Se o teto não basta para o trabalho do time, peça a quem opera a plataforma para revisá-lo.

O que já está na fila continua. Se o orçamento acaba no meio de uma execução, ela falha com **O orçamento diário do agente acabou no meio da execução**. Peça de novo depois que o orçamento zerar.

Os tetos atuais são provisórios. Na configuração atual, o Arquiteto de Soluções tem US$ 20 por dia, cada um dos outros agentes tem US$ 10, e o Construtor tem US$ 5.

## Quando o conteúdo de uma execução expirou

A plataforma guarda a cópia da issue, os achados e a linha do tempo por 90 dias depois do fim da execução. Depois, a retenção apaga esse conteúdo. O registro fica: a situação, o modelo e o uso de tokens.

A página da execução mostra o aviso **Conteúdo expirado pela retenção**, com a data, o que saiu e o que ficou.

![Execução da PSR-730, Avaliação, Situação Concluída, terminada 100 dias antes, com o aviso azul destacado: Conteúdo expirado pela retenção, com a data da limpeza. Saíram a cópia da issue lida do Jira, os achados e a linha do tempo. Ficam a situação, o modelo e o uso de tokens. Abaixo, a seção Propostas pedidas com a regra ARQ-021 e a proposta Aplicada no Jira.](../imagens/limites-01-execucao-expirada.png)

Se você pediu propostas de correção a partir da execução, a seção **Propostas pedidas** lista cada uma, com a regra, a situação e o link.

Na imagem, a execução foi posta 100 dias no passado para mostrar a retenção. As datas são de exemplo.

Na página **Execuções**, a coluna **Veredito** diz **expirado pela retenção**.

![Linha da lista de execuções da PSR-730, Arquiteto de Soluções, Avaliação, Concluída, com o veredito expirado pela retenção.](../imagens/limites-03-lista-com-expirada.png)

Uma proposta expirada perde o texto que o campo tinha quando ela abriu. Sem esse texto, ela não mostra mais as diferenças. Ficam o valor proposto, o código do conteúdo e a decisão.

![Proposta aplicada com o aviso Conteúdo expirado pela retenção: saiu o texto que o campo tinha quando a proposta foi aberta, por isso não há mais diferenças. Abaixo, a Justificativa do agente e o Valor proposto para o campo.](../imagens/limites-02-proposta-expirada.png)

Não há como recuperar o conteúdo expirado. Para ver os achados de novo:

1. Abra **Executar agente**.
2. Rode o mesmo agente na mesma issue.

A nova execução lê a issue como ela está hoje no Jira, não como estava na execução antiga.

Uma ação sobre conteúdo expirado é recusada com o aviso **Conteúdo expirado pela retenção** e o código `payload_expired`. Rode a avaliação de novo e repita a ação na execução nova.

Os gabaritos e os pedidos ao Construtor não expiram.
