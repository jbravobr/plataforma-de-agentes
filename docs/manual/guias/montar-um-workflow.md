# Montar um workflow

Neste guia, você monta um workflow, a sequência de fases que a plataforma roda sobre um card. No fim, você tem um workflow pronto para disparar.

Cada fase tem um agente, uma instrução, os artefatos que ela entrega e, se você quiser, um portão. Um workflow tem de 1 a 20 fases.

## Antes de começar

- Cadastre os agentes que vão rodar as fases. Veja [Criar e testar um agente](criar-e-testar-um-agente.md). Um agente que está numa fase de um workflow não pode ser excluído.
- Decida o que cada fase entrega e que critério cada portão confere.

## Partir do modelo pronto

1. No menu, abra **Construir → Workflows**.
2. Clique em **Novo a partir do modelo**. Se a lista está vazia, o aviso "Nenhum workflow ainda" traz o botão **Usar este modelo**.
3. Confira o **Nome** e a **Descrição**. Se já existe um workflow com o nome do modelo, o nome novo ganha o sufixo "(cópia)".
4. Confira o agente de cada fase. A plataforma sugere um agente para cada uma. Onde nenhum serve, a fase mostra **Escolha o agente…**.
5. Clique em **Criar workflow**.

![Tela Construir, Workflows, com o workflow W1, Curadoria → Artefatos → Revisão. A trilha mostra três fases: 1 Curadoria com portão, 2 Artefatos e 3 Revisão com portão. Os botões do item são Disparar e Editar, e no alto ficam Novo a partir do modelo e Novo em branco.](../imagens/workflows.png)

O modelo **Curadoria → Artefatos → Revisão** traz três fases:

| Fase | O que o agente faz | Portão |
| --- | --- | --- |
| **Curadoria** | Lê o card, avalia se ele está pronto para virar solução e entrega o **Relatório de curadoria**. | Sim. O critério é "O card tem objetivo, critérios de aceite e volume esperado." |
| **Artefatos** | Propõe a solução e entrega o **ADR** e o **Diagrama de fluxo**. | Não. |
| **Revisão** | Confere o ADR e os diagramas contra o card, o direcionamento e os mandates. Registra como crítica cada ponto que não atende um mandate, e como pergunta cada par de regras que não vale junto. | Sim. O critério é "Os artefatos respeitam os mandates que se aplicam." |

A fase **Revisão** é trabalho de um agente. A sua revisão vem depois, em [Revisar uma execução](revisar-uma-execucao.md).

Na sugestão de agentes, a plataforma escolhe nas fases com artefatos o primeiro agente cujo cadastro lista todos os artefatos da fase. Na **Revisão**, escolhe o primeiro agente que lê Mandates e não entrega artefatos.

## Montar um workflow do zero

1. No menu, abra **Construir → Workflows**.
2. Clique em **Novo em branco**.
3. Preencha **Nome** e **Descrição**.
4. Clique em **Adicionar fase** e preencha a fase:
   - **Nome da fase**.
   - **Agente**. Escolha na lista.
   - **Instrução**. Diga o que o agente faz nesta fase.
   - **Artefatos esperados**. Marque **Relatório de curadoria**, **ADR**, **Diagrama de fluxo**, **Diagrama C4** ou **Diagrama de sequência**. O agente entrega esses artefatos mesmo que o cadastro dele não os liste, e a tela avisa quando é o caso.
   - **Portão**. Ligue a chave para a fase terminar com um veredito, e escreva o **Critério do portão**.
5. Repita para cada fase.
6. Clique em **Criar workflow**.

![Edição do workflow Curadoria → Artefatos → Revisão. No alto, a prévia mostra as três fases e quais terminam em portão. Abaixo ficam Nome, Descrição e a primeira fase, com o agente, a instrução, os artefatos esperados, a chave Portão ligada e os botões de subir, descer e Remover.](../imagens/workflow.png)

A prévia no alto da página mostra as fases em ordem, o agente de cada uma e a marca "Termina em portão".

## Mudar as fases

- **Adicionar fase** acrescenta uma fase no fim.
- Os botões **↑** e **↓** movem a fase para cima e para baixo.
- **Remover** tira a fase.
- **Recomeçar do modelo** troca as fases pelas do modelo pronto.

## Como o portão funciona

O portão dá um veredito no fim da fase, contra o critério que você escreveu: **Atende**, **Atende com ressalvas** ou **Não atende**.

O portão não para a execução. Um **Não atende** marca a execução, registra uma crítica e deixa as fases seguintes rodarem. Quando o agente termina a fase sem dar o veredito, a plataforma registra uma crítica e dá à fase o veredito **Sem veredito**. Esse veredito também marca a execução.

Os critérios do modelo pronto mostram o formato: uma frase que diz o que precisa ser verdade para a fase atender.

## Editar e excluir

1. Em **Construir → Workflows**, clique em **Editar** no workflow.
2. Mude o que quiser e clique em **Salvar**. Uma edição que muda algo gera uma versão nova. Se nada mudou, o aviso diz "Nada mudou, então nenhuma versão nova foi criada."
3. Para apagar, clique em **Excluir** e depois em **Sim, excluir**. A pergunta diz que as execuções feitas com o workflow continuam.

Uma execução usa a versão do workflow que você disparou e mostra o número dela.

## O que aparece depois

- Um aviso confirma, como em "Workflow Curadoria → Artefatos → Revisão salvo."
- A lista de **Construir → Workflows** mostra o workflow com o código, como `W1`, e a trilha das fases.
- O botão **Disparar** do workflow abre o diálogo de disparo. A página de edição tem o botão **Disparar este workflow**.

## Próximo guia

[Disparar e acompanhar uma execução](disparar-e-acompanhar-uma-execucao.md).
