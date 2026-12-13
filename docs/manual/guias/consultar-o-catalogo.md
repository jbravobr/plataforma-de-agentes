# Consultar o catálogo de habilidades, agentes e fluxos

O **Catálogo** mostra o que a plataforma sabe fazer nesta instalação. Ele só mostra: habilidades, agentes e fluxos mudam por Pull Request revisado, não pela web. Para pedir uma mudança, use o [Construtor](pedir-ao-construtor.md).

Clique em **Catálogo** no menu, na área **Construir**. Os links **Habilidades**, **Agentes** e **Fluxos**, no alto, levam a cada seção. O botão **Executar fluxo**, no alto à direita, abre o formulário para executar um fluxo.

## Ver o que cada habilidade faz

Uma habilidade é uma capacidade que um agente usa num passo, como ler a issue ou publicar a página. O código chama a habilidade de `Skill`. A tabela da seção **Habilidades** tem uma linha por habilidade:

- **Habilidade**: o nome e a versão, como `jira.issue.read@1`.
- **Efeito**: **Leitura** só lê. **Proposta** abre uma proposta. **Escrita** escreve no Jira ou no Confluence.
- **Aprovação**: **Exige aprovação** quando a habilidade só roda depois que uma pessoa aprova. Senão, a coluna diz **Não exige**.
- **Para quê**: o que a habilidade faz.
- **Escopos Atlassian**: as permissões da sua conexão que a habilidade usa.

![Página Catálogo com os links Habilidades, Agentes e Fluxos e o começo da tabela Habilidades, com as colunas Habilidade, Efeito, Aprovação, Para quê e Escopos Atlassian.](../imagens/catalogo-01-skills.png)

Toda habilidade de **Escrita** exige aprovação.

## Ver como um agente trabalha

A seção **Agentes** tem um cartão por agente. O cartão mostra:

- O nome, o id, a versão e o que o agente faz: a avaliação só lê a issue, ou a geração lê a issue e as páginas do Confluence ligadas a ela.
- A descrição.
- **Como o agente trabalha**, que você abre com um clique. Ali ficam a tabela de nós e as arestas.

A tabela de nós tem uma linha por nó, com o **Nó**, a **Habilidade** que ele usa e o **Efeito** dela. O nó marcado com **início** é o primeiro. Abaixo da tabela, **Arestas** mostra a ordem entre os nós. Clique para abrir.

![Cartão Arquiteto de Soluções: solution_architect v1.0.0, a avaliação só lê a issue, a descrição e a tabela de nós load_issue (início), select_mandates, evaluate e validate, todos com efeito Leitura, e Arestas (4) fechado.](../imagens/catalogo-02-agente.png)

## Ver os passos de um fluxo

A seção **Fluxos** tem um cartão por fluxo. O código chama o fluxo de `workflow`. A tabela de passos mostra:

- **Passo** e **Agente**.
- **Roda quando**: **Sempre**, ou a condição sobre um passo anterior.
- **Se não der certo**: **Para o fluxo** ou **Segue para o próximo passo**.
- **Contexto de**: os passos anteriores cujo artefato o agente recebe.
- **Opções**: as opções que o fluxo dá ao agente, ou **Padrão do agente**.

![Cartão do fluxo Issue completa com a descrição, a tabela dos passos dor, arquitetura, adr, diagramas e dr, e o link Executar Issue completa.](../imagens/catalogo-03-workflows.png)

Clique em **Executar** seguido do nome do fluxo para abrir o formulário com ele escolhido. O guia [Executar um fluxo de agentes](executar-um-fluxo-de-agentes.md) segue daí.
