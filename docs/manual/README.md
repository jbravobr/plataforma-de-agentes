# Manual do usuário da Plataforma de Agentes

Este manual é para arquitetos e pessoas de produto que usam a plataforma pela web. Ele não fala de instalação nem de código.

A plataforma roda agentes sobre issues do Jira. Um agente de avaliação confere a issue contra as regras da empresa e diz o que atende e o que não atende. Um agente gerador escreve um artefato, como um ADR, e propõe publicá-lo no Confluence. Nada é escrito no Jira nem publicado no Confluence sem a aprovação de uma pessoa.

## Comece aqui

Siga esta ordem na primeira vez:

1. [Entre na plataforma](#entrar-na-plataforma).
2. [Conecte o Jira](guias/conectar-o-jira.md) com a sua conta da Atlassian.
3. Faça o tutorial [Sua primeira avaliação de uma issue](tutorial-primeira-avaliacao.md).

### Entrar na plataforma

1. Abra o endereço da plataforma no navegador.
2. Clique em **Entrar com o provedor de identidade**.
3. Faça o login da empresa. A plataforma volta para a página **Início**.

![Tela de entrada com o título Plataforma de agentes, o quadro Entrar e o botão Entrar com o provedor de identidade.](imagens/inicio-entrar-oidc.png)

Num ambiente de desenvolvimento, o quadro se chama **Entrar no modo de desenvolvimento** e pede só um **Usuário**, sem senha. É a tela das imagens deste manual.

![Tela de entrada do modo de desenvolvimento, com o campo Usuário e o botão Entrar.](imagens/inicio-entrar-dev.png)

### O que tem em cada item do menu

O menu fica na coluna à esquerda de toda página. O nome do seu usuário e o botão **Sair** ficam no fim da coluna. Numa tela estreita, a coluna vira uma barra no alto, e o botão **Menu** abre e fecha a lista.

![Página Início de ana com o menu destacado: Início, Executar agente, Executar fluxo, Execuções, Propostas, Gabaritos, Regras, Catálogo, Construtor e Jira. Abaixo, as seções Esperando você e Execuções recentes.](imagens/inicio-painel.png)

O menu agrupa os itens em quatro áreas. O grupo do alto não tem título.

| Área | Item do menu | O que você faz lá |
| --- | --- | --- |
| Início (grupo do alto, sem título) | **Início** | Vê o que espera a sua decisão, as suas execuções recentes e, se você é responsável por um gabarito, as críticas e os casos que esperam por você. |
| | **Executar agente** | Executa um agente sobre uma issue. |
| | **Executar fluxo** | Executa uma sequência de agentes sobre a mesma issue. |
| | **Execuções** | Vê todas as suas execuções, com situação e veredito. |
| Construir | **Catálogo** | Consulta as habilidades, os agentes e os fluxos que a plataforma tem. |
| | **Construtor** | Pede um agente ou um fluxo novo, que vira um Pull Request no GitHub. |
| Qualidade | **Propostas** | Vê as propostas que você pediu ou decidiu: correções de campo no Jira e publicações no Confluence. |
| | **Regras** | Cria, revisa e aprova as regras corporativas. |
| | **Gabaritos** | Cura os casos que medem a qualidade de cada agente e executa o gabarito. |
| Configurações | **Jira** | Conecta, reconecta ou desconecta a sua conta da Atlassian. |

Os nomes deste manual são os que a web mostra. A [referência](referencia.md#nomes-no-código) diz como o código e os arquivos chamam cada um.

## Guias por tarefa

- [Conectar o Jira](guias/conectar-o-jira.md)
- [Avaliar uma issue e dar feedback](guias/avaliar-uma-issue-e-dar-feedback.md)
- [Pedir e aprovar uma correção no Jira](guias/pedir-e-aprovar-uma-correcao-no-jira.md)
- [Gerar e publicar ADR, diagramas e plano de DR no Confluence](guias/gerar-e-publicar-no-confluence.md)
- [Executar um fluxo de agentes e decidir as propostas](guias/executar-um-fluxo-de-agentes.md)
- [Gerenciar regras: criar, editar, aprovar e importar prompts Rovo](guias/gerenciar-regras.md)
- [Curar gabaritos e executar o gabarito](guias/curar-gabaritos-e-executar-o-gabarito.md)
- [Consultar o catálogo de habilidades, agentes e fluxos](guias/consultar-o-catalogo.md)
- [Pedir ao Construtor um agente ou um fluxo](guias/pedir-ao-construtor.md)
- [Lidar com orçamento esgotado e conteúdo expirado](guias/orcamento-e-conteudo-expirado.md)

## Consulta

- [Referência da tela](referencia.md): os nomes da tela, as situações de cada coisa e as mensagens de erro com o que fazer.
- [Perguntas frequentes](perguntas-frequentes.md): por que a plataforma funciona como funciona.

## Sobre as imagens

As imagens são telas reais da web, capturadas num ambiente local com dados de exemplo.

> **Atenção:** as imagens são anteriores ao redesenho da interface. Elas ainda mostram o menu no alto da página, o título **Painel** no lugar de **Início**, a palavra **Status** no lugar de **Situação** e os nomes **Workflow** e **Builder** no lugar de **Fluxo** e **Construtor**. O texto e as descrições das imagens usam os nomes atuais. A lista das imagens a refazer está em [capturas](capturas/README.md#estado-das-imagens).

- As issues PSR-700 a PSR-740 e a página "Visão do sistema de pedidos" do Confluence são de exemplo.
- As pessoas `ana`, `bia` e `arquitetura` são usuários de exemplo. `arquitetura` é responsável pelo gabarito "Arquiteto de Soluções (smoke)" e pelas regras do catálogo.
- Os agentes rodaram com um avaliador e um gerador de exemplo, sem modelo de linguagem. As justificativas desse avaliador são curtas, como "termo vago". Os artefatos desse gerador trazem a marca "[exemplo]". Com o modelo, o texto muda, mas a tela é a mesma.
- O Jira, o Confluence e o GitHub foram simulados. Nenhuma imagem mostra o Jira, o Confluence ou o GitHub reais.

Cada guia diz o que mais é de exemplo nas imagens dele. O roteiro que captura as imagens está em [capturas](capturas/README.md).
