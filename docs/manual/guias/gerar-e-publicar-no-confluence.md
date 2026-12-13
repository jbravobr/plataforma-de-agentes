# Gerar e publicar ADR, diagramas e plano de DR no Confluence

Use este guia para pedir a um agente gerador um artefato sobre uma issue e publicá-lo no Confluence. Os três agentes geradores são:

- **Redator de ADR**: escreve um ADR (Architecture Decision Record) no formato MADR.
- **Diagramas de arquitetura**: desenha diagramas em Mermaid e draw.io.
- **Planejador de DR**: escreve o plano de desastre e recuperação, com RTO e RPO por serviço.

O agente lê a issue e as páginas do Confluence ligadas a ela. Ele não publica nada sozinho: abre uma proposta de publicação, e uma pessoa aprova.

Para aprovar, a sua conexão precisa permitir publicar no Confluence. Confira em [Conectar o Jira](conectar-o-jira.md).

## Pedir o artefato

1. Clique em **Executar agente** no menu.
2. Em **Agente**, escolha o agente gerador.
3. Em **Issue do Jira**, digite a chave da issue.
4. Se o agente for **Diagramas de arquitetura**, marque em **Tipos de diagrama** os diagramas que você quer. Marque pelo menos um. O padrão do agente já vem marcado.
5. Clique em **Executar**.

![Página Executar agente com o agente Diagramas de arquitetura, a issue PSR-710 e o grupo Tipos de diagrama destacado, com Infraestrutura na nuvem, C4 nível 1 (contexto) e C4 nível 2 (contêineres) marcados.](../imagens/geracao-01-executar-diagramas.png)

Os tipos de diagrama são: **Infraestrutura na nuvem**, **Infraestrutura on-premises**, **C4 nível 1 (contexto)**, **C4 nível 2 (contêineres)**, **Fluxo numerado** e **Diagrama de sequência**.

## Conferir o contexto que o agente leu

Espere a execução chegar a **Aguardando decisão**. A seção **Contexto lido** diz quantas páginas do Confluence o agente usou e quais ficaram de fora, com o motivo.

![Página da execução da PSR-710: Geração de artefato, Situação Aguardando decisão, o aviso O agente gerou o artefato e abriu uma proposta de publicação no Confluence, o link Ver a proposta e a seção Contexto lido destacada, com 1 página do Confluence usada.](../imagens/geracao-02-execucao.png)

O agente encontra as páginas pelos links da issue e pelas URLs do Confluence escritas no texto dela. Uma página fica de fora quando:

- você não lê a página no Confluence, ou ela não existe
- o link é curto e não diz o id da página
- o limite de texto do contexto acabou antes dela
- o link é de outro site do Confluence

Clique em **Ver a proposta**.

## Revisar a proposta de publicação

O topo da proposta diz onde a página vai ficar e de onde o texto veio.

![Topo da proposta da PSR-710: Publicação no Confluence; Issue; Agente Diagramas de arquitetura; Título da página entre colchetes PSR-710, seguido de Diagramas de arquitetura — Migrar o banco de pedidos para o Postgres 16; Espaço ARQ sob a página 426096; Página Nova: a publicação cria a página; Páginas lidas Visão do sistema de pedidos; Situação Aguardando decisão; Vence em; Código do conteúdo; e o aviso Nada foi publicado.](../imagens/geracao-03-proposta-topo.png)

O título da página segue sempre o mesmo formato: `[<issue>] <tipo do artefato> — <título da issue>`. O espaço e a página-pai são os do agente.

Role a página e revise, nesta ordem:

1. **Conteúdo novo da página**: uma prévia do texto que vai para o Confluence. Clique em **Ver como texto puro** para ler o texto sem formatação.
2. **Diagramas e anexos**: cada diagrama desenhado, o código Mermaid ao lado e os arquivos para baixar. Clique em **Ver em tamanho real** para ampliar o desenho.

   ![Cartão C4 nível 1 (contexto): o diagrama desenhado à esquerda, o código Mermaid à direita, o link Ver em tamanho real e os botões para baixar PSR-710-c4_context.mmd, .drawio e .svg.](../imagens/geracao-04-diagrama.png)

