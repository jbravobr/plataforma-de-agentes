# Avaliar uma issue e dar feedback

Use este guia para rodar um agente de avaliação e dizer se você concorda com cada achado. Quando você discorda, a issue vira um caso proposto no gabarito do agente. Os responsáveis pelo gabarito usam o caso para medir o agente.

Na primeira vez, faça antes o tutorial [Sua primeira avaliação de uma issue](../tutorial-primeira-avaliacao.md).

## Rodar a avaliação

1. Clique em **Executar agente** no menu.
2. Em **Agente**, escolha um agente de avaliação:
   - **Arquiteto de Soluções** confere a issue contra as regras de arquitetura.
   - **Definition of Ready** confere se a Story está pronta para a sprint.
3. Em **Issue do Jira**, digite a chave da issue, como `PSR-701`.
4. Clique em **Executar**.
5. Espere a **Situação** chegar a **Concluída**. A página se atualiza sozinha.

Os agentes **Redator de ADR**, **Diagramas de arquitetura** e **Planejador de DR** são geradores, não avaliadores. Para eles, siga [Gerar e publicar no Confluence](gerar-e-publicar-no-confluence.md).

## Concordar com um achado

No cartão do achado, clique em **Concordo**. O cartão passa a mostrar **Você concordou com este achado.**

## Discordar de um achado

Discorde quando o veredito do agente está errado. Na imagem abaixo, o agente disse **Não atende** para a regra ARQ-014, mas a descrição da PSR-701 explica a motivação: a fila cai toda segunda-feira e atrasa as notificações.

![Cartão da regra ARQ-014 v3 com o selo Não atende, a justificativa nenhum marcador encontrado, a evidência no campo Descrição e o botão Discordo destacado.](../imagens/feedback-01-achado-discutivel.png)

1. No cartão do achado, clique em **Discordo**.
2. Em **Gabarito**, escolha o gabarito que vai receber o caso. A lista só mostra gabaritos do mesmo agente que cobrem a regra do achado.
3. Em **Veredito correto**, marque o veredito que o agente devia ter dado: **Atende**, **Não atende** ou **Inconclusivo**.
4. Em **Comentário**, escreva por que esse é o veredito correto. O comentário vira a justificativa do seu rótulo no caso.
5. Leia o aviso **Compartilhamento**.
6. Clique em **Enviar discordância**.

![Diálogo Discordar do achado da regra ARQ-014 com o Gabarito Arquiteto de Soluções (smoke), o Veredito correto Atende marcado, o Comentário preenchido, o aviso amarelo de Compartilhamento e os botões Enviar discordância e Cancelar.](../imagens/feedback-02-discordo.png)

> **Cuidado:** ao enviar a discordância, a cópia da issue que o agente leu, com todos os campos, vira um caso proposto no gabarito. Todos os arquitetos passam a ver essa cópia. Não envie se a issue tem informação que não pode circular.

O cartão passa a dizer **Você discordou deste achado**, com o veredito que você deu e o link do caso proposto.

![Cartão da regra ARQ-014 com a frase destacada: Você discordou deste achado (veredito correto: Atende), seguida do link Caso proposto com o número do caso e do gabarito solution_architect-smoke.](../imagens/feedback-03-discordancia-registrada.png)

O número do caso na imagem é de exemplo. Cada caso recebe o seu.

Se a tela disser **Nenhum gabarito do agente cobre a regra**, peça a um responsável pelo gabarito para incluir a regra num gabarito do agente. O guia [Curar gabaritos e executar o gabarito](curar-gabaritos-e-executar-o-gabarito.md) mostra o que o responsável faz com o caso.

## Se a execução falhar

A página da execução mostra um aviso vermelho com o motivo e o código. Na imagem, a issue PSR-799 não existe.

![Página da execução da PSR-799 com Situação Falhou e o aviso vermelho Issue não encontrada: a issue não existe ou você não tem permissão para lê-la. Código issue_not_found.](../imagens/referencia-issue-nao-encontrada.png)

A [referência](../referencia.md#erros-de-execução) diz o que fazer para cada código.

Se o código for `llm_error`, abra a **Linha do tempo** da execução. O evento **Falhou** traz `motivo: …`. Um motivo que começa com `o claude travou`, `o claude falhou` ou `o claude foi encerrado` diz que o programa que a plataforma usa para consultar o modelo parou no meio da chamada. Peça a execução de novo. Se o erro se repetir, mande ao suporte o motivo e o **Identificador da execução**, que a seção seguinte mostra onde achar. A [referência](../referencia.md#motivos-de-uma-falha-do-modelo-de-linguagem) explica cada motivo.

## Ver os detalhes para suporte

No fim da página da execução, clique em **Detalhes para suporte**. A seção mostra o identificador da execução, o agente, as tentativas, o modelo, a versão do prompt, os tokens e a hora de início. Mande o **Identificador da execução** quando pedir ajuda.

![Seção Detalhes para suporte aberta, com Identificador da execução, Agente Arquiteto de Soluções, Tentativas 1, Modelo (alias) fake-heuristica, Versão do prompt heuristica-v1, Tokens vazio e Começou em.](../imagens/referencia-detalhes-para-suporte.png)

Na imagem, o modelo `fake-heuristica` é o avaliador de exemplo, que não gasta tokens.
