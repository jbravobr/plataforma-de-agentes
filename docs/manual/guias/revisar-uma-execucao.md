# Revisar uma execução

Neste guia, você decide o que os agentes deixaram em aberto. No fim, todas as perguntas, os choques de regras e as críticas têm decisão, todos os artefatos estão aceitos, e a entrega abre.

Os agentes não escolhem por você. Quando duas regras se chocam, a revisão mostra os trechos e pede a sua decisão.

## Antes de começar

- Tenha uma execução em **Aguardando você**. Veja [Disparar e acompanhar uma execução](disparar-e-acompanhar-uma-execucao.md).
- Tenha à mão as respostas do negócio. Se você não sabe uma resposta, o guia mostra como deixar o item aberto.

## Abrir a revisão

1. Abra a execução e clique em **Revisar agora**. No **Início**, clicar numa execução de **Aguardando você** abre direto a revisão.
2. Olhe a barra de contadores no alto. Ela mostra quantos itens esperam você: choques de regras, perguntas sem resposta, críticas abertas, suposições para conferir e artefatos para decidir. O último bloco, **Entrega**, diz "abre no fim da revisão", "aberta" ou "feita".
3. Clique num contador para ir à seção dele.

![Início da revisão da execução 1, do card SEG-1042. A barra de contadores mostra 1 choque de regras, 9 perguntas sem resposta, 6 críticas abertas, 4 suposições para conferir, 3 artefatos para decidir e Entrega, que abre no fim da revisão. Abaixo começa a seção Regras que se chocam, com o item D1.](../imagens/revisao-topo.png)

As seções aparecem nesta ordem: **Regras que se chocam**, **Perguntas ao arquiteto**, **Críticas e portões**, **Suposições dos agentes**, **Artefatos**, **Confronto das regras** e **Entrega**. Uma seção sem itens não aparece.

