# Manual do usuário da plataforma de agentes

Este manual ensina a usar a plataforma de agentes pela web. Ele é para o arquiteto de soluções que cria agentes, regras e workflows e não escreve código.

![Tela Trabalhar, Início, em tema claro. As seções são Aguardando você, Paradas e Em andamento, cada uma com a contagem. No alto ficam os botões Disparar workflow e Conversar com agente.](imagens/inicio.png)

## O que a plataforma faz

A plataforma roda na sua máquina e atende um usuário por instalação. Você cria agentes, skills, mandates e workflows por formulários na web, sem editar arquivos de configuração.

Você dispara um workflow sobre um card do Jira. Os agentes leem o card, o Confluence e os mandates e produzem artefatos: relatório de curadoria, ADR e diagramas. Você revisa o que eles deixaram em aberto, e a plataforma entrega o resultado numa página do Confluence e num comentário do Jira.

Os agentes não escolhem por você. Quando duas regras se chocam ou um agente não sabe uma resposta, a plataforma pergunta, e a decisão é sua.

## Do card à entrega

1. Você dispara um workflow sobre um card do Jira.
2. Os agentes percorrem as fases do workflow. Cada fase pode terminar num portão, que dá um veredito sobre a fase.

   ![Execução número 3 do card SEG-1042 em andamento e marcada por um portão. A trilha de Fases mostra a Curadoria concluída com o portão Não atende, os Artefatos em Rodando agora e a Revisão na fila. Abaixo, as Suposições S1 e S2 e as Fontes consultadas do Jira e do Confluence.](imagens/execucao-rodando.png)

3. Depois da última fase, a plataforma confronta as regras e procura trechos que não valem juntos.
4. Você revisa. Responde às perguntas, decide os choques de regras e as críticas, confere as suposições e aceita cada artefato.

   ![Início da revisão da execução 1, do card SEG-1042. A barra de contadores mostra 1 choque de regras, 9 perguntas sem resposta, 6 críticas abertas, 4 suposições para conferir, 3 artefatos para decidir e Entrega, que abre no fim da revisão. Abaixo começa a seção Regras que se chocam, com o item D1.](imagens/revisao-topo.png)

5. Se algo mudou na revisão, a plataforma confronta as regras mais uma vez.
6. Você publica no Confluence, comenta no card do Jira e baixa os arquivos.

   ![Seção Entrega aberta, na execução 2. O bloco Publicar no Confluence mostra Espaço ARQ · Arquitetura, Página-pai na raiz do espaço e a lista do que vai para a página, com o botão Publicar. O bloco Comentar no card do Jira mostra o texto previsto e o botão Comentar em SEG-1057 desligado, com o aviso Publique no Confluence primeiro. O bloco Baixar os arquivos lista os cinco arquivos e o botão de download.](imagens/entrega-aberta.png)

## Na primeira vez

Siga esta ordem. Cada passo tem um guia.

