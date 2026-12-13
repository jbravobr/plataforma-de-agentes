# Executar um fluxo de agentes e decidir as propostas

Um fluxo executa vários agentes, um depois do outro, sobre a mesma issue. O fluxo **Issue completa** confere a Definition of Ready, avalia a issue contra as regras de arquitetura, escreve o ADR, desenha os diagramas a partir do ADR e escreve o plano de DR. Cada publicação no Confluence para o fluxo até uma pessoa decidir.

Para aprovar as publicações, a sua conexão precisa permitir publicar no Confluence. Confira em [Conectar o Jira](conectar-o-jira.md).

## Disparar o fluxo

1. Clique em **Executar fluxo** no menu.
2. Em **Fluxo**, escolha o fluxo. A tela mostra a descrição e a lista dos passos, com a condição de cada um.
3. Em **Issue do Jira**, digite a chave da issue.
4. Se um passo tem opções, como os **Tipos de diagrama** do passo diagramas, ajuste as caixas. O que o fluxo usa no passo já vem marcado.
5. Clique em **Executar fluxo**.

![Página Executar fluxo: o Fluxo Issue completa com a descrição, a lista dos cinco passos destacada (dor, arquitetura com a condição de que a Definition of Ready dê Atende, adr, diagramas e dr), a Issue do Jira PSR-720 e o grupo Passo diagramas com C4 nível 1 e C4 nível 2 marcados.](../imagens/workflow-01-executar.png)

Se a chave não estiver no formato `PROJETO-número`, a execução não é criada, e a mensagem aparece abaixo do campo. Corrija a chave e clique de novo.

![Campo Issue do Jira com PSR-0 e, abaixo, a mensagem em vermelho A API recusou a chave: use o formato PROJETO-número, como PSR-431, seguida do detalhe técnico.](../imagens/workflow-02-chave-recusada.png)

## Acompanhar os passos

A página da execução do fluxo tem a seção **Passos**, na ordem do fluxo. Cada passo mostra a situação, o veredito ou a situação da proposta e o link para a execução própria dele.

Quando um passo abre uma proposta, o fluxo fica **Aguardando decisão**. O passo que espera fica em destaque, com o botão **Decidir a proposta do passo**.

![Execução do fluxo na PSR-720 com Situação Aguardando decisão, o aviso O passo adr abriu uma proposta de publicação no Confluence. O fluxo segue depois da decisão, e os Passos: dor e arquitetura Concluído com veredito Atende, adr Aguardando decisão em destaque com o botão Decidir a proposta do passo adr, e diagramas e dr Ainda não começou.](../imagens/workflow-03-espera-adr.png)

A página consulta o fluxo a cada 15 segundos enquanto ele espera. Uma decisão tomada em outra aba aparece sozinha.

## Decidir cada proposta

1. Clique em **Decidir a proposta do passo**.
2. Revise e aprove ou rejeite a proposta, como em [Gerar e publicar no Confluence](gerar-e-publicar-no-confluence.md#revisar-a-proposta-de-publicação).
3. Volte à execução do fluxo. O passo seguinte começa sozinho depois da decisão.
4. Repita para cada passo que abrir proposta.

Outra pessoa também pode decidir a proposta, pelo link dela. Ela precisa ler a issue e as páginas que o agente leu e ter a conexão que permite publicar.

Quando o último passo termina, a situação do fluxo é **Concluída**.

![Execução do fluxo concluída: dor e arquitetura Concluído com veredito Atende; adr, diagramas e dr Concluído com proposta Aplicada, cada um com os links Ver a execução do passo e Ver a proposta do passo.](../imagens/workflow-05-concluido.png)

## Abrir a execução de um passo

Clique em **Ver a execução do passo**. A execução do passo diz de que fluxo ela é, com o link **execução do fluxo** para voltar.

![Execução do passo dor na PSR-720, com a frase Passo dor da execução do fluxo e o link execução do fluxo destacado.](../imagens/workflow-04-execucao-do-passo.png)

Na página **Execuções**, o fluxo aparece com o tipo **Fluxo de agentes · Issue completa**. Cada passo aparece também como execução própria, com **passo X do fluxo** no tipo.

![Lista Minhas execuções com a linha Fluxo de agentes · Issue completa da PSR-720 destacada e, acima dela, as execuções dos passos dor, arquitetura, adr, diagramas e dr.](../imagens/workflow-06-lista.png)

## Entender um passo pulado

Um passo com condição só roda quando ela vale. No **Issue completa**, o passo arquitetura só roda quando o veredito do passo dor é **Atende**. Se a condição falha e o passo manda parar, os passos seguintes não rodam.

![Execução do fluxo na PSR-721: dor Concluído com veredito Não atende; arquitetura Pulado, com o Motivo só roda quando o veredito do passo dor é Atende, mas foi Não atende; adr, diagramas e dr Não rodou, com o Motivo que diz que o fluxo parou no passo arquitetura.](../imagens/workflow-07-passo-pulado.png)

Nesse caso, corrija a issue para atender à Definition of Ready e execute o fluxo de novo. O guia [Avaliar uma issue e dar feedback](avaliar-uma-issue-e-dar-feedback.md) mostra como ver o que a Definition of Ready achou.

A coluna **Se não der certo** do [catálogo](consultar-o-catalogo.md) diz o que cada passo faz quando não roda, falha ou não tem a proposta aplicada: **Para o fluxo** ou **Segue para o próximo passo**.
