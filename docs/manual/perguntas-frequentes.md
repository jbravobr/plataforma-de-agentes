# Perguntas frequentes

Esta página explica por que a plataforma se comporta de certas maneiras. Cada resposta diz o que a plataforma faz, o que isso muda para você e onde está o passo a passo. Para listas de estados e mensagens, veja a [referência](referencia.md).

## Por que a entrega está fechada?

A entrega abre só quando você decide tudo o que a revisão deixou em aberto. A seção **Entrega** lista o que falta, em frases como "Responder P2 e P3." ou "Aceitar" seguido do artefato.

![Seção Entrega fechada, na execução 1. A lista de pendências pede responder P2 a P9, decidir a divergência D1, decidir as críticas C1, C3 a C7, levar P1 a quem sabe porque você respondeu não sei, e aceitar o relatório de curadoria, o ADR e o diagrama de fluxo.](imagens/entrega-fechada.png)

Resolva cada frase na própria revisão. A [referência](referencia.md#pendências-da-entrega) diz o que fazer em cada uma. O guia [Revisar uma execução](guias/revisar-uma-execucao.md) mostra como.

## Por que não consigo aceitar o ADR?

O ADR que o agente escreveu antes das suas respostas pode manter no texto a regra antiga. Por isso a plataforma não deixa aceitá-lo. O artefato ganha a marca **Falta atualizar**, e o visor mostra **Atualizar com as respostas** no lugar de **Aceitar**.

Responda a tudo o que falta antes de clicar. Assim o agente refaz o ADR uma vez só. Depois aceite o ADR de novo.

## Por que o meu aceite sumiu?

Um aceite vale só para a versão aceita e para o que você tinha decidido até ali. A plataforma o desfaz nestes casos:

- Você respondeu, corrigiu ou conferiu algo. Isso entra no ADR e desfaz o aceite dele.
- Você pediu um ajuste ao ADR.
- Chegou uma versão nova de um ADR ou de um diagrama. Os outros ADRs e diagramas foram aceitos contra o texto antigo, então voltam a ficar para decidir.

O relatório de curadoria continua aceito.

## Por que o confronto roda no máximo duas vezes?

A plataforma confronta as regras duas vezes por execução. A primeira vez é no fim das fases. A segunda é antes da entrega, se algo mudou na revisão, e você a pede com **Confrontar as regras**.

![Seção Confronto das regras. O texto diz Houve mudança depois da última comparação. Termine a revisão e compare de novo antes de entregar. O botão Confrontar as regras fica abaixo. A seção Entrega diz que a entrega abre quando a revisão terminar e que falta confrontar as regras de novo.](imagens/revisao-confronto.png)

Depois do segundo confronto, a plataforma não confronta o que você mudar. A seção **Confronto das regras** avisa, e você confere o que mudou antes de entregar. Veja [Revisar uma execução](guias/revisar-uma-execucao.md#confrontar-as-regras-de-novo).

O confronto reduz as contradições caladas, mas não as elimina. Só os choques de limite numérico ou de data saem sem o modelo. Um choque de papel, de condição ou de termo depende de o modelo achá-lo.

## Por que a pergunta continua aberta depois que eu disse que não sei?

**Não sei** deixa o item aberto de propósito. Ele ganha a marca **Você não sabe** e segura a entrega. Leve o item a quem sabe e registre a resposta depois, em **Sua resposta**.

![Pergunta P1 com a marca Você não sabe. O texto diz Continua aberta e segura a entrega. Leve a quem sabe e registre a resposta aqui. O botão Não sei não aparece mais.](imagens/revisao-nao-sei.png)

O mesmo vale se você escreve "não sei" em **Sua resposta** e clica em **Registrar resposta**. A plataforma trata como **Não sei**. Ela faz o mesmo com "sem resposta", "a definir", "a confirmar", "a decidir" e com um ponto de interrogação sozinho.

## Por que a execução seguiu depois de um portão que não atendeu?

O portão não para a execução. Ele dá um veredito no fim da fase, marca a execução com **Marcada por um portão** e registra uma crítica. As fases seguintes rodam.

![Seção Críticas e portões. Dois portões aparecem com o veredito Não atende, o da fase Curadoria e o da fase Revisão, cada um com o motivo. Abaixo, a crítica C1 tem o campo Sua resposta e os botões Registrar resposta, Não muda nada e Não sei.](imagens/revisao-criticas.png)

A decisão fica com você. Na revisão, a seção **Críticas e portões** mostra o veredito e o motivo de cada portão. Veja [Montar um workflow](guias/montar-um-workflow.md#como-o-portão-funciona).

## Por que uma crítica da plataforma não se fecha sozinha?

Uma crítica da própria plataforma, como a do portão que deu **Não atende**, só você resolve. O confronto das regras não a fecha. Escreva sua decisão em **Sua resposta** e clique em **Registrar resposta**, ou em **Não muda nada** se ela não muda nada.

O confronto fecha a crítica de um agente quando acha o trecho de um artefato ou de uma decisão sua que a resolve. As críticas fechadas assim ficam em "N críticas já tratadas".

## Por que o botão de comentar no Jira está desligado?

O comentário no card leva o link da página do Confluence. Por isso você publica no Confluence primeiro. A tela diz "Publique no Confluence primeiro: o comentário leva o link da página."

## Por que a entrega da minha execução só oferece o download?

Você colou o texto do card no disparo, sem a conexão com a Atlassian. A execução não tem card no Jira para comentar nem página ligada a ele. A tela explica isso no alto da seção **Entrega**.

Para publicar e comentar, configure a Atlassian e dispare de novo. Veja [Configurar o modelo e a Atlassian](guias/configurar-o-modelo-e-a-atlassian.md).

## Por que a entrega diz que está gerando o PNG de um diagrama?

O Confluence não tem os apps de Mermaid nem de draw.io. Por isso cada diagrama vai como imagem PNG na página, com o `.drawio` e o texto Mermaid anexados.

O navegador desenha o PNG ao abrir a revisão. A publicação e o download esperam por ele. Deixe a revisão aberta até a mensagem sumir.

## Por que a minha conversa segue na versão antiga do agente?

A conversa fica presa à versão do agente que a começou. A tela diz "A conversa usa esta versão do agente até o fim."

Se você edita o agente depois, a conversa avisa que ele já está numa versão mais nova.

Para usar a versão nova, clique em **Nova conversa com** seguido do nome do agente. Veja [Conversar com um agente](guias/conversar-com-um-agente.md#a-conversa-segue-na-versão-em-que-começou).

## Por que a execução em andamento não mudou depois que editei o workflow?

Uma execução usa a versão do workflow que você disparou. A tela da execução mostra o número da versão. Para usar a versão nova, dispare de novo.

## Por que não consigo excluir um agente ou uma skill?

A plataforma recusa a exclusão de um item em uso:

- Um agente que está numa fase de um workflow. Tire o agente das fases desse workflow e exclua de novo.
- Uma skill que um agente fixa. Tire a skill desse agente e exclua de novo.

A mensagem diz qual workflow ou qual agente usa o item.

## Por que a minha execução ficou interrompida sem eu fazer nada?

A plataforma reiniciou durante a execução. Uma execução em **Na fila** ou **Em andamento** passa a **Interrompida** quando isso acontece. Clique em **Retomar** para seguir da fase que parou. As fases concluídas ficam como estão. Veja [Quando a execução para](guias/quando-a-execucao-para.md).

## Por que não aparece o botão de retomar numa execução que falhou?

![Execução 4 do card SEG-9999 em estado Falhou. O alerta A execução parou diz que o card SEG-9999 não existe no Jira, ou que a conta não tem acesso a ele. O botão Disparar de novo fica no alto. Um aviso confirma que a execução 4 foi disparada sobre SEG-9999.](imagens/execucao-falhou.png)

**Retomar** só aparece numa execução **Interrompida**. Uma execução **Falhou** parou por um motivo que você precisa resolver, como um card que não existe. Resolva o motivo e clique em **Disparar de novo**.

## Por que o número no menu não bate com o filtro das execuções que esperam você?

Os dois contam coisas diferentes. O número no menu conta as execuções em **Aguardando você** e **Pronta para entregar**. O filtro **Aguardando você** conta também as que estão em **Em ajuste**, **Confrontando as regras** e **Entregando**.

## Por que a plataforma pede o token de novo quando eu mudo a URL?

O segredo guardado só vale para o endereço em que você o guardou. Se você muda a URL da ponte, a URL do gateway ou o site da Atlassian, a tela pede o segredo de novo. Isso impede que um segredo vá para um endereço que você não escolheu.

A tela também nunca mostra um segredo guardado. Ela mostra **Guardado** e deixa trocar o valor. Veja [Segredos](../../README.md#segredos).

## Por que o navegador mostra um erro de host inválido?

A plataforma só atende os nomes `localhost` e `127.0.0.1`. Se você abre a plataforma por outro nome, o navegador mostra o texto `Invalid host header`, em inglês.

Abra `http://127.0.0.1:8000`. Para usar outro nome, quem instalou a plataforma define a variável `PLATAFORMA_HOSTS`. Veja [Instalar e subir](../../README.md#instalar-e-subir).

## Por que as críticas da minha execução antiga só avisam?

Uma execução que chegou à revisão antes de o confronto das regras existir não passa por ele. A revisão dela não exige o confronto, e as críticas dela só avisam. Dispare o workflow de novo para ter o confronto.

## O teste de conexão custa dinheiro?

Com o Claude Code (headless), o teste faz uma pergunta mínima ao modelo `haiku`, e cada teste custa centavos. Com o gateway, o teste chama só o nível rápido.