3. **O que as regras acharam**: o resultado de cada regra do agente sobre o artefato.

   ![Seção O que as regras acharam com quatro cartões: DIA-004 Inconclusivo por campo não mapeado, e DIA-001, DIA-002 e DIA-003 com Atende e o trecho citado do artefato.](../imagens/geracao-05-regras.png)

Uma regra **Não atende** não bloqueia a publicação. A seção mostra o aviso em vermelho para você decidir sabendo dele. Aprove só se o que a regra pede não fizer falta nesta página. Senão, rejeite.

![Seção O que as regras acharam de um plano de DR, com o aviso vermelho 1 regra não atendida e o cartão DRP-001 Não atende em destaque, seguido de DRP-002, DRP-003 e DRP-004 com Atende.](../imagens/geracao-09-dr-regras.png)

Nas imagens, os diagramas, o ADR e o plano de DR vêm do gerador de exemplo e trazem a marca "[exemplo]".

## Aprovar e publicar

1. Na seção **Decisão**, confira o código do conteúdo.
2. Clique em **Aprovar**.

![Seção Decisão da publicação, com o resumo Regras: 3 atendem, 1 inconclusivo, o texto sobre o código do conteúdo, a frase A plataforma publica a página no Confluence e comenta o link na issue com o seu acesso, e o botão Aprovar destacado.](../imagens/geracao-06-decisao.png)

A situação passa por **Aprovada** e **Publicando no Confluence** e chega a **Publicada no Confluence**. A plataforma publica a página com o seu acesso e comenta o link na issue.

![Topo da proposta com Situação Publicada no Confluence e o aviso verde A página está no Confluence e a issue tem um comentário com o link, com o link Ver a página publicada destacado.](../imagens/geracao-07-publicada.png)

Clique em **Ver a página publicada** para abrir a página no Confluence.

## Gerar de novo para uma página que já existe

Quando a página do artefato já existe, a proposta diz **Existente, na versão N** e mostra a seção **O que muda na página**, com as diferenças entre o texto atual e o proposto. O link **Abrir a página atual** abre a página no Confluence.

![Topo da proposta com a linha Página destacada: Existente, na versão 1, Abrir a página atual. Abaixo, a seção O que muda na página com 2 linhas removidas e 0 linhas adicionadas.](../imagens/geracao-10-pagina-existente.png)

Se a versão anterior tinha anexos que esta não usa, a seção **Anexos antigos que ficam na página** lista os arquivos. A plataforma não apaga anexos. Quem quiser, apaga no Confluence.

![Seção Anexos antigos que ficam na página com PSR-710-infra_cloud.mmd, PSR-710-infra_cloud.drawio e PSR-710-infra_cloud.svg.](../imagens/geracao-11-anexos-antigos.png)

Na imagem, a segunda geração de diagramas não pediu a infraestrutura na nuvem, e os três arquivos dela ficaram como anexos antigos.

Se alguém editar a página no Confluence depois da proposta, a plataforma não publica, e a proposta fica **Desatualizada**. A edição feita no Confluence fica. Gere o artefato de novo para propor sobre a versão atual.

## Exemplo de ADR

O ADR traz a decisão, o status, o contexto, os direcionadores, as opções consideradas, a opção escolhida e as consequências.

![Proposta do Redator de ADR para a PSR-710, com o título entre colchetes PSR-710, seguido de ADR — Migrar o banco de pedidos para o Postgres 16, Página Nova e o Conteúdo novo da página aberto, começando por Decisão, Status, Data, Issue e Contexto e problema.](../imagens/geracao-08-adr.png)