Resolva as perguntas, os choques, as críticas e as suposições antes de aceitar os artefatos. Cada resposta entra no ADR e desfaz o aceite dele. Veja [O que desfaz um aceite](#o-que-desfaz-um-aceite).

## Responder às perguntas

As perguntas sem resposta vêm primeiro, agrupadas por fase.

1. Em **Perguntas ao arquiteto**, leia a pergunta. Ao lado do código, como `P1`, a tela diz quem a registrou.
2. Escreva a resposta em **Sua resposta**. Uma ou duas frases bastam.
3. Clique em **Registrar resposta**.

Um aviso diz "Resposta de P1 registrada. Ela entra no ADR." A pergunta passa para **Respondidas**. Para mudar uma resposta, clique em **Editar a resposta**.

![Seção Perguntas ao arquiteto. A Fase 1, Curadoria, mostra 4 esperando você. A pergunta P1 traz a marca Você não sabe. A pergunta P2 tem o campo Sua resposta e os botões Registrar resposta e Não sei.](../imagens/revisao-perguntas.png)

## Deixar um item aberto quando você não sabe

Use **Não sei** em uma pergunta, em um choque ou em uma crítica quando você não tem a resposta.

1. Clique em **Não sei**.
2. Leve o item a quem sabe.
3. Volte, escreva a resposta em **Sua resposta** e clique em **Registrar resposta**.

O item ganha a marca **Você não sabe** e continua aberto. Enquanto ele estiver aberto, a entrega não abre.

![Pergunta P1 com a marca Você não sabe. O texto diz Continua aberta e segura a entrega. Leve a quem sabe e registre a resposta aqui. O botão Não sei não aparece mais.](../imagens/revisao-nao-sei.png)

Se você escreve "não sei" em **Sua resposta** e clica em **Registrar resposta**, a plataforma trata como **Não sei**. O mesmo vale para "sem resposta", "a definir", "a confirmar", "a decidir" e para um ponto de interrogação sozinho.

## Decidir um choque de regras

Um choque é um par de trechos que dão respostas diferentes para o mesmo caso. Cada choque tem um código, como `D1`.

1. Em **Regras que se chocam**, leia os trechos lado a lado. Cada trecho diz de onde vem.
2. Leia o caso, que começa com **Um caso:**.
3. Escreva em **Sua resposta** qual regra vale.
4. Clique em **Registrar resposta**.

Se os trechos não se chocam, escreva o motivo em **Sua resposta** e clique em **Não há choque**.

![Item D1 de Regras que se chocam. Três trechos aparecem lado a lado, dois do ADR e um do diagrama de fluxo. Abaixo, o texto Um caso: descreve a situação em que eles dão respostas diferentes. O campo Sua resposta tem os botões Registrar resposta, Não há choque e Não sei.](../imagens/revisao-choque.png)

A plataforma acha sem o modelo os limites que não se completam no valor exato, como dois limites valendo em R$ 500 mil. Se o modelo achar que os trechos tratam de assuntos diferentes, o item continua aberto e traz essa leitura. Se a leitura estiver certa, clique em **Não há choque**.

## Decidir as críticas

1. Em **Críticas e portões**, leia o veredito de cada portão. A linha começa com "Portão da fase" e o nome da fase.
2. Em cada crítica aberta, escreva em **Sua resposta** o que vale e clique em **Registrar resposta**.
3. Se a crítica não muda nada, escreva o motivo e clique em **Não muda nada**.

O confronto também trata uma crítica quando acha o trecho de um artefato ou de uma decisão sua que a resolve. As críticas tratadas ficam recolhidas em "N críticas já tratadas".

Uma crítica da própria plataforma, como a de um portão que deu **Não atende**, só você resolve.

![Seção Críticas e portões. Dois portões aparecem com o veredito Não atende, o da fase Curadoria e o da fase Revisão, cada um com o motivo. Abaixo, a crítica C1 tem o campo Sua resposta e os botões Registrar resposta, Não muda nada e Não sei.](../imagens/revisao-criticas.png)

Em uma execução anterior ao confronto das regras, as críticas só avisam e não pedem decisão.

## Conferir as suposições

Uma suposição é o que o agente não sabia e supôs para seguir. Conferir não é obrigatório para entregar.

1. Em **Suposições dos agentes**, leia cada suposição.
2. Se ela está certa, clique em **Confirmar**.
3. Se ela está errada, clique em **Corrigir**, escreva em **O que vale** e clique em **Registrar a correção**.

Um aviso diz "Suposição S1 confirmada." ou "Suposição S1 corrigida." A suposição ganha a marca **Confirmada** ou **Corrigida**. A correção aparece em **Sua correção**.

![Seção Suposições dos agentes. A suposição S1 está em modo de correção, com o campo O que vale e os botões Registrar a correção e Cancelar. As suposições S2 e S3 mostram os botões Confirmar e Corrigir.](../imagens/revisao-suposicoes.png)

## Decidir os artefatos

1. Em **Artefatos**, escolha o artefato na lista à esquerda. Cada item mostra o tipo e a situação: **Para decidir**, **Refazendo** ou **Aceito**.
2. Leia a versão no visor. Num diagrama, as abas **Desenho**, **Fonte Mermaid** e **draw.io** mostram o mesmo diagrama em três formatos.
3. Clique em **Aceitar**, ou em **Pedir ajuste**.

![Seção Artefatos. A lista à esquerda traz o Relatório de curadoria, o ADR e o Diagrama de fluxo, todos Para decidir. O visor mostra o relatório de curadoria, com os botões Aceitar e Pedir ajuste acima do documento.](../imagens/revisao-artefatos.png)

![Visor de um diagrama de fluxo na revisão, com as abas Desenho, Fonte Mermaid e draw.io. A aba Desenho está aberta e mostra o diagrama desenhado.](../imagens/revisao-diagrama.png)

Ao abrir a revisão, o navegador desenha o PNG de cada diagrama. A seção **Entrega** diz "Gerando o PNG de" seguido do diagrama enquanto isso acontece. A publicação e o download esperam por ele.

### Pedir ajuste

1. Clique em **Pedir ajuste**.
2. Escreva em **O que ajustar** o que o agente deve mudar.
3. Clique em **Enviar o ajuste**.

O agente da fase que entregou o artefato o refaz com o seu comentário e as suas respostas. A execução passa a **Em ajuste**, e a revisão fica travada até a versão nova chegar. A versão nova aparece como "v2 para decidir", por exemplo.

![Formulário Pedir ajuste aberto sob o visor. O campo O que ajustar traz o texto Separe o que falta por quem responde: produto ou sinistros. Os botões são Enviar o ajuste e Cancelar.](../imagens/revisao-pedir-ajuste.png)

Se o ajuste não sai, a execução volta a **Aguardando você**, e o alerta **O último pedido não saiu** diz o motivo. Peça o ajuste de novo.

### O que desfaz um aceite

- Cada resposta, correção e conferência entra no ADR e desfaz o aceite dele.
- Um pedido de ajuste também desfaz o aceite do ADR.
- Uma versão nova de um ADR ou de um diagrama desfaz o aceite dos outros ADRs e diagramas. A curadoria continua aceita.
- O aceite vale só para a versão aceita. Uma versão nova volta a ficar para decidir.

Um ADR escrito antes das suas respostas não pode ser aceito, porque uma regra antiga pode continuar no texto. No lugar de **Aceitar**, o visor mostra **Atualizar com as respostas**, e o artefato ganha a marca **Falta atualizar**. Responda a tudo antes e atualize uma vez só.

Para pedir ajuste em um artefato aceito, clique antes em **Desfazer o aceite**.

## Confrontar as regras de novo

A plataforma confronta as regras no máximo duas vezes por execução. O primeiro confronto roda sozinho no fim das fases. O segundo roda antes da entrega, se algo mudou na revisão.

1. Termine de decidir o resto da revisão.
2. Em **Confronto das regras**, clique em **Confrontar as regras**.
3. Espere. A execução passa a **Confrontando as regras**, e a revisão fica travada. O confronto leva alguns minutos.

![Seção Confronto das regras. O texto diz Houve mudança depois da última comparação. Termine a revisão e compare de novo antes de entregar. O botão Confrontar as regras fica abaixo. A seção Entrega diz que a entrega abre quando a revisão terminar e que falta confrontar as regras de novo.](../imagens/revisao-confronto.png)

Se o confronto não sai, a execução volta a **Aguardando você**, com o alerta **O último pedido não saiu**. Peça de novo. Se foi o confronto do fim das fases que não saiu, o botão aparece de imediato.

Depois do segundo confronto, a plataforma não confronta o que você mudar. A tela avisa, e você confere o que mudou. Veja [por que o confronto roda no máximo duas vezes](../perguntas-frequentes.md#por-que-o-confronto-roda-no-máximo-duas-vezes).

## O que aparece depois

- A seção **Entrega** deixa de listar o que falta e mostra os destinos de entrega.
- A execução passa a **Pronta para entregar**.
- Se faltar algo, a seção **Entrega** lista cada pendência, como "Responder P2 e P3." ou "Decidir a crítica C1."

## Próximo guia

[Entregar no Confluence e no Jira](entregar-no-confluence-e-no-jira.md).
