# Pedir ao Construtor um agente ou um fluxo

O Construtor transforma um pedido em português numa mudança nos arquivos de agentes e fluxos. O código chama o Construtor de `builder`. Ele recomenda a mudança, valida os arquivos e mostra as diferenças. Depois da sua aprovação, a plataforma abre o Pull Request no GitHub. A revisão e o merge ficam com uma pessoa, no GitHub. A plataforma nunca faz merge.

Quando o pedido precisa de uma capacidade que nenhuma habilidade tem, o Construtor propõe abrir uma solicitação de implementação (uma issue no GitHub) em vez de um PR.

## Fazer o pedido

1. Clique em **Construtor** no menu, na área **Construir**. A linha abaixo do título diz em que repositório e sobre que branch o Construtor abre os PRs.
2. Em **O que você quer?**, descreva o agente ou o fluxo. Diga que artefatos ele gera e em que issues roda.
3. Clique em **Pedir ao Construtor**.

![Página Construtor com a frase PRs em jbravobr/plataforma-de-agentes sobre fase-5_6/workflows, o campo O que você quer? com o exemplo, o botão Pedir ao Construtor e a seção Seus pedidos vazia.](../imagens/builder-01-pedir.png)

> **Cuidado:** não escreva token, chave nem senha na mensagem. O Construtor recusa a mensagem que tem um segredo e não guarda nada dela.

![Formulário do Construtor com uma mensagem que contém um token e o aviso vermelho Tire o segredo da mensagem: o Construtor não guarda nem envia token, chave ou senha. Código secret_in_message.](../imagens/builder-02-segredo-recusado.png)

## Responder quando o Construtor pede detalhes

A plataforma abre a página do pedido, com a **Conversa** e a **Recomendação**. Se a recomendação é **O Construtor precisa de mais detalhes**, responda em **Responder ao Construtor** e clique em **Enviar**.

![Página Pedido ao Construtor com Situação Rascunho, a Conversa com o pedido quero documentar melhor as Epics e a resposta do Construtor pedindo os artefatos, o campo Responder ao Construtor e a Recomendação O Construtor precisa de mais detalhes.](../imagens/builder-03-mais-detalhes.png)

Cada mensagem nova refaz o rascunho sobre a versão atual do branch base.

## Revisar o rascunho

Quando o Construtor entende o pedido, a página mostra três seções:

- **Recomendação**: o que ele recomenda, como **Criar um fluxo**, e por quê.
- **Validação**: o resultado de `agents check` e `workflows check` sobre os arquivos. Verde quer dizer sem problemas.
- **Diferenças contra o commit-base**: cada arquivo novo ou alterado, linha a linha.

![Seções Recomendação Criar um fluxo com a explicação, Validação em verde sem problemas sobre o commit-base, e Diferenças contra o commit-base com o arquivo novo workflows/adr_diagramas.toml.](../imagens/builder-05-validacao-e-diff.png)

Se a **Validação** acusar problemas, explique o ajuste em **Responder ao Construtor**. Não aprove um rascunho com problemas.

A página inteira do rascunho fica assim, com a conversa no alto e a aprovação no fim:

![Página do pedido que cria o fluxo adr_diagramas (ADR e diagramas), em Rascunho, com a Conversa de quatro mensagens, o campo Responder ao Construtor, a Recomendação, a Validação, as Diferenças contra o commit-base e a seção Aprovação com o botão Aprovar e abrir o PR.](../imagens/builder-04-rascunho.png)

## Aprovar e abrir o PR

1. Leia as diferenças até o fim.
2. Na seção **Aprovação**, confira o código do conteúdo. Aprovar vale só para estas diferenças sobre este commit-base.
3. Clique em **Aprovar e abrir o PR**.

![Seção Aprovação: Aprovar vale só para estas diferenças sobre este commit-base, com o código do conteúdo, e o botão Aprovar e abrir o PR destacado.](../imagens/builder-06-aprovacao.png)

A situação passa por **Aprovado** e **Abrindo no GitHub** e chega a **Aberto no GitHub**. O link do PR aparece no alto, no campo **Pull Request**, com o estado dele.

![Pedido que cria o fluxo adr_diagramas (ADR e diagramas), Situação Aberto no GitHub, Pull Request PR #1 destacado com o estado Aberto, o aviso de que a revisão e o merge são de uma pessoa no GitHub e o botão Atualizar o estado no GitHub.](../imagens/builder-07-pr-aberto.png)

Na imagem, o PR #1 foi aberto num GitHub simulado. O número é de exemplo.

Clique em **Atualizar o estado no GitHub** para ler de novo o estado do PR: **Aberto**, **Merged** ou **Fechado sem merge**.

Se a situação for **Base mudou**, o branch base andou antes de a branch do pedido existir, e nada foi escrito. Mande uma mensagem em **Responder ao Construtor** para refazer o rascunho sobre a base nova.

## Pedir uma habilidade que não existe

Quando o pedido precisa de uma habilidade nova, a recomendação é **Falta uma habilidade: abrir solicitação de implementação**. A tela mostra a **Habilidade proposta**, o **Propósito**, o **Efeito** e o **Contrato**.

![Recomendação Falta uma habilidade com a Habilidade proposta slack.message.post@1, o Propósito, o Efeito write e o Contrato; a Validação diz Nenhum arquivo para validar; e a seção Aprovação com o botão Aprovar e abrir a issue destacado.](../imagens/builder-08-skill-que-falta.png)

Clique em **Aprovar e abrir a issue**. A plataforma abre a solicitação de implementação no GitHub. Uma pessoa desenvolvedora implementa a habilidade. Depois, um agente pode usá-la.

## Ver os seus pedidos

A seção **Seus pedidos**, na página **Construtor**, lista cada pedido com a situação, o link no GitHub e a hora da última mudança.

![Seção Seus pedidos com dois pedidos: a solicitação de implementação da habilidade slack.message.post@1 em Rascunho, e o pedido que cria o fluxo adr_diagramas (ADR e diagramas) Aberto no GitHub com o PR #1.](../imagens/builder-09-pedidos.png)

Se a página disser **O Construtor está indisponível**, o servidor não tem o repositório ou o token do GitHub configurado. Avise quem opera a plataforma.
