# Quando a execução para

Neste guia, você descobre por que uma execução parou e a põe para andar de novo. No fim, você sabe a diferença entre **Falhou** e **Interrompida** e qual botão usar em cada caso.

A execução só para quando é impossível seguir. Um portão que dá **Não atende** não para a execução. Ele só a marca.

## Antes de começar

- Tenha uma execução em **Falhou** ou **Interrompida**. Para listá-las, use o filtro **Paradas** em **Trabalhar → Execuções**. A seção **Paradas** do **Início** mostra as mesmas.

## Descobrir por que a execução parou

1. Abra a execução parada.
2. Leia o alerta no alto. Ele se chama **A execução parou** quando o estado é **Falhou**. Ele se chama **A execução foi interrompida** quando o estado é **Interrompida**.
3. Leia o motivo, logo abaixo do título do alerta.

| Estado | O que houve | O que fazer |
| --- | --- | --- |
| **Falhou** | Algo impediu a execução de seguir, como um card que não existe ou um modelo fora do ar. | Resolva o motivo e clique em **Disparar de novo**. |
| **Interrompida** | A plataforma reiniciou durante a execução. | Clique em **Retomar**. |

## Resolver uma execução que falhou

A execução passa a **Falhou** nestes casos:

- A plataforma não lê o card. Os motivos são estes:
  - Ele não existe no Jira.
  - A conta Atlassian não tem acesso a ele.
  - A Atlassian não está configurada, e você não colou o texto.
- O modelo não está configurado.
- O agente de uma fase foi excluído.
- O provedor do modelo falha. Se a falha pode passar, a plataforma tenta a fase até três vezes, com pausas de 2 e 6 segundos. Uma configuração incompleta do modelo não ganha nova tentativa.
- A plataforma tem um erro interno.

![Execução 4 do card SEG-9999 em estado Falhou. O alerta A execução parou diz que o card SEG-9999 não existe no Jira, ou que a conta não tem acesso a ele. O botão Disparar de novo fica no alto. Um aviso confirma que a execução 4 foi disparada sobre SEG-9999.](../imagens/execucao-falhou.png)

1. Resolva o motivo que o alerta mostra. Por exemplo, corrija a chave do card, configure o modelo ou troque o agente excluído no workflow.
2. Clique em **Disparar de novo**. O diálogo abre com o mesmo workflow e a mesma chave de card.
3. Se você colou o texto do card, cole o texto de novo.
4. Clique em **Disparar**.

A execução nova usa a versão atual do workflow e roda todas as fases. A execução que falhou continua na lista.

Para cada motivo, a [referência](../referencia.md#mensagens-da-execução) traz a mensagem exata e o que fazer.

## Retomar uma execução interrompida

Quando a plataforma reinicia, uma execução em **Na fila** ou **Em andamento** passa a **Interrompida**. O alerta **A execução foi interrompida** diz o motivo.

1. Abra a execução.
2. Clique em **Retomar**.

![Execução 3 em estado Interrompida e marcada por um portão. Os botões Retomar e Disparar de novo ficam no alto da página. O alerta A execução foi interrompida explica que a plataforma reiniciou durante a execução e que retomar segue da fase que parou. Nas Fases, a Curadoria está Concluída, com o portão Não atende, e a fase Artefatos está Interrompida.](../imagens/execucao-interrompida.png)

A execução passa a **Em andamento**, e a tela volta a se atualizar sozinha. Um aviso diz "Execução #N retomada."

- As fases **Concluída** ficam como estão. O modelo não roda de novo para elas.
- A fase que parou volta para a fila e roda de novo. Os registros e os artefatos que ela já tinha ficam.
- Se a plataforma reiniciou durante o confronto das fases, a retomada confronta de novo.
- A execução guarda o texto do card que leu, e a retomada usa esse texto.

**Retomar** só aparece numa execução **Interrompida**. Numa execução **Falhou**, use **Disparar de novo**.

### Quando a plataforma recusa a retomada

A execução continua **Interrompida**, e o alerta mostra o motivo. Os motivos são:

- O agente de uma fase que ainda falta foi excluído. Edite o workflow para pôr outro agente nessa fase e clique em **Disparar de novo**.
- Você colou o texto do card, e a plataforma reiniciou antes de guardá-lo. Clique em **Disparar de novo** e cole o texto.
- A execução já não está **Interrompida**. A mensagem pede para atualizar a tela.

Um workflow excluído não impede a retomada, porque a execução guarda as fases da versão que você disparou.

## Quando a plataforma reinicia na revisão ou na entrega

**Retomar** vale só antes da revisão. Depois dela, a plataforma volta a execução ao estado anterior:

- Se reiniciou durante um ajuste, o artefato volta para decidir. A revisão mostra **O último pedido não saiu**. Peça o ajuste de novo.
- Se reiniciou durante o confronto pedido na revisão, a execução volta a **Aguardando você**, com o mesmo alerta. Peça o confronto de novo.
- Se reiniciou durante a entrega, a execução volta a **Pronta para entregar**, ou fica **Entregue** quando tudo já tinha saído. Confira o que saiu e repita o que falta.

## O que aparece depois

- Depois de **Retomar**, a execução volta a **Em andamento** e segue até a revisão.
- Depois de **Disparar de novo**, uma execução nova nasce em **Na fila**.

## Próximo guia

[Levar agentes para outra instalação](levar-agentes-para-outra-instalacao.md).
