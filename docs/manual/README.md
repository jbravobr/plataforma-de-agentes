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
3. Faça o login da empresa. A plataforma volta para o **Painel**.

![Tela de entrada com o título Plataforma de agentes, o quadro Entrar e o botão Entrar com o provedor de identidade.](imagens/inicio-entrar-oidc.png)

Num ambiente de desenvolvimento, a tela pede só um **Usuário**, sem senha. É a tela das imagens deste manual.

![Tela de entrada do modo de desenvolvimento, com o campo Usuário e o botão Entrar.](imagens/inicio-entrar-dev.png)

### O que tem em cada item do menu

O menu fica no alto de toda página. O seu usuário e o link **Sair** ficam à direita.

![Painel de ana, com o menu destacado no alto: Painel, Executar agente, Executar workflow, Execuções, Propostas, Gabaritos, Regras, Catálogo, Builder e Jira. Abaixo, as tabelas Minhas execuções recentes e Propostas pendentes que eu pedi.](imagens/inicio-painel.png)

| Item do menu | O que você faz lá |
| --- | --- |
| **Painel** | Vê as suas execuções recentes, as propostas que você pediu e ainda esperam decisão e, se você é owner de um gabarito, o que espera por você. |
| **Executar agente** | Roda um agente sobre uma issue. |
| **Executar workflow** | Roda uma sequência de agentes sobre a mesma issue. |
| **Execuções** | Vê todas as suas execuções, com status e veredito. |
| **Propostas** | Vê as propostas que você pediu ou decidiu: correções de campo no Jira e publicações no Confluence. |
| **Gabaritos** | Cura os casos que medem a qualidade de cada agente e roda o eval. |
| **Regras** | Cria, revisa e aprova as regras corporativas (Mandates). |
| **Catálogo** | Consulta as Skills, os agentes e os workflows que a plataforma tem. |
| **Builder** | Pede um agente ou um workflow novo, que vira um Pull Request no GitHub. |
| **Jira** | Conecta, reconecta ou desconecta a sua conta da Atlassian. |

## Guias por tarefa

- [Conectar o Jira](guias/conectar-o-jira.md)
- [Avaliar uma issue e dar feedback](guias/avaliar-uma-issue-e-dar-feedback.md)
- [Pedir e aprovar uma correção no Jira](guias/pedir-e-aprovar-uma-correcao-no-jira.md)
- [Gerar e publicar ADR, diagramas e plano de DR no Confluence](guias/gerar-e-publicar-no-confluence.md)
- [Rodar um workflow de agentes e decidir as propostas](guias/rodar-um-workflow.md)
- [Gerenciar regras: criar, editar, aprovar e importar prompts Rovo](guias/gerenciar-regras.md)
- [Curar gabaritos e rodar o eval](guias/curar-gabaritos-e-rodar-o-eval.md)
- [Consultar o catálogo de Skills, agentes e workflows](guias/consultar-o-catalogo.md)
- [Pedir ao Builder um agente ou um workflow](guias/pedir-ao-builder.md)
- [Lidar com orçamento esgotado e conteúdo expirado](guias/orcamento-e-conteudo-expirado.md)

## Consulta

- [Referência da tela](referencia.md): os nomes da tela, os status de cada coisa e as mensagens de erro com o que fazer.
- [Perguntas frequentes](perguntas-frequentes.md): por que a plataforma funciona como funciona.

## Sobre as imagens

As imagens são telas reais da web, capturadas num ambiente local com dados de exemplo:

- As issues PSR-700 a PSR-740 e a página "Visão do sistema de pedidos" do Confluence são de exemplo.
- As pessoas `ana`, `bia` e `arquitetura` são usuários de exemplo. `arquitetura` é owner do gabarito "Arquiteto de Soluções (smoke)" e das regras do catálogo.
- Os agentes rodaram com um avaliador e um gerador de exemplo, sem modelo de linguagem. As justificativas desse avaliador são curtas, como "termo vago". Os artefatos desse gerador trazem a marca "[exemplo]". Com o modelo, o texto muda, mas a tela é a mesma.
- O Jira, o Confluence e o GitHub foram simulados. Nenhuma imagem mostra o Jira, o Confluence ou o GitHub reais.

Cada guia diz o que mais é de exemplo nas imagens dele. O roteiro que captura as imagens está em [capturas](capturas/README.md).
