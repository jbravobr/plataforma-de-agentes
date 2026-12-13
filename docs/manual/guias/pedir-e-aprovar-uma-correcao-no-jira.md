# Pedir e aprovar uma correção no Jira

Use este guia quando um achado diz **Não atende** e você quer que o agente proponha um texto novo para o campo da issue. A plataforma só escreve no Jira depois que uma pessoa aprova a proposta.

Para aprovar, a sua conexão com o Jira precisa permitir escrita. Confira em [Conectar o Jira](conectar-o-jira.md).

## Pedir a proposta

1. Abra a execução da avaliação. O item **Execuções** do menu leva à lista dela.
2. No cartão do achado com **Não atende**, clique em **Propor correção**.

   ![Cartão da regra ARQ-021 v2 com o selo Não atende, a evidência no campo Critérios de aceite e o botão Propor correção destacado.](../imagens/correcao-01-propor.png)

   O botão só aparece em achado **Não atende** de uma execução **Concluída**, e só nos agentes que propõem correção.

3. Espere a nova execução chegar a **Aguardando decisão**. Ela é do tipo **Proposta de correção** e cita a regra e a execução de origem.

   ![Página da execução da proposta para a PSR-700: Proposta de correção, o link execução de origem, Situação Aguardando decisão, o aviso amarelo O agente abriu uma proposta de correção e ela espera uma decisão, o link Ver a proposta destacado e a Linha do tempo.](../imagens/correcao-02-execucao-da-proposta.png)

4. Clique em **Ver a proposta**.

A proposta também aparece na página **Início**, na seção **Esperando você**, com o botão **Decidir**.

## Revisar a proposta

A página da proposta mostra:

- A issue, a regra, o campo, a **Situação**, a data em que a proposta vence e o **Código do conteúdo**.
- A **Justificativa do agente**.
- **O que muda no campo**: as diferenças entre o valor atual e o valor proposto. A linha com **−** sai. A linha com **+** entra. A linha sem marcador fica.

![Página Proposta · PSR-700: Issue, Regra ARQ-021 v2, Campo, Situação Aguardando decisão, Vence em, Código do conteúdo; o aviso Nada foi escrito no Jira; a Justificativa do agente; as diferenças com duas linhas adicionadas; a seção Decisão com Aprovar e Rejeitar; e o Histórico.](../imagens/correcao-03-proposta.png)

Na imagem, o texto proposto é de exemplo. O proponente de exemplo só acrescenta ao campo um parágrafo que cita a regra.

## Aprovar

1. Leia as diferenças até o fim.
2. Na seção **Decisão**, confira o código do conteúdo. Aprovar vale só para o conteúdo que a tela mostra.
3. Clique em **Aprovar**.

![Diferenças do campo com 0 linhas removidas e 2 linhas adicionadas, e a seção Decisão com o texto sobre o código do conteúdo e o botão Aprovar destacado.](../imagens/correcao-04-diff-e-decisao.png)

A situação passa por **Aprovada** e **Escrevendo no Jira** e chega a **Aplicada no Jira**. A plataforma escreve com o seu acesso, e só se o campo ainda estiver como estava quando a proposta abriu.

![Proposta com a Situação Aplicada no Jira destacada, o aviso verde O Jira tem o valor aprovado, a seção Decisão registrada com Por você, Em e Aplicada em, e o Histórico com Aguardando decisão, Aprovada, Escrevendo no Jira e Aplicada no Jira.](../imagens/correcao-06-aplicada.png)

Na execução da avaliação, o achado passa a mostrar **Proposta de correção** com a situação e o link **Ver a proposta**.

![Cartão da regra ARQ-021 com a linha destacada Proposta de correção: Aplicada no Jira, Ver a proposta.](../imagens/correcao-07-achado-com-proposta.png)

Para conferir o efeito, rode a avaliação de novo. A nova execução lê o campo como ele está agora no Jira.

### Se a tela não mostra o botão Aprovar

A seção **Decisão** mostra um aviso quando a sua conexão só permite leitura. Clique em **Reconectar o Jira**, aceite a permissão de escrita e volte à proposta.

![Seção Decisão sem o botão Aprovar, com o aviso A sua conexão com o Jira só permite leitura, então você não pode aprovar, o link Reconectar o Jira e o botão Rejeitar.](../imagens/correcao-05-sem-escrita.png)

## Rejeitar

1. Na seção **Decisão**, clique em **Rejeitar**.
2. Em **Nota**, diga por que a proposta não serve. A nota fica registrada na proposta.
3. Clique em **Rejeitar proposta**.

![Diálogo Rejeitar a proposta com o campo Nota preenchido e os botões Rejeitar proposta e Cancelar.](../imagens/correcao-08-rejeitar.png)

A situação passa a **Rejeitada**, e nada é escrito no Jira. A execução da proposta termina como **Cancelada**.

![Proposta da PSR-702 com Situação Rejeitada, o aviso Rejeitada. Nada foi escrito no Jira e a Decisão registrada com a nota.](../imagens/correcao-09-rejeitada.png)

## Se a proposta ficar Desatualizada

Quando alguém muda o campo no Jira depois que a proposta abriu, a plataforma não escreve. A proposta termina como **Desatualizada**.

![Proposta da PSR-702 com a Situação Desatualizada destacada e o aviso O campo mudou no Jira depois da proposta, então nada foi escrito. Rode a avaliação de novo e peça outra proposta.](../imagens/correcao-10-desatualizada.png)

1. Rode a avaliação da issue de novo.
2. No achado, clique em **Propor correção** outra vez.

A [referência](../referencia.md#situação-da-proposta) explica as outras situações, como **Vencida** e **Falhou**.

## Ver todas as suas propostas

Clique em **Propostas** no menu. A tabela lista as propostas que você pediu ou decidiu. Use o filtro **Situação** para ver só as que esperam decisão.

![Página Propostas com o filtro Situação em Todos e três correções de campo: PSR-702 Desatualizada, PSR-702 Rejeitada e PSR-700 Aplicada no Jira.](../imagens/correcao-11-lista-de-propostas.png)

Uma proposta vence 24 horas depois de aberta. A coluna **Vence em** mostra a hora.
