# Gerenciar regras: criar, editar, aprovar e importar prompts Rovo

As regras são as exigências da empresa: o que uma issue ou um artefato precisa ter. O código chama cada regra de `Mandate`. Cada versão de uma regra passa por rascunho, revisão e aprovação. Os agentes só usam a versão aprovada e em vigor.

Duas pessoas participam de cada aprovação. Quem criou ou editou a versão não a aprova. Outro responsável pela regra aprova.

## Encontrar uma regra

1. Clique em **Regras** no menu.
2. Filtre a lista, se precisar:
   - **Situação da última versão**: **Rascunho**, **Em revisão**, **Aprovada**, **Aposentada** ou **Descartada**.
   - **Agente**: só as regras que valem para esse agente.
   - **Buscar por id ou título**: parte do id ou do título.
3. Clique no id da regra.

![Página Regras com os botões Nova regra e Importar prompts Rovo, os filtros destacados e a tabela com as colunas Regra, Título, Agentes, Última versão, Situação, Em vigor, Severidade e Atualizada em.](../imagens/regras-01-lista.png)

A coluna **Em vigor** diz que versão os agentes usam hoje. **nenhuma** quer dizer que a regra ainda não entra em nenhuma avaliação.

## Criar uma regra

1. Na página **Regras**, clique em **Nova regra**.
2. Em **Identificador**, digite o id, como `ARQ-030`. Use letras, números, `-` e `_`. O id não muda depois.
3. Preencha **Título** e **Texto**. O texto é o que o agente lê como a exigência.
4. Em **Agentes**, marque os agentes em que a regra vale. Marque pelo menos um.
5. Em **Outros responsáveis**, digite os usuários que também vão cuidar da regra, separados por vírgula. Você entra como primeiro responsável.
6. Clique em **Criar rascunho**.

![Formulário Nova regra preenchido: Identificador ARQ-030, Título, Texto, o agente Arquiteto de Soluções marcado e Outros responsáveis bia.](../imagens/regras-02-nova.png)

A regra nasce como rascunho v1. Para mandá-la à revisão, complete o rascunho, como mostra a próxima seção.

## Completar e editar o rascunho

1. Na página da regra, clique em **Editar rascunho**.
2. Preencha todos os campos que a revisão exige:
   - **Severidade**: **Obrigatória** conta para o veredito geral. **Orientação** aparece no achado, mas não muda o veredito geral.
   - **Escopo**: os **Projetos** e os **Tipos de issue**, separados por vírgula. Vazio vale para todos.
   - **Campos lógicos**: os campos que a regra lê. Num agente de avaliação, são campos da issue. Num agente gerador, são seções do artefato dele.
   - **Agentes**.
   - **Vigência**: **Válida desde** é obrigatória. **Válida até** vazia quer dizer sem fim.
   - **Fonte**: de onde a regra vem, como a página, o documento ou a decisão.
   - **Área responsável**: a área que responde pela regra, como `arquitetura`.
   - **Responsáveis**: os usuários que aprovam, pedem mudança e aposentam versões.
3. Clique em **Salvar rascunho**.

![Formulário do rascunho v1 com Título, Texto, Severidade Obrigatória, Escopo PSR e Story, o campo lógico Descrição marcado, o agente Arquiteto de Soluções marcado, Vigência, Fonte, Área responsável arquitetura e Responsáveis ana, bia.](../imagens/regras-03-editar-rascunho.png)

O rascunho aceita campos em branco. A revisão não.

Só os responsáveis e quem criou a versão editam ou descartam o rascunho. Só um responsável troca a lista de **Responsáveis**.

## Enviar para revisão

Clique em **Enviar para revisão**.

![Página da regra ARQ-030 na aba Conteúdo, com a Versão v1 · Rascunho, os botões Editar rascunho, Enviar para revisão (destacado) e Descartar rascunho, e o quadro com o conteúdo da versão.](../imagens/regras-04-rascunho.png)

Se faltar um campo, a tela mostra **Falta conteúdo para enviar à revisão** com a lista do que é obrigatório. Se um campo lógico não é lido por um agente marcado, a tela mostra o aviso do campo. Edite o rascunho e envie de novo.

A situação da versão passa a **Em revisão**.

## Revisar e aprovar a versão de outra pessoa

Faça estes passos como outro responsável pela regra, não como quem editou a versão.

1. Abra a regra **Em revisão**.
2. Leia o conteúdo na aba **Conteúdo**. Use a aba **Versões** para comparar com a versão anterior.
3. Escolha uma decisão:
   - Para aprovar, clique em **Aprovar**.
   - Para pedir mudança, clique em **Pedir mudança**, escreva a **Nota** com o que precisa mudar e clique em **Pedir mudança** no diálogo.

![Diálogo Pedir mudança com a Nota: Diga também onde o dado pessoal fica guardado e por quanto tempo. Botões Pedir mudança e Cancelar.](../imagens/regras-06-pedir-mudanca.png)

Com **Pedir mudança**, a versão volta a **Rascunho**. Quem editou vê a **Nota da revisão** no alto da aba **Conteúdo**, edita e envia de novo.

