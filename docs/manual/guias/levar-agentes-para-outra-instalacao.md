# Levar agentes para outra instalação

Neste guia, você exporta agentes, skills e workflows para um arquivo e importa esse arquivo em outra instalação. No fim, a outra instalação tem os mesmos agentes, skills e workflows.

Use o pacote para passar o seu trabalho a um colega ou para trazer o de um colega. O pacote nunca leva mandates, configurações nem segredos.

## Antes de começar

- Tenha ao menos um agente, uma skill ou um workflow cadastrado na instalação de origem.
- Na instalação de destino, cadastre os mandates à mão. Os agentes que leem Mandates passam a ler os da instalação de destino.
- Tenha o arquivo `pacote-agentes-AAAA-MM-DD.json` em mãos para importar. O limite é de 1 MB.

## Exportar um pacote

1. No menu, abra **Configurações → Pacotes**.
2. Em **Exportar**, confira as listas **Agentes**, **Skills** e **Workflows**. Tudo começa marcado. Desmarque o que você não quer levar.
3. Clique em **Exportar pacote**.

![Seção Exportar da tela Configurações, Pacotes. As listas de Agentes, Skills e Workflows estão marcadas. Abaixo do botão Exportar pacote, o resultado diz que o arquivo pacote-agentes-2026-12-20.json foi baixado, com 3 agentes, 1 skill e 1 workflow.](../imagens/pacotes-exportar.png)

O navegador baixa o arquivo `pacote-agentes-AAAA-MM-DD.json`, com a data do dia. A tela mostra o nome do arquivo, quantos itens entraram e quais.

Um workflow leva junto os agentes das fases dele. Um agente leva junto as skills que ele fixa. A tela diz "Entraram junto porque são usados:" e lista o que veio por esse motivo.

## Importar um pacote

1. No menu, abra **Configurações → Pacotes**.
2. Em **Importar**, escolha o arquivo em **Arquivo do pacote**.
3. Leia a tabela. Cada linha traz o **Tipo**, o **Nome** e a **Situação**: **Novo** ou **Já existe**.
4. Para cada item que **Já existe**, escolha em **O que fazer**:
   - **Pular**: fica o que já existe. É a opção de partida.
   - **Substituir**: o item do pacote vira uma versão nova do que existe.
   - **Manter os dois**: o item do pacote entra com o sufixo "(importado)" no nome.
5. Clique em **Importar**. Para desistir, clique em **Cancelar**.

![Seção Importar da tela Configurações, Pacotes. O arquivo escolhido tem 5 itens, e todos aparecem como Já existe, com a opção Pular escolhida. Os botões são Importar e Cancelar.](../imagens/pacotes-importar.png)

Os itens **Novo** entram sem pergunta.

## O que aparece depois

Um aviso diz "Pacote importado:" e a quantidade de itens. A tabela **Resultado da importação** diz o que houve com cada item:

| Resultado | O que significa |
| --- | --- |
| Importado como X | O item é novo. X é o código dele. |
| Substituiu X com uma versão nova | O item existente ganhou uma versão. |
| Já era igual a X: nada mudou | O pacote trazia o mesmo conteúdo. |
| Pulado: ficou o que já existia | Você escolheu **Pular**. |
| Importado como "nome" (código) | Você escolheu **Manter os dois**. |

## Se a plataforma recusa o arquivo

A importação é tudo ou nada. Se um item é recusado, nenhum item entra. A tela mostra o motivo. Um exemplo é "Este arquivo não é um pacote da plataforma de agentes." A [referência](../referencia.md#mensagens-dos-pacotes) lista as mensagens.

## Próximo passo

Volte ao [índice do manual](../README.md#índice).
