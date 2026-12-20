# Entregar no Confluence e no Jira

Neste guia, você entrega uma execução revisada. No fim, os artefatos estão numa página do Confluence. O card do Jira tem um comentário com o link da página. Você tem uma cópia dos arquivos.

## Antes de começar

- Termine a revisão. A seção **Entrega** só abre quando a execução está em **Pronta para entregar**. Veja [Revisar uma execução](revisar-uma-execucao.md).
- Para publicar e comentar, configure a Atlassian. Veja [Configurar o modelo e a Atlassian](configurar-o-modelo-e-a-atlassian.md).
- Espere o PNG de cada diagrama. A seção **Entrega** diz "Gerando o PNG de" seguido do diagrama enquanto o navegador o desenha. A publicação e o download esperam por ele.

Se você colou o texto do card no disparo, a entrega é só o download. A seção **Entrega** mostra um aviso com o motivo e oferece apenas **Baixar os arquivos**.

## Ver o que falta para a entrega abrir

Enquanto a revisão não termina, a seção **Entrega** diz "A entrega abre quando a revisão terminar. Falta:" e lista cada pendência.

![Seção Entrega fechada, na execução 1. A lista de pendências pede responder P2 a P9, decidir a divergência D1, decidir as críticas C1, C3 a C7, levar P1 a quem sabe porque você respondeu não sei, e aceitar o relatório de curadoria, o ADR e o diagrama de fluxo.](../imagens/entrega-fechada.png)

Resolva cada pendência na própria revisão. A [referência](../referencia.md#pendências-da-entrega) explica cada frase.

## Publicar no Confluence

1. Em **Entrega**, no bloco **Publicar no Confluence**, escolha o **Espaço**.
2. Escolha a **Página-pai**. Para publicar sem página-pai, deixe **Na raiz do espaço**.
3. Confira **O que vai para a página**. A lista mostra o título da página, os anexos e as imagens.
4. Clique em **Publicar**.

![Seção Entrega aberta, na execução 2. O bloco Publicar no Confluence mostra Espaço ARQ · Arquitetura, Página-pai na raiz do espaço e a lista do que vai para a página, com o botão Publicar. O bloco Comentar no card do Jira mostra o texto previsto e o botão Comentar em SEG-1057 desligado, com o aviso Publique no Confluence primeiro. O bloco Baixar os arquivos lista os cinco arquivos e o botão de download.](../imagens/entrega-aberta.png)

A página se chama "CHAVE · título do ADR (execução N)". Sem ADR, vale o título do relatório de curadoria. A página traz os documentos e a imagem de cada diagrama. O ADR sai com as suas respostas. Os arquivos `.drawio` e `.mmd` de cada diagrama ficam anexados. O Confluence não tem os apps de Mermaid nem de draw.io, então o diagrama vai como imagem PNG.

Durante o envio, o botão diz **Publicando…**. Um aviso diz "Página publicada no Confluence." Se a página não sai, o aviso diz "A página não saiu. Veja o motivo na entrega." e o bloco mostra o motivo.

## Comentar no card do Jira

1. Publique no Confluence antes. O comentário leva o link da página.
2. No bloco **Comentar no card do Jira**, leia o texto previsto.
3. Clique em **Comentar em** seguido da chave do card, como **Comentar em SEG-1057**.

Um aviso diz "Comentário publicado em SEG-1057." Para mudar o comentário depois, clique em **Atualizar o comentário em SEG-1057**. A plataforma muda o mesmo comentário e não cria outro.

## Baixar os arquivos

1. No bloco **Baixar os arquivos**, confira a lista.
2. Clique em **Baixar** seguido do nome do pacote, como **Baixar seg-1057-artefatos.zip**.

O pacote traz cada documento em Markdown. De cada diagrama, traz os arquivos `.mmd`, `.drawio` e `.png`. O nome do pacote usa a chave do card em minúsculas.

O download é opcional quando o card é do Jira. Quando você colou o card, o download é a entrega.

![Seção Entrega depois de entregar. O bloco do Confluence diz Publicado em ARQ › SEG-1057, versão 1, e o botão agora é Publicar de novo. O bloco do Jira diz Comentário publicado em SEG-1057 e oferece Atualizar o comentário em SEG-1057. O bloco de download diz Pacote baixado.](../imagens/entrega-feita.png)

## Entregar de novo

Se você muda algo na revisão depois de entregar, o que já saiu fica pendente de novo. **Publicar de novo** atualiza a mesma página, com uma versão nova. **Atualizar o comentário** muda o mesmo comentário.

## O que aparece depois

- Com um card do Jira, a execução passa a **Entregue** quando a página e o comentário saem.
- Com um card colado, a execução passa a **Entregue** depois do download.
- Se um destino falha, o bloco mostra o motivo. Os outros destinos ficam como estão.
- A tela da execução mostra o botão **Ver a revisão e a entrega**.

Se a plataforma reinicia durante a entrega, a execução volta a **Pronta para entregar**, ou fica **Entregue** quando tudo já tinha saído. O **Diário da atividade** da execução registra "A plataforma reiniciou durante a entrega. Confira o que saiu e tente de novo o que falta." Confira a seção **Entrega** e repita o destino que falta.

## Próximo guia

[Quando a execução para](quando-a-execucao-para.md).