1. Suba a plataforma. Veja [Instalar e subir](../../README.md#instalar-e-subir).
2. [Configure o modelo e a Atlassian](guias/configurar-o-modelo-e-a-atlassian.md).
3. [Cadastre mandates e skills](guias/cadastrar-mandates-e-skills.md).
4. [Crie e teste um agente](guias/criar-e-testar-um-agente.md). Se quiser, [converse com ele](guias/conversar-com-um-agente.md).
5. [Monte um workflow](guias/montar-um-workflow.md).
6. [Dispare e acompanhe uma execução](guias/disparar-e-acompanhar-uma-execucao.md).
7. [Revise a execução](guias/revisar-uma-execucao.md).
8. [Entregue no Confluence e no Jira](guias/entregar-no-confluence-e-no-jira.md).

Quando precisar, leia [Quando a execução para](guias/quando-a-execucao-para.md) e [Levar agentes para outra instalação](guias/levar-agentes-para-outra-instalacao.md).

## O menu

O menu fica à esquerda e tem três grupos.

| Grupo | Item | O que você faz | Guia |
| --- | --- | --- | --- |
| **Trabalhar** | **Início** | Vê o que espera por você, o que parou e o que está rodando. Dispara um workflow ou abre uma conversa. | [Disparar e acompanhar uma execução](guias/disparar-e-acompanhar-uma-execucao.md) |
| **Trabalhar** | **Conversa** | Conversa com um agente fora de um workflow. | [Conversar com um agente](guias/conversar-com-um-agente.md) |
| **Trabalhar** | **Execuções** | Lista as execuções, filtra por estado e abre a revisão. | [Disparar e acompanhar uma execução](guias/disparar-e-acompanhar-uma-execucao.md) |
| **Construir** | **Agentes** | Cria, testa, edita e exclui agentes. | [Criar e testar um agente](guias/criar-e-testar-um-agente.md) |
| **Construir** | **Skills** | Cria e edita as instruções que os agentes carregam. | [Cadastrar mandates e skills](guias/cadastrar-mandates-e-skills.md) |
| **Construir** | **Workflows** | Monta as fases e dispara um workflow. | [Montar um workflow](guias/montar-um-workflow.md) |
| **Construir** | **Mandates** | Cadastra as regras de arquitetura da casa. | [Cadastrar mandates e skills](guias/cadastrar-mandates-e-skills.md) |
| **Configurações** | **Modelo** | Escolhe como a plataforma chega ao modelo de linguagem. | [Configurar o modelo e a Atlassian](guias/configurar-o-modelo-e-a-atlassian.md) |
| **Configurações** | **Atlassian** | Liga a sua conta do Jira e do Confluence. | [Configurar o modelo e a Atlassian](guias/configurar-o-modelo-e-a-atlassian.md) |
| **Configurações** | **Pacotes** | Exporta e importa agentes, skills e workflows. | [Levar agentes para outra instalação](guias/levar-agentes-para-outra-instalacao.md) |

Ao lado de **Execuções**, um número mostra quantas execuções esperam por você. A revisão, a entrega e o detalhe de uma execução abrem a partir da lista de execuções, do **Início** e da própria execução. Eles não têm item no menu.

No fim do menu ficam o seletor de tema e o nome do modelo em uso: "Claude Code (headless)", "Gateway corporativo (LiteLLM)" com o formato, ou "Modelo não configurado".

## Conceitos

- **Mandate**: uma regra de arquitetura da casa, com título, categoria e texto. Os agentes leem os mandates e citam o código deles, como `MAN-02`.
- **Skill**: um texto de instruções que o agente carrega quando o pedido pede. Ela não executa nada.
- **Agente**: um papel com instruções, fontes que pode ler, skills, artefatos que produz e um nível de modelo.
- **Workflow**: uma sequência de fases que a plataforma roda sobre um card.
- **Fase**: um passo do workflow. Tem um agente, uma instrução, os artefatos esperados e, se você quiser, um portão.
- **Portão**: um veredito no fim da fase, contra um critério que você escreveu. Ele marca a execução e não a para.
- **Execução**: um workflow rodando sobre um card do Jira.
- **Artefato**: o que um agente entrega. Pode ser um relatório de curadoria, um ADR (registro de decisão de arquitetura) ou um diagrama de fluxo, C4 ou de sequência.
- **Suposição**: o que o agente não sabia e supôs para seguir. Você confirma ou corrige.
- **Crítica**: um risco ou um problema que o agente achou, ou que a plataforma registrou. Você decide.
- **Pergunta**: o que o agente quer que você responda. A resposta entra no ADR.
- **Choque de regras**: um par de trechos que dão respostas diferentes para o mesmo caso. Você diz qual vale.
- **Confronto das regras**: a comparação que a plataforma faz do card, das fontes, das suas respostas e dos artefatos para achar choques de regras.

A [referência](referencia.md) traz os estados, os códigos e as mensagens.

## Tema claro, escuro e celular

No fim do menu, o seletor de tema oferece **Claro**, **Escuro** e **Sistema**. **Sistema** segue o tema do seu computador. O navegador guarda a escolha.

![Tela Início em tema escuro. O menu à esquerda mostra os grupos Trabalhar, Construir e Configurações. No fim do menu, o seletor de tema tem Claro, Escuro e Sistema, com Escuro marcado. As seções Aguardando você, Paradas e Em andamento listam as execuções.](imagens/inicio-escuro.png)

Num celular, a plataforma esconde o menu atrás do botão **Menu**. O botão **Pular para o conteúdo** leva o foco ao conteúdo da tela.

![Execução número 2, do card SEG-1057, numa tela de celular de 390 pixels de largura. No alto ficam o nome da plataforma e o botão Menu. Abaixo do título, as marcas Aguardando você e Marcada por um portão e o botão Revisar agora, que mostra 13 perguntas. Depois vêm o Direcionamento do arquiteto e as Fases.](imagens/celular.png)

## Índice

### Guias

- [Configurar o modelo e a Atlassian](guias/configurar-o-modelo-e-a-atlassian.md)
- [Cadastrar mandates e skills](guias/cadastrar-mandates-e-skills.md)
- [Criar e testar um agente](guias/criar-e-testar-um-agente.md)
- [Conversar com um agente](guias/conversar-com-um-agente.md)
- [Montar um workflow](guias/montar-um-workflow.md)
- [Disparar e acompanhar uma execução](guias/disparar-e-acompanhar-uma-execucao.md)
- [Revisar uma execução](guias/revisar-uma-execucao.md)
- [Entregar no Confluence e no Jira](guias/entregar-no-confluence-e-no-jira.md)
- [Quando a execução para](guias/quando-a-execucao-para.md)
- [Levar agentes para outra instalação](guias/levar-agentes-para-outra-instalacao.md)

### Consulta

- [Referência](referencia.md): estados, códigos, limites e mensagens.
- [Perguntas frequentes](perguntas-frequentes.md): por que a plataforma se comporta de certas maneiras.

### Fora deste manual

- [Instalar e subir](../../README.md#instalar-e-subir), [Subir a ponte do Claude no host](../../README.md#subir-a-ponte-do-claude-no-host) e [Segredos](../../README.md#segredos) estão no README da raiz.
- O [vídeo narrado de 15 minutos](../video/README.md) mostra a plataforma em uso, com um card incompleto e um completo.

## Sobre as imagens

As imagens deste manual são telas reais da plataforma, no navegador Edge. O roteiro [`scripts/manual/capturar.py`](../../scripts/manual/capturar.py) as capturou a partir do banco gravado para o vídeo. As telas têm 1280 por 800 pixels, em tema claro, e a do celular tem 390 por 844.

O que é real e o que não é:

| Elemento | Situação |
| --- | --- |
| A plataforma e as telas | Reais. |
| Os textos dos agentes, como curadorias, ADRs e respostas | Escritos pelo Claude Code de verdade. |
| A empresa Horizonte, as pessoas e os cards SEG-1042 e SEG-1057 | Fictícios. |
| O Jira e o Confluence | Simulados. |
| O card SEG-9999 | Um card que não existe. Serve para mostrar a falha. |

Três estados foram preparados na cópia do banco, sem chamar o modelo:

- A execução "rodando", a número 3.
- A mesma execução interrompida por um reinício.
- O último confronto das regras sem nada novo, que abriu a entrega do SEG-1057.

O roteiro também escreveu a versão 2 do mandate `MAN-02`, para mostrar o histórico de versões.

O número ao lado de **Execuções** varia de uma imagem para outra. O banco muda a cada passo do roteiro, e cada captura mostra o estado daquele momento.

O roteiro precisa do banco do vídeo em `data/video/dados`, que não é versionado.