![Aviso amarelo Nota da revisão: Diga também onde o dado pessoal fica guardado e por quanto tempo. Abaixo, os botões Editar rascunho, Enviar para revisão e Descartar rascunho.](../imagens/regras-07-nota-da-revisao.png)

Com **Aprovar**, a versão passa a **Aprovada**. A partir da data de **Válida desde**, ela entra nas avaliações seguintes, sem reiniciar nada.

![Regra ARQ-030 com a Versão v1 · Aprovada, em vigor v1, os botões Aposentar e Criar nova versão, o aviso de que a nova versão nasce como rascunho v2, e o quadro com Aprovada por bia.](../imagens/regras-08-aprovada.png)

Se você tentar aprovar uma versão que você criou ou editou, a tela recusa:

![Aviso vermelho: Você criou ou editou esta versão. Outro responsável pela regra precisa aprovar. Código same_editor_cannot_approve.](../imagens/regras-05-mesma-pessoa.png)

## Criar uma versão nova de uma regra aprovada

1. Na aba **Conteúdo**, clique em **Criar nova versão**. A versão nova nasce como rascunho, copiada da última versão aprovada.
2. Edite, envie para revisão e peça a aprovação, como nas seções anteriores.

A versão em vigor continua valendo até a nova ser aprovada. Quando a nova é aprovada, a anterior fica **Aposentada**, e a coluna **Substituída pela** diz qual versão a substituiu.

Uma regra tem no máximo uma versão aberta, em rascunho ou em revisão.

## Comparar versões e ver o histórico

Na aba **Versões**, escolha as versões em **De** e **Para**. A tela lista os campos que mudaram. No **Texto**, ela mostra as diferenças linha a linha.

![Aba Versões com a tabela v2 Aprovada e v1 Aposentada substituída pela v2, e o quadro Comparar versões de v1 para v2: 1 campo mudou, Texto, com uma linha adicionada.](../imagens/regras-09-versoes.png)

A aba **Histórico** lista cada mudança de situação e cada edição de rascunho, com quem fez e a nota.

![Aba Histórico com doze eventos da regra ARQ-030, cada um com data, versão e pessoa: na v1, Rascunho criado, Rascunho editado, Em revisão, Mudança pedida, voltou para rascunho com a nota de bia, Rascunho editado, Em revisão e Aprovada; na v2, Rascunho criado, Rascunho editado e Em revisão; a v1 Aposentada com a nota substituída pela v2; e a v2 Aprovada.](../imagens/regras-10-historico.png)

## Aposentar uma regra

Faça isto como responsável, numa versão **Aprovada**.

1. Clique em **Aposentar**.
2. Leia o aviso. Aposentar não tem volta.
3. Clique em **Aposentar** no diálogo.

![Diálogo Aposentar: A versão aprovada sai das avaliações a partir de agora. Aposentar não tem volta. Botões Aposentar e Cancelar.](../imagens/regras-11-aposentar.png)

## Descartar um rascunho

Clique em **Descartar rascunho** e confirme. O rascunho fica no histórico como **Descartada** e não pode mais ser editado.

## Importar prompts Rovo

Cada prompt Rovo vira uma regra em rascunho. A regra guarda a página do Confluence e o prompt original como origem. Nenhuma regra importada nasce aprovada.

1. Na página **Regras**, clique em **Importar prompts Rovo**.
2. Em **Agente**, escolha o agente das regras novas.
3. Cole o YAML em **YAML dos prompts**, ou envie o arquivo `.yaml` em **Ou envie o arquivo .yaml**.
4. Confira a linha que diz quantos prompts a tela leu.
5. Clique em **Importar**.

O YAML é uma lista. Cada item tem `confluence_url`, `page_title`, `prompt` e `captured_at`. O `id` é opcional. Por exemplo:

```yaml
- id: ROVO-API-001
  confluence_url: https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/9001/Revisao+de+APIs
  page_title: Revisão de APIs
  prompt: Verifique se a issue informa a versão da API que muda e se a mudança quebra clientes existentes.
  captured_at: '2026-11-20T14:00:00Z'
```

![Formulário Importar prompts Rovo com o Agente Arquiteto de Soluções, o YAML colado com dois prompts e a linha 2 prompts lidos: Revisão de APIs; Checklist de segurança.](../imagens/regras-12-importar.png)

O **Resultado da importação** lista cada regra, a versão e o resultado: **Criado como rascunho** ou **Já importado, nada mudou**.

![Resultado da importação: 2 criados e 0 ignorados, com ROVO-API-001 v1 e ROVO-SEG-001 v1 Criado como rascunho.](../imagens/regras-13-resultado-da-importacao.png)

Importar de novo a mesma página com o mesmo prompt não cria nada. Uma versão nova de uma regra já importada mantém os agentes dela.

Depois, abra cada regra importada e complete o rascunho. A aba **Origem** mostra a página, a data da captura e o prompt original.

![Aba Origem da regra ROVO-API-001: v1 Importada de um prompt Rovo, com a Página do Confluence Revisão de APIs, Capturado em, Importada por ana e o Prompt original.](../imagens/regras-14-origem.png)

Nas imagens desta seção, as páginas e os prompts Rovo são de exemplo.
