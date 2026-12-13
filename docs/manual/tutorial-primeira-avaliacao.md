# Sua primeira avaliação de uma issue

Neste tutorial, você pede ao agente Arquiteto de Soluções que avalie uma Story do Jira. No fim, você terá uma execução concluída, saberá ler o veredito e os achados e terá registrado a sua opinião sobre um achado.

A avaliação só lê a issue. Nada é escrito no Jira.

## Antes de começar

Você precisa de duas coisas:

- Estar dentro da plataforma. O [índice](README.md#entrar-na-plataforma) mostra como entrar.
- Ter o Jira conectado. Se a página **Jira** diz **Não conectado**, siga [Conectar o Jira](guias/conectar-o-jira.md) antes.

Escolha uma Story do seu projeto que você consegue abrir no Jira. As imagens usam a PSR-700, uma Story de exemplo chamada "Gerar o relatório de vendas em lote noturno".

## Passo 1: abra o formulário de execução

Clique em **Executar agente** no menu.

A página **Executar agente** abre com um formulário de dois campos: **Agente** e **Issue do Jira**.

![Página Executar agente com o campo Agente mostrando Redator de ADR, o campo Issue do Jira vazio e o botão Executar.](imagens/tutorial-01-formulario-vazio.png)

O campo **Agente** já vem com o primeiro agente da lista. Ele ainda não é o que você quer.

## Passo 2: escolha o agente e a issue

1. Em **Agente**, escolha **Arquiteto de Soluções**.
2. Em **Issue do Jira**, digite a chave da sua Story, como `PSR-700`.
3. Clique em **Executar**.

Abaixo do campo **Agente**, a tela descreve o agente escolhido. O subtítulo da página diz que a avaliação só lê a issue.

![Formulário preenchido: Agente Arquiteto de Soluções, Issue do Jira PSR-700 e o botão Executar, os três destacados.](imagens/tutorial-02-formulario-preenchido.png)

## Passo 3: acompanhe a execução

Depois do clique, a plataforma abre a página da execução. O título é **Execução · PSR-700**, com a chave que você digitou.

A **Situação** começa em **Na fila**, passa a **Em andamento** e termina em **Concluída**. Você não precisa recarregar a página: ela se atualiza sozinha enquanto a execução anda.

A **Linha do tempo** mostra cada etapa: a leitura da issue, a seleção das regras, a avaliação e a validação da evidência.

![Página da execução da PSR-700 com a Situação Concluída destacada e a Linha do tempo com sete eventos, de Entrou na fila até Concluída.](imagens/tutorial-03-execucao-concluida.png)

Se a situação virar **Falhou**, a página mostra um aviso vermelho com o motivo. A [referência](referencia.md#erros-de-execução) diz o que fazer em cada caso.

## Passo 4: leia o veredito geral

Role até a seção **Achados**. A primeira linha é o **Veredito geral**.

![Seção Achados com o Veredito geral Não atende destacado e dois cartões: a regra ARQ-014 com Atende e a regra ARQ-021 com Não atende.](imagens/tutorial-04-achados.png)

O veredito geral é **Não atende** quando ao menos uma regra obrigatória não é atendida. Na PSR-700, a regra ARQ-014 é atendida, e a ARQ-021, que é obrigatória, não é. O veredito geral fica **Não atende**.

## Passo 5: leia um achado

Cada cartão da seção **Achados** é o resultado de uma regra. Olhe o cartão da regra que não foi atendida.

![Cartão da regra ARQ-021 v2, Critérios de aceite verificáveis: o selo Não atende, a severidade Obrigatória, a justificativa termo vago e a evidência no campo Critérios de aceite, com a frase citada marcada em amarelo.](imagens/tutorial-05-achado-nao-atende.png)

O cartão tem, de cima para baixo:

1. A regra, com a versão que a avaliação usou, como **Regra ARQ-021 v2**, e o título dela. O link abre a regra.
2. O veredito da regra, como **Não atende**, e a severidade, **Obrigatória** ou **Orientação**.
3. A justificativa do agente. Na imagem, ela é curta porque o avaliador é de exemplo.
4. A **Evidência**: o campo da issue e o trecho que o agente citou, marcado em amarelo.

A plataforma confere que o trecho citado existe na issue. Um trecho que não existe não vira evidência.

## Passo 6: registre a sua opinião sobre um achado

No cartão da regra ARQ-014, clique em **Concordo**.

Os botões somem, e o cartão mostra **Você concordou com este achado.**

![Cartão da regra ARQ-014 com o selo Atende e a frase Você concordou com este achado, destacada.](imagens/tutorial-06-concordo.png)

O seu feedback fica registrado na execução. Você dá feedback uma vez por achado.

## Passo 7: encontre a execução de novo

Clique em **Execuções** no menu.

A página **Minhas execuções** abre com a sua avaliação no topo da lista, com a issue, o agente, o tipo **Avaliação**, a situação e o veredito.

![Página Minhas execuções com a linha da PSR-700 destacada: Arquiteto de Soluções, Avaliação, Concluída, Não atende.](imagens/tutorial-07-lista-de-execucoes.png)

Clique na chave da issue para voltar à execução.

## O que você fez

Você rodou um agente de avaliação sobre uma Story, leu o veredito geral e o achado de cada regra, e registrou feedback num achado. Nada foi escrito no Jira.

## Próximos passos

- Discorde de um achado e mande o caso para o gabarito: [Avaliar uma issue e dar feedback](guias/avaliar-uma-issue-e-dar-feedback.md).
- Peça ao agente uma correção para o achado **Não atende**: [Pedir e aprovar uma correção no Jira](guias/pedir-e-aprovar-uma-correcao-no-jira.md).
