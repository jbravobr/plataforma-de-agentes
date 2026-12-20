# Criar e testar um agente

Neste guia, você cria um agente e confere se ele responde. No fim, você tem um agente que lê as fontes certas, usa as skills certas e produz os artefatos que você quer.

Um agente tem instruções, fontes que pode ler, skills, artefatos que produz e um nível de modelo.

## Antes de começar

- Configure o modelo. Veja [Configurar o modelo e a Atlassian](configurar-o-modelo-e-a-atlassian.md).
- Cadastre os mandates e as skills que o agente vai usar. Veja [Cadastrar mandates e skills](cadastrar-mandates-e-skills.md).
- Para o agente ler o Jira e o Confluence, configure também a Atlassian.

## Criar o agente

1. No menu, abra **Construir → Agentes**.
2. Clique em **Novo agente**.
3. Em **Nome**, dê um nome ao agente.
4. Em **Descrição**, escreva o que o agente faz. Ela aparece na lista e ajuda a escolher o agente para cada fase de um workflow.
5. Em **Instruções**, escreva o papel do agente, o que ele lê, o que produz e como escreve.
6. Em **Fontes**, ligue o que o agente pode ler:
   - **Mandates**: todos os mandates vigentes.
   - **Jira**: o card da execução e os cards vinculados.
   - **Confluence**: só os espaços que você marcar na lista abaixo da chave.
7. Em **Skills**, decida como o agente usa as skills:
   - Marque em **Skills fixas** as que entram sempre.
   - Deixe ligada a chave **Escolher skills sozinho** para o agente avaliar as outras pela descrição a cada pedido.
8. Em **Artefatos**, marque o que o agente produz: **Relatório de curadoria**, **ADR**, **Diagrama de fluxo**, **Diagrama C4** ou **Diagrama de sequência**. Sem artefato, o agente só responde ou dá o veredito de um portão.
9. Em **Modelo**, escolha o nível **Rápido**, **Padrão** ou **Forte**. A dica abaixo diz qual modelo atende o nível, como "Forte usa “opus” em Claude Code (headless)."
10. Clique em **Criar agente**.

Um agente novo começa com **Mandates** e **Jira** ligados, **Confluence** desligado, **Escolher skills sozinho** ligado e o nível **Padrão**.

![Formulário de edição do agente Arquiteto de soluções, com os botões Conversar e Testar no alto. Em Fontes, Mandates, Jira e Confluence estão ligados, e o espaço ARQ, Arquitetura, está marcado. A chave Escolher skills sozinho está ligada, e a skill Pedidos de seguro auto não está fixa. Em Artefatos, ADR e Diagrama de fluxo estão marcados. O nível do modelo é Forte. Os botões no pé são Salvar, Cancelar e Excluir.](../imagens/agente.png)

Se você liga o **Confluence**, marque ao menos um espaço. A lista vem da conta que você configurou. Sem a Atlassian configurada, a tela avisa e não lista espaços.

## Ver os agentes cadastrados

A lista de **Construir → Agentes** numera os agentes a partir de 1. Cada agente mostra um resumo do que lê e produz. Um exemplo é "Nível forte · lê Mandates, Jira, Confluence (ARQ) · 0 skills fixas e escolhe sozinho · produz relatório de curadoria". Um agente sem artefato mostra "produz só o veredito".

![Tela Construir, Agentes, com três agentes numerados de 1 a 3: Curador de cards, Arquiteto de soluções e Revisor de mandates. Cada linha resume o nível e as fontes do agente e traz os botões Conversar, Testar e Editar. O botão Novo agente fica no alto da página.](../imagens/agentes.png)

## Testar o agente

1. Em **Construir → Agentes**, clique em **Testar** no agente. A página de edição do agente tem o mesmo botão.
2. Espere a resposta. O diálogo **Testar** faz uma pergunta curta e fixa ao agente, com o mesmo modelo, as mesmas fontes e as mesmas skills. Nada é publicado.
3. Leia a resposta e o rastro. O rastro mostra as skills usadas, as fontes lidas e o que o agente não leu. Veja [Conversar com um agente](conversar-com-um-agente.md#ler-o-rastro).
4. Para continuar a conversa, clique em **Abrir como conversa**. Para sair, clique em **Fechar**.

O teste vira uma conversa e fica em **Conversas anteriores**.

## Mudar ou excluir um agente

Para mudar, clique em **Editar** na lista, ajuste os campos e clique em **Salvar**. Cada edição que muda algo gera uma versão nova do agente. Uma conversa que já começou segue na versão antiga. Veja [Conversar com um agente](conversar-com-um-agente.md#a-conversa-segue-na-versão-em-que-começou).

Para excluir, clique em **Editar**, depois em **Excluir** e em **Sim, excluir**. A exclusão apaga o agente e o histórico dele e não se desfaz. A plataforma recusa a exclusão de um agente que está numa fase de um workflow. Tire o agente das fases desse workflow e exclua de novo.

## O que aparece depois

- O agente aparece na lista, com o número dele.
- O agente aparece na escolha de **Agente** das conversas e das fases dos workflows.
- O teste mostra a resposta e o rastro.

## Próximo guia

[Conversar com um agente](conversar-com-um-agente.md).
