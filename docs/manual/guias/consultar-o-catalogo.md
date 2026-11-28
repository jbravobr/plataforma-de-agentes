# Consultar o catálogo de Skills, agentes e workflows

O **Catálogo** mostra o que a plataforma sabe fazer no deploy atual. Ele só mostra: Skills, agentes e workflows mudam por Pull Request revisado, não pela web. Para pedir uma mudança, use o [Builder](pedir-ao-builder.md).

Clique em **Catálogo** no menu. Os links **Skills**, **Agentes** e **Workflows**, no alto, levam a cada seção.

## Ver o que cada Skill faz

Uma Skill é uma capacidade que um agente usa num passo, como ler a issue ou publicar a página. A tabela **Skills** tem uma linha por Skill:

- **Skill**: o nome e a versão, como `jira.issue.read@1`.
- **Efeito**: **Leitura** só lê. **Proposta** abre uma proposta. **Escrita** escreve no Jira ou no Confluence.
- **Aprovação**: **Exige aprovação** quando a Skill só roda depois que uma pessoa aprova.
- **Para quê**: o que a Skill faz.
- **Escopos Atlassian**: as permissões da sua conexão que a Skill usa.

![Página Catálogo com os links Skills, Agentes e Workflows e o começo da tabela Skills, com as colunas Skill, Efeito, Aprovação, Para quê e Escopos Atlassian.](../imagens/catalogo-01-skills.png)

Toda Skill de **Escrita** exige aprovação.

## Ver como um agente trabalha

A seção **Agentes** tem um cartão por agente. O cartão mostra:

- O nome, o id, a versão e se o agente avalia ou gera.
- A descrição.
- A tabela de nós: cada passo interno do agente, a Skill que ele usa e o efeito dela. O nó marcado com **início** é o primeiro.
- **Arestas**: a ordem entre os nós. Clique para abrir.

![Cartão Arquiteto de Soluções: solution_architect v1.0.0, a avaliação só lê a issue, a descrição e a tabela de nós load_issue (início), select_mandates, evaluate e validate, todos com efeito Leitura, e Arestas (4) fechado.](../imagens/catalogo-02-agente.png)

## Ver os passos de um workflow

A seção **Workflows** tem um cartão por workflow. A tabela de passos mostra:

- **Passo** e **Agente**.
- **Roda quando**: **Sempre**, ou a condição sobre um passo anterior.
- **Se não der certo**: **Para o workflow** ou **Segue para o próximo passo**.
- **Contexto de**: os passos anteriores cujo artefato o agente recebe.
- **Opções**: as opções que o workflow dá ao agente, ou **Padrão do agente**.

![Cartão do workflow Issue completa com a descrição, a tabela dos passos dor, arquitetura, adr, diagramas e dr, e o link Executar Issue completa.](../imagens/catalogo-03-workflows.png)

Clique em **Executar** seguido do nome do workflow para abrir o formulário com ele escolhido. O guia [Rodar um workflow](rodar-um-workflow.md) segue daí.
