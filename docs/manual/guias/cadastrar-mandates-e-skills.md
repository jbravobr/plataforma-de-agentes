# Cadastrar mandates e skills

Neste guia, você cadastra as regras de arquitetura da casa, os mandates, e as instruções reutilizáveis, as skills. No fim, os agentes têm regras para ler e instruções para carregar.

Um mandate é uma regra de arquitetura com título, categoria e texto. Os agentes leem os mandates e citam o código deles, como `MAN-02`. Uma skill é um texto de instruções que o agente carrega quando o pedido pede.

## Antes de começar

- Tenha as regras da casa em mãos, uma por mandate.
- Não precisa de modelo nem de Atlassian para cadastrar. Veja [Configurar o modelo e a Atlassian](configurar-o-modelo-e-a-atlassian.md) para o resto.

A instalação começa sem nenhum mandate e nenhuma skill.

## Criar um mandate

1. No menu, abra **Construir → Mandates**.
2. Clique em **Novo mandate**. Na lista vazia, o botão se chama **Criar o primeiro mandate**.
3. Em **Título**, dê um nome curto à regra.
4. Em **Categoria**, escolha **Integração**, **Dados**, **Segurança**, **Resiliência**, **Observabilidade** ou **Plataforma**.
5. Em **Texto**, escreva a regra inteira.
6. Se quiser, escreva em **O que mudou** uma linha para o histórico. O campo é opcional.
7. Clique em **Criar mandate**.

![Tela Construir, Mandates, com o formulário Novo mandate aberto. Os campos são Título, Categoria, Texto e O que mudou, e os botões são Criar mandate e Cancelar.](../imagens/mandate-novo.png)

Escreva cada limite com o valor e o lado, como "até R$ 500 mil" ou "acima de 5 milhões". O confronto das regras acha pelo valor exato os limites que não se completam. Veja [Revisar uma execução](revisar-uma-execucao.md).

Um aviso diz "MAN-NN criado.", com o número do novo mandate. Os códigos seguem a ordem `MAN-01`, `MAN-02`. Um código excluído não volta.

![Tela Construir, Mandates. A lista à esquerda traz de MAN-01 a MAN-04, cada um com título, categoria e versão. O formulário à direita mostra o MAN-01, versão 1, com os botões Salvar nova versão e Excluir. O botão Novo mandate fica no alto da lista.](../imagens/mandates.png)

## Mudar um mandate

1. Em **Construir → Mandates**, escolha o mandate na lista. Para achá-lo, use o campo **Buscar por título, categoria ou texto**.
2. Mude o **Título**, a **Categoria** ou o **Texto**.
3. Escreva em **O que mudou** o motivo da mudança.
4. Clique em **Salvar nova versão**.

Um aviso diz "MAN-NN ganhou a versão N." Se nada mudou, o aviso diz "Nada mudou, então nenhuma versão nova foi criada."

## Ver o histórico de um mandate

1. Em **Construir → Mandates**, escolha o mandate.
2. Role até **Histórico de versões**.
3. Em uma versão, clique em **Ver o que mudou**. A primeira versão mostra "Primeira versão" e não tem diferença para ver.
4. Para fechar a diferença, clique em **Esconder**.

![Histórico de versões de um mandate. A Versão 2 traz a nota "Pede o registro de acesso ao dado pessoal." e, aberta, mostra o texto com a frase nova em destaque verde. A Versão 1 aparece como Primeira versão.](../imagens/mandate-historico.png)

## Excluir um mandate

1. Em **Construir → Mandates**, escolha o mandate.
2. Clique em **Excluir**.
3. Leia a pergunta. Ela diz que os agentes deixam de ler o mandate e que a exclusão não se desfaz.
4. Clique em **Sim, excluir**. Para desistir, clique em **Cancelar**.

## Criar uma skill

1. No menu, abra **Construir → Skills**.
2. Clique em **Nova skill**.
3. Em **Nome**, dê um nome à skill.
4. Em **Descrição**, escreva quando a skill serve. Comece com "Use quando…". O agente lê esta descrição para decidir se carrega a skill.
5. Em **Instruções**, escreva o que o agente deve fazer ao usar a skill.
6. Clique em **Criar skill**.

![Diálogo Nova skill sobre a lista de skills. Os campos são Nome, Descrição e Instruções, e os botões são Criar skill e Cancelar.](../imagens/skill-nova.png)

Uma skill é só texto. Ela não executa nada.

![Tela Construir, Skills, com a skill S1, Pedidos de seguro auto. O item diz Nenhum agente a fixa e traz o botão Editar. O botão Nova skill fica no alto da página.](../imagens/skills.png)

Cada skill mostra se algum agente a fixa, como "Fixa em 1 agente" ou "Nenhum agente a fixa". Para mudar uma skill, clique em **Editar**, mude os campos e clique em **Salvar**. Para excluir, clique em **Excluir** no mesmo diálogo e depois em **Sim, excluir**.

A plataforma recusa a exclusão de uma skill que um agente fixa. A mensagem diz qual agente a fixa. Tire a skill desse agente e exclua de novo.

## O que aparece depois

- O mandate novo aparece na lista com o código, o título, a categoria e a versão.
- A skill nova aparece na lista com o código, como `S1`.
- Os agentes que leem Mandates passam a ver o mandate na próxima execução ou conversa.
- Cada edição que muda algo gera uma versão nova.

## Próximo guia

[Criar e testar um agente](criar-e-testar-um-agente.md).
