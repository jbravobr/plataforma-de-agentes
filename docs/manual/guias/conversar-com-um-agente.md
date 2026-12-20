# Conversar com um agente

Neste guia, você conversa com um agente fora de um workflow. No fim, você sabe enviar uma pergunta, ler de onde veio a resposta e ver os artefatos que o agente entregou.

Use a conversa para experimentar um agente ou para tirar uma dúvida com as fontes dele. Para revisar e entregar no Confluence e no Jira, use um workflow. Veja [Montar um workflow](montar-um-workflow.md).

## Antes de começar

- Tenha um agente cadastrado. Veja [Criar e testar um agente](criar-e-testar-um-agente.md).
- Tenha o modelo configurado. Veja [Configurar o modelo e a Atlassian](configurar-o-modelo-e-a-atlassian.md).
- Para o agente ler um card ou uma página, configure a Atlassian.

## Começar uma conversa

1. No menu, abra **Trabalhar → Conversa**. Em **Construir → Agentes**, o botão **Conversar** abre a mesma tela com o agente já escolhido.
2. Em **Agente**, escolha o agente. A linha abaixo diz o que ele lê, quais skills usa e o que produz, com a versão dele.
3. Escreva a pergunta no campo **Mensagem para** seguido do nome do agente. Para o agente ler um card, cite a chave, como `SEG-1042`.
4. Clique em **Enviar**. Ctrl+Enter também envia.

![Tela Trabalhar, Conversa, com o agente Curador de cards escolhido. O texto diz Nenhuma mensagem ainda. Escreva abaixo. Abaixo ficam o campo de mensagem, o botão Enviar e a lista Conversas anteriores, com a conversa #1.](../imagens/conversa-nova.png)

A conversa abre numa página própria. Enquanto o agente responde, a tela mostra o andamento, como "Lendo o card SEG-1042 no Jira". Enquanto isso, o botão **Enviar** fica desligado, e a tela diz "Espere a resposta para enviar outra mensagem."

Com o Claude Code (headless), a ponte atende uma resposta por vez. Se outra resposta está em curso, o andamento diz "Esperando outra resposta terminar: o Claude Code atende uma por vez."

## Ler o rastro

Sob cada resposta, a plataforma mostra de onde ela veio:

- **Skills**: as skills que o agente usou. Cada uma traz a marca "fixa" ou "escolhida". Nas escolhidas, o agente diz por que a escolheu.
- **Fontes lidas**: os mandates, os cards e as páginas que o agente abriu, com o tipo, o identificador e o título.
- **Não leu**: o que o agente pediu e não leu, com o motivo. O motivo pode ser um card que não existe, uma página fora dos espaços permitidos ou uma conta Atlassian não configurada.
- Uma linha de uso, como "Uso: N tokens de entrada e M de saída", com o custo quando o provedor informa.

![Conversa aberta com o agente Curador de cards, na versão 1, com a pergunta se o SEG-1042 está pronto para a próxima sprint. O texto A conversa usa esta versão do agente até o fim aparece sob o nome do agente. A resposta traz o rastro: a skill Pedidos de seguro auto marcada como escolhida e as Fontes lidas, que são o card do Jira, quatro mandates e duas páginas do Confluence. O texto da resposta começa com Não está pronto.](../imagens/conversa.png)

Use o rastro para conferir a resposta. Uma resposta sem a fonte que você esperava é um sinal para olhar **Não leu**.

## Receber um artefato

Se o cadastro do agente lista artefatos, peça um na conversa. O agente o entrega sob a resposta, na versão daquela entrega. Você vê o documento ou o diagrama na tela e baixa os arquivos que a lista traz sob ele.

A plataforma confere as citações do ADR e do relatório de curadoria. Na conversa, as fontes são os mandates vigentes, o que o agente leu ao responder e o que você escreveu.

Para aceitar o artefato e publicá-lo, dispare um workflow. A conversa não publica nada.

## Voltar a uma conversa

1. Em **Trabalhar → Conversa**, role até **Conversas anteriores**.
2. Clique na conversa. Cada linha mostra o número, o título, o agente, a versão dele, a quantidade de mensagens e a data.
3. Uma conversa com resposta em curso traz a marca **Respondendo**.

Para começar outra com o mesmo agente, clique em **Nova conversa com** seguido do nome do agente, no alto da conversa aberta.

## A conversa segue na versão em que começou

A conversa fica presa à versão do agente que a começou. A tela diz isso com "A conversa usa esta versão do agente até o fim."

Se você edita o agente depois, a conversa avisa que ele já está na versão N e que ela segue na versão M. Para usar a versão nova, clique em **Nova conversa com** seguido do nome do agente.

Se alguém exclui o agente, a conversa mostra "O agente foi excluído. A conversa fica só para leitura." Você ainda lê tudo, mas não envia mensagens.

## Quando a resposta falha

Um erro do modelo vira uma mensagem na conversa. A mensagem diz o que houve e o que fazer, como enviar a mensagem de novo. A [referência](../referencia.md#mensagens-da-conversa) lista as mensagens.

## O que aparece depois

- A conversa fica em **Conversas anteriores**, com o rastro de cada resposta.
- Cada artefato entregue fica na conversa, com os arquivos para baixar.

## Próximo guia

[Montar um workflow](montar-um-workflow.md).
