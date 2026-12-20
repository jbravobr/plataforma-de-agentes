# Disparar e acompanhar uma execução

Neste guia, você dispara um workflow sobre um card do Jira e acompanha a execução até ela esperar a sua revisão. No fim, você sabe ler cada parte da tela da execução.

Uma execução é um workflow rodando sobre um card. Os agentes seguem sozinhos até a última fase. O que eles não sabem vira suposição ou pergunta para você tratar na revisão.

## Antes de começar

- Tenha um workflow. Veja [Montar um workflow](montar-um-workflow.md).
- Tenha o modelo configurado. Veja [Configurar o modelo e a Atlassian](configurar-o-modelo-e-a-atlassian.md).
- Tenha a chave de um card do Jira, como `PSR-482`. Sem a Atlassian configurada, tenha o texto do card para colar.

## Disparar a execução

1. Clique em **Disparar workflow**. O botão fica em **Trabalhar → Início** e em **Trabalhar → Execuções**. Em **Construir → Workflows**, o botão **Disparar** de cada workflow abre o mesmo diálogo, com o workflow já escolhido.
2. Em **Workflow**, escolha o workflow.
3. Em **Card do Jira**, informe a chave do card, como `PSR-482`.
4. Se o diálogo mostra **Texto do card**, cole o texto do card. Isso acontece quando a Atlassian não está configurada. A primeira linha vira o título.
5. Em **Direcionamento**, escreva o que os agentes devem priorizar ou evitar. O campo é opcional, e o texto vai a todas as fases.
6. Clique em **Disparar**.

![Diálogo Disparar workflow sobre a tela de execuções. O workflow escolhido é Curadoria → Artefatos → Revisão, o card é SEG-1057 e o Direcionamento diz Use o RabbitMQ que já temos e, se der, um serviço só. O diálogo não mostra o campo Texto do card. Os botões são Disparar e Cancelar.](../imagens/disparar.png)

Se ainda não existe workflow, o diálogo diz "Nenhum workflow ainda. Crie o primeiro em Workflows."

Um aviso diz "Execução #N disparada sobre CHAVE." A tela abre a execução, que nasce em **Na fila**.

## Ler a tela da execução

A tela se atualiza sozinha enquanto a execução roda. Do alto para baixo, ela mostra:

- **O cabeçalho**: o número da execução, o card, o workflow com a versão, o estado e o início. Quando um portão deu **Não atende** ou **Sem veredito**, a marca **Marcada por um portão** aparece ao lado do estado. O custo aparece quando o provedor informa.
- **Direcionamento do arquiteto**: o texto que você escreveu no disparo, se escreveu.
- **Fases**: cada fase com o agente, o estado e, nas fases com portão, o veredito e o motivo.
- **Suposições, críticas e perguntas**: o que os agentes registraram, agrupado por tipo. Cada item tem um código, como `S1`, `C1` ou `P1`. Uma pergunta traz a marca **Esperando você**.
- **Fontes consultadas**: o que os agentes leram no Jira, no Confluence e nos Mandates, com o nome de quem leu.
- **Artefatos**: a versão mais nova de cada artefato entregue, com a fase que o entregou.
- **Diário da atividade**: o que aconteceu, na ordem, com a hora. Enquanto a execução roda, uma linha **Trabalhando** no fim mostra o passo atual.

![Execução número 3 do card SEG-1042 em andamento e marcada por um portão. A trilha de Fases mostra a Curadoria concluída com o portão Não atende, os Artefatos em Rodando agora e a Revisão na fila. Abaixo, as Suposições S1 e S2 e as Fontes consultadas do Jira e do Confluence.](../imagens/execucao-rodando.png)

Os estados da fase são **Na fila**, **Rodando agora**, **Concluída**, **Parou aqui** e **Interrompida**. Os vereditos do portão são **Atende**, **Atende com ressalvas**, **Não atende** e **Sem veredito**. A [referência](../referencia.md#estados-da-execução) explica cada um.

![Diário da atividade de uma execução. Cada linha traz a hora e quem agiu, a Plataforma ou o Curador de cards, com o texto do que aconteceu.](../imagens/execucao-diario.png)

A execução não para para esperar resposta. Você responde às perguntas na revisão, depois da última fase.

## Ver todas as execuções

1. No menu, abra **Trabalhar → Execuções**.
2. Leia a tabela. Cada linha traz a execução, o card, o workflow, a fase, o estado e o início.
3. Para estreitar a lista, clique em um filtro:
   - **Todas**.
   - **Em andamento**: as execuções **Na fila** e **Em andamento**.
   - **Aguardando você**: as que esperam a revisão ou a entrega.
   - **Paradas**: as que **Falhou** ou **Interrompida**.
   - **Entregues**.
4. Clique no número da execução para abri-la.

![Tela Trabalhar, Execuções, com os filtros Todas 4, Em andamento 1, Aguardando você 2, Paradas 1 e Entregues 0. Abaixo, a tabela lista as quatro execuções com card, workflow, fase, estado e início. O menu mostra um contador ao lado de Execuções.](../imagens/execucoes.png)

O número ao lado de **Execuções** no menu conta as execuções em **Aguardando você** e **Pronta para entregar**. O filtro **Aguardando você** conta também as que estão em **Em ajuste**, **Confrontando as regras** e **Entregando**. Por isso os dois números podem diferir.

O **Início** reúne o que importa: **Aguardando você** vem primeiro, depois **Paradas**, se houver, e **Em andamento**. Clicar numa execução de **Aguardando você** abre direto a revisão.

![Tela Trabalhar, Início, em tema claro. As seções são Aguardando você, Paradas e Em andamento, cada uma com a contagem. No alto ficam os botões Disparar workflow e Conversar com agente.](../imagens/inicio.png)

## O que aparece depois

1. A execução passa de **Na fila** para **Em andamento** e roda as fases em ordem.
2. Depois da última fase, a plataforma confronta as regras. A execução continua **Em andamento** até o confronto acabar.
3. Quando o confronto acaba, a execução passa a **Aguardando você**. A tela mostra o botão **Revisar agora**, com a contagem de perguntas e choques de regras entre parênteses.

Se a execução passa a **Falhou** ou **Interrompida**, veja [Quando a execução para](quando-a-execucao-para.md).

## Próximo guia

[Revisar uma execução](revisar-uma-execucao.md).
