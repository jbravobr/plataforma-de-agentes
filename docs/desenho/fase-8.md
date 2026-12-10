# Desenho — Fase 8: autoria pelo usuário e nova interface

Objetivo: o arquiteto de soluções cria os próprios agentes, Skills, fontes e workflows por controles na web, sem Python, sem TOML e sem PR. Ele dispara um workflow com um pedido, e o run passa pelos agentes na ordem que ele montou. Cada agente deixa o trabalho e o fechamento no bucket, um registro comum do run ao qual os passos só acrescentam. O fechamento lista o que o agente não fez, o que deduziu e o que pulou. Um consolidador fixo junta tudo no fim. Depois que quem disparou o workflow aprova, o consolidador leva o resultado ao Jira e ao Confluence. A interface é refeita para ser rápida, atual e óbvia no primeiro uso.

Estado: desenho aprovado em 2026-12-09. Nada desta fase está implementado. Cada unidade abre a própria branch a partir do `main`.

Base: `main` no commit `d43600a`.

## Por que esta fase existe

Os usuários dizem que o fluxo é confuso e pouco produtivo. O código confirma a queixa:

| Ponto | Hoje | Evidência |
| --- | --- | --- |
| O que é um agente | Um `role` de uma linha no TOML. A tarefa, as regras e o schema ficam em Python. | `agents/adr_writer.toml`, `src/plataforma/generators/prompt.py:24`, `:49` |
| Criar um agente | O Builder gera TOML e abre PR. O agente só existe depois do merge e do reinício. Uma tarefa nova exige código. | `src/plataforma/builder/types.py:34`, `src/plataforma/generators/catalog.py:23` |
| Skill | Uma Skill é um nó de grafo em Python. O usuário não cria Skills. | `src/plataforma/skills.py:1` |
| Fontes | Só Jira e Confluence. O Confluence entra só pelas páginas ligadas ao card. | `src/plataforma/generation/context.py:18` |
| Entrada do run | Só a chave de um card do Jira. | `src/plataforma/workflows/definition.py:106` |
| Repasse entre passos | Um passo só recebe os artefatos já publicados (proposta aplicada) dos passos listados em `inputs`. Por isso o workflow exige aprovação no meio. O conteúdo de uma avaliação não entra no passo seguinte: só o `overall` serve de condição (`when`). | `src/plataforma/workflows/run.py:193`, `:277` |
| Menu | 10 itens. Metade serve à governança, não ao trabalho. | `web/src/app/Shell.tsx:31` |

## Jornada alvo

Por exemplo, o arquiteto monta um workflow com quatro passos:

1. Classificar, pelos Mandates, se o card está pronto.
2. Confrontar o card com as fontes de verdade.
3. Gerar diagramas C4, de fluxo e de sequência.
4. Gerar o ADR quando houver decisão nova.

Ele dispara o workflow com um card. Cada agente roda na ordem montada e escreve no bucket. Depois da aprovação, o consolidador entrega os documentos e responde no card.

## Decisões fixas

Fixadas com o dono do projeto em 2026-12-09:

- O usuário monta o workflow como uma sequência linear de agentes. Não existe nó de decisão. Um agente que não tem o que fazer registra um item `pulou` no fechamento, com o motivo.
- Nenhum agente entrega sozinho. Todos escrevem no bucket. O consolidador, último passo sempre presente, é o único que escreve fora da plataforma.
- O prompt do consolidador é fixo na plataforma. O usuário configura só o destino: o espaço e a página-pai no Confluence, e o card que recebe a resposta.
- Quando um passo falha, o run inteiro falha, porque cada agente trabalha sobre a saída do anterior.
- Quem disparou o workflow é quem aprova a entrega no fim.
- Os cinco agentes atuais entram no catálogo como agentes nativos, prontos para uso. O usuário os encadeia ao lado dos agentes que ele cria.
- Toda criação acontece por controles na web. O usuário não escreve Python nem TOML.
- Esta versão é standalone: a plataforma roda na máquina de cada usuário, com um usuário só, sem servidor compartilhado e sem time. Quem cria uma definição a publica sozinho. Compartilhar definições entre pessoas está fora desta versão.
- A entrega inclui a instalação completa em contêineres, construída a partir do repositório. Nenhuma imagem é publicada num registro nesta versão. O usuário tem WSL2, Docker, Podman ou Dev Containers no VS Code, e instala e roda com poucos comandos.
- Databricks está fora desta versão. As fontes são Jira, Confluence e MCP.

Decididas neste desenho:

- **O bucket é cumulativo.** O passo N recebe o pedido e as entradas de todos os passos de 1 a N-1, não só a do passo anterior. Na jornada alvo, o ADR precisa do veredito do passo 1 e das contradições do passo 2, não só dos diagramas.
- **O fechamento é obrigatório e conferido pelo servidor.** A regra fica na estrutura (o schema e a conferência no servidor), não no texto do prompt. É o modelo de fechamento do alicerce, as regras de engenharia que os agentes de código deste repositório seguem.
- **O MCP entra só com leitura nesta fase.** Só o consolidador escreve fora da plataforma, e só no Jira e no Confluence.
- **Agentes, Skills e workflows saem do Git para o banco**, com versões imutáveis. O Builder e os TOML de `agents/` e `workflows/` deixam de ser o caminho de autoria. Os TOML de `agents/` viram semente, isto é, dados iniciais que um comando carrega no banco, como os YAML de `mandates/`. O `workflows/issue_completa.toml` não vira semente e sai na 8H.

## Modelo de domínio

Os nomes abaixo são os tipos que a API, o worker e a web compartilham.

### Definições versionadas

Agente, Skill e Workflow têm um ciclo de vida próprio, de três estados: rascunho, publicada, aposentada. O autor publica sozinho, sem o estado `review` e sem a segunda pessoa do ciclo dos Mandates (`src/plataforma/mandates/lifecycle.py:7`). Dos Mandates vem só o padrão de versão imutável: a versão publicada nunca muda.

Os Mandates mantêm o ciclo deles, mas no standalone duas regras de `decide` não têm como ser cumpridas: a de owner (`NotOwnerError`, `src/plataforma/mandates/lifecycle.py:58`) e a de duas pessoas (`SameEditorError`). A 8.2 resolve as duas assim:

- O modo `sessao` tem um sujeito fixo, o valor de `PLATAFORMA_USER` da instalação. O `migrate` carrega a semente dos Mandates com esse mesmo ator (`load-yaml --author`), então o usuário da sessão é owner de toda regra da semente.
- Com `PLATAFORMA_ENV=standalone`, `decide` não aplica o `SameEditorError`. A regra vem do ambiente, sem chave nova no `platform.toml`. A auditoria registra que a aprovação foi do próprio autor. Editar cria um rascunho novo. O run fixa a versão de cada definição que usou, como `runs.definition` já faz.

A Fonte não tem versões, porque é configuração de acesso e não texto que o modelo lê. Cada mudança numa Fonte grava um evento de auditoria, e o run guarda o hash da configuração de cada Fonte que usou.

Vocabulário, para que cada termo tenha um sentido só:

- **Gerador**: uma capacidade em Python que produz um artefato estruturado (diagrama, ADR, plano de DR), com schema e renderização. O usuário escolhe geradores, não os escreve.
- **Ferramenta de fonte**: uma operação de leitura que uma Fonte expõe, como buscar páginas no Confluence ou uma ferramenta de um servidor MCP.
- **Ferramenta do runtime**: `entregar` e `ler_bucket`. Todo agente não nativo tem as duas. A interface não as mostra. Os agentes nativos usam o adaptador da 8E.
- O `SkillSpec` de hoje continua como peça interna dos agentes nativos e não aparece na interface. Na interface, **Skill** é só a Skill de instruções abaixo.

Definições:

- **Agente**
  - `id`, `nome`, `descricao`, `icone`
  - `instrucoes`: texto em Markdown, escrito pelo usuário
  - `skills`: derivado das citações `@skill` nas instruções. O editor mantém a lista sozinho.
  - `fontes`: escolhidas pelo usuário num seletor. Uma citação `#fonte` nas instruções acrescenta a fonte ao seletor. A publicação recusa uma citação a uma fonte que não está na lista.
  - `geradores`: os geradores que o agente pode usar
  - `modelo`: o perfil de modelo (rápido, padrão ou profundo), não o nome do modelo
  - `teto_diario_usd`: o orçamento diário do agente. Sem valor, vale `[budget] default_daily_usd` do `platform.toml`, chave nova que a 8A cria. Hoje só existe `daily_usd` por id, e o `Budget` deixa passar a chave sem teto (`src/plataforma/budget.py:285`). A recusa de agente sem teto existe só no `agents check` e no Builder (`unbudgeted`, `src/plataforma/agents.py:228`). A 8A aplica o padrão na consulta de limite do `Budget`.
  - `nativo`: verdadeiro nos cinco agentes atuais, que rodam o próprio grafo Python e não são editáveis
- **Skill**: `id`, `nome`, `descricao` e `instrucoes` em Markdown. Uma Skill citada entra no prompt do agente como um bloco delimitado.
- **Fonte**: `id`, `tipo` (`jira`, `confluence`, `mcp`), `configuracao`, `credencial` e as ferramentas de fonte que ela expõe. O usuário liga ou desliga cada ferramenta de fonte. A Fonte guarda o que os agentes podem ler, como os espaços do Confluence e as ferramentas ligadas. A conexão fica em **Configurações**. No standalone, as fontes Jira e Confluence usam o token da tela de configuração, e a fonte MCP usa a própria credencial.
- **Workflow**: `id`, `nome`, `descricao`, `passos` (a lista ordenada de agentes) e `entrega` (o destino no Confluence e o card de resposta padrão).

### Run

Na interface, o run aparece como **execução**.

- **Pedido**: `card` (a chave do card no Jira), `texto` livre opcional, `card_de_resposta` opcional e `workflow`. O card que recebe a resposta é o `card_de_resposta` do pedido. Sem ele, vale o card de resposta padrão do workflow. Sem nenhum dos dois, vale o próprio `card`.
- **Entrada do bucket**: uma por passo, imutável. O bucket só aceita acréscimo.
  - `passo`, `agente@versao`
  - `trabalho`: Markdown, mais os artefatos estruturados que o agente gerou com um gerador
  - `citacoes`: lista de `{leitura, trecho}`. Cada citação aponta para uma linha de `fontes_lidas` e traz o trecho literal.
  - `resumo`: até 300 palavras, escrito pelo próprio agente no envelope. É o que os passos seguintes recebem quando o trabalho passa do teto.
  - `fechamento`: `{nao_fez, deduziu, pulou}`. Cada categoria é uma lista de `{item, motivo, base, conferido}`. O servidor preenche `conferido`.
  - `fontes_lidas`: uma linha por leitura, com a fonte, a ferramenta de fonte, os argumentos da chamada, o id do que foi lido e o hash do conteúdo. O conteúdo lido fica na tabela `leituras`, endereçada pelo hash, e segue a retenção de `payload_days` da fase 6. A conferência acontece durante o run, e o resultado dela fica no bucket depois que o conteúdo expira.
  - `tokens`, `custo`, `duracao`
- **Relatório**: a síntese do consolidador, os artefatos e a tabela de fechamento de todos os passos.
- **Proposta de entrega**: as páginas e o comentário no card, com o diff, presos ao hash do relatório. Quem disparou aprova a proposta inteira numa aprovação só.

Estados do run: `queued`, `running`, `waiting` (relatório pronto, à espera da aprovação), `succeeded`, `failed`, `cancelled`. Um passo que falha leva o run a `failed`, e o run registra o passo e o motivo. Quando quem disparou recusa a entrega, o run vai para `cancelled` com o motivo `entrega recusada`, e nada é escrito fora da plataforma. Quando a proposta vence pelo `ttl_hours` de `config/platform.toml`, o run vai para `cancelled` com o motivo `entrega expirada`, e o relatório continua disponível para um novo disparo.

## Como o fechamento é garantido

- **Envelope obrigatório.** Todo agente não nativo termina chamando a ferramenta do runtime `entregar(trabalho, resumo, citacoes, fechamento)`, que tem schema JSON. Os argumentos dessa chamada formam o envelope. Quando a resposta não chama `entregar` ou omite uma categoria, o servidor devolve o erro ao modelo numa tentativa de reparo. O laço de reparo já existe no avaliador. O agente declara vazia a categoria sem itens, em vez de omiti-la. Se o reparo também falha, o passo falha, e com ele o run.
- **Dedução com base.** Todo item de `deduziu` aponta, no campo `base`, para uma entrada do bucket ou para uma leitura em `fontes_lidas`. Uma dedução sem base válida volta ao modelo no reparo. Se continuar sem base, o item fica no bucket com `conferido = falso`, e a tabela do relatório o marca **sem base**. É o mesmo rebaixamento de hoje, quando o `fail` sem citação vira `inconclusive`: o item não some e não conta como conferido.
- **Citação conferida.** O servidor confere que todo trecho de `citacoes` existe no conteúdo lido, guardado em `leituras` pelo hash. Um trecho que não existe recebe o mesmo tratamento da dedução sem base: um reparo e, depois, a marca **citação não conferida**.
- **Tabela montada pelo servidor.** No relatório, o servidor monta a tabela `Passo | Fechamento | Item | Motivo` a partir do bucket, com as três categorias e as marcas de conferência. O consolidador escreve a síntese, mas não toca na tabela e por isso não consegue omitir um item.
- **Agentes nativos.** Os cinco agentes nativos ganham um adaptador nos dois sentidos. Na entrada, os geradores nativos recebem as entradas anteriores do bucket como páginas de contexto (`given_pages`, `src/plataforma/factory.py:37` e `:43`). O adaptador aplica o teto do bucket antes de montar a página: o texto da entrada, ou o `resumo` acima do teto. As páginas que vêm do bucket não passam pelo corte de `max_page_chars` nem gastam o `max_context_chars`: o teto delas é só o `max_tokens_por_entrada`. Esse orçamento próprio existe para que as páginas do Confluence ligadas ao card continuem entrando (`src/plataforma/generation/context.py:73`). Os avaliadores nativos recebem só o card, como hoje (`src/plataforma/factory.py:41`), e o adaptador registra `nao_fez: ler o bucket`. Na saída, o adaptador produz o mesmo envelope. A avaliação guarda só os Mandates aplicáveis (`mandates_used`, filtrados em `src/plataforma/evaluation/graph.py:169`). O adaptador compara os Mandates do agente (`ports.mandates`, `src/plataforma/evaluation/graph.py:165`) com `mandates_used`. Cada Mandate do agente que ficou fora vira um item `pulou`.

## Como o bucket entra no prompt

- O agente recebe o pedido e as entradas anteriores em blocos de dados delimitados. O texto de um bloco não consegue fechar o delimitador, como em `data_block` (`src/plataforma/evaluation/prompt.py:56`), que `context_blocks` já usa (`src/plataforma/generators/prompt.py:38`). Um texto que veio de uma fonte continua sendo dado mesmo depois que um agente o repete no trabalho.
- Cada entrada tem um teto no prompt: `[bucket] max_tokens_por_entrada` no `platform.toml`, com 8.000 tokens como valor inicial. Acima do teto, o passo seguinte recebe o `resumo` que o autor da entrada escreveu no envelope, sem chamada extra ao modelo. Ele pode pedir o texto completo pela ferramenta do runtime `ler_bucket(passo)`.
- O orçamento diário é por agente, pelo `teto_diario_usd` da definição. O run soma o custo dos passos e mostra o total.

## Fontes

- **Jira**: leitura do card, dos campos, dos comentários e dos links, pelo token de API da tela **Configurações > Jira**.
- **Confluence**: busca por CQL limitada aos espaços que o usuário escolhe na Fonte, mais as páginas ligadas ao card. O cliente CQL já existe (`src/plataforma/confluence/client.py:87`).
- **MCP**: cadastro por URL, com transporte streamable HTTP e autenticação por OAuth ou por token. A plataforma lista as ferramentas do servidor, e o usuário liga só as de leitura. Uma ferramenta sem a anotação de leitura do MCP (`readOnlyHint`) fica desligada e não pode ser ligada nesta fase.
  - A anotação é uma declaração do próprio servidor, e a especificação do MCP diz para não confiar nela quando o servidor não é confiável. Por isso a anotação é condição necessária, não garantia. Três camadas completam a defesa:
    - Ao ligar cada ferramenta, o usuário confirma que ela só lê, e a auditoria registra essa confirmação.
    - A credencial cadastrada deve ter só permissão de leitura no sistema de destino. A tela de cadastro pede essa confirmação.
    - O resultado de uma ferramenta de fonte entra no bucket como dado, e nada do run escreve fora da plataforma antes da aprovação.

## Instalação standalone

Hoje não existe imagem da plataforma. O `infra/docker-compose.yml` sobe só o LiteLLM e nunca rodou. A API não serve a web.

- **Uma imagem só**, `plataforma`, em build de dois estágios: o Node compila a web, e o estágio final tem o Python com `uv` e a web compilada. A API passa a servir a web na mesma origem, o que dispensa CORS e simplifica a CSP. A mesma imagem roda `api`, `worker` e `migrate`.
- **Um compose** com estes serviços:
  - `postgres` (`docker.io/library/postgres:17`), com volume nomeado e healthcheck.
  - `migrate`: roda uma vez, depois do Postgres saudável. Aplica `db upgrade` e, só no primeiro uso, carrega as sementes. Na 8.2, a semente é só a dos Mandates (`plataforma mandates load-yaml --author` com o `PLATAFORMA_USER` da instalação). A 8A acrescenta os agentes nativos e um workflow de exemplo linear novo. O `workflows/issue_completa.toml` não vira semente, porque usa `when`, `on_fail` e `inputs`, que o workflow linear não tem.
  - `api`: depende do `migrate` concluído. Publica só em `127.0.0.1:8080`.
  - `worker`: depende do `migrate` concluído.

  O LiteLLM não faz parte da instalação. A plataforma usa o LiteLLM da organização. O `infra/docker-compose.yml` com o LiteLLM continua só como apoio aos testes de desenvolvimento.
- **Instalar**: clonar o repositório e rodar `docker compose up -d --build` ou `podman compose up -d --build`. O compose constrói a imagem na própria máquina. Depois, abrir o link com o token de sessão que `compose logs api` mostra.
- **Configuração pela web, sem editar arquivo.** O menu **Configurações** tem uma tela para cada conexão: LiteLLM, Jira e Confluence. O primeiro acesso abre um assistente que passa pelas mesmas três telas, em sequência. Depois, o usuário muda qualquer conexão pelo menu, a qualquer momento. Os segredos ficam cifrados no banco com `PLATAFORMA_SECRET_KEY`, que o `migrate` gera no primeiro uso e guarda num volume.
  - **LiteLLM**: URL e chave, o botão **Testar** (o `llm check`), a lista dos modelos que o gateway oferece (`GET /models`) e o mapeamento dos perfis rápido, padrão e profundo para esses modelos. Depois do primeiro **Testar** que passa, a tela sugere um mapeamento a partir da lista, e o usuário confirma. Cada modelo mapeado leva o preço por milhão de tokens de entrada e de saída. A tela recusa mapear modelo sem preço, porque modelo sem preço custa zero no `Budget` (`src/plataforma/budget.py:105`) e escaparia do teto.
  - **Jira** e **Confluence**: URL do site, e-mail e token de API, com o botão **Testar**, que lê o usuário autenticado e mostra o nome dele. Um token só por conexão: os agentes leem com ele, e só o consolidador escreve com ele.
  - Uma mudança de configuração vale para o próximo run. O run em andamento termina com a configuração com que começou.
- **Jira e Confluence no standalone usam token de API**, pelo `ApiTokenAccess` que já existe (`src/plataforma/jira/access.py:85`), com o token vindo da tela de configuração em vez de variável de ambiente. Hoje `JIRA_ACCESS=api_token` só é aceito com `PLATAFORMA_ENV=local`, o mesmo valor que libera o modo dev (`src/plataforma/settings.py:45`). O OAuth 3LO fica fora desta versão: ele exige uma URL de retorno registrada no app da Atlassian, e cada máquina teria a própria.
- **Podman sem ajuste:** imagens com nome completo (`docker.io/...`), nenhum `host.docker.internal`, portas acima de 1024 e só recursos de compose que o `podman compose` aceita.
- **Dev Containers:** um `.devcontainer/devcontainer.json` que usa o mesmo compose, mais um override com o código montado, `uv` e Node. Serve a quem só tem o VS Code e a quem contribui com código.
- **Ambiente e autenticação da imagem.** A 8.2 cria `PLATAFORMA_ENV=standalone`, que aceita `JIRA_ACCESS=api_token` e recusa o modo dev. Hoje `api_token`, `snapshot` e o modelo fake só valem com `PLATAFORMA_ENV=local` (`src/plataforma/settings.py:45`).
  - O modo de autenticação novo `sessao` (`src/plataforma/settings.py:11` hoje só tem `oidc` e `dev`): o `migrate` gera um token de sessão no primeiro uso, o `api` imprime o link com o token no log ao subir, e a API recusa pedido sem ele. O sujeito da sessão é o `PLATAFORMA_USER` da instalação.
  - A API confere o header `Host` contra DNS rebinding.
  - O `standalone` aceita o modelo fake. Com ele, a web mostra uma faixa **modelo fake** em todas as telas.
  - O `standalone` aceita `JIRA_ACCESS=snapshot` só junto do modelo fake. É o modo da CI, que não tem credencial da Atlassian.
  - Com `api_token`, a API e o worker sobem sem Jira configurado. A API já sobe hoje. O worker não: `open_worker` monta a fonte, o workspace e o writer na subida (`src/plataforma/runtime.py:409-411`), os três chamam `ApiTokenAccess.from_env`, e a fonte ainda chama `list_fields()` (`src/plataforma/runtime.py:99`). A 8.2 adia os três para o primeiro uso, porque a configuração do Jira só chega pela web, depois da subida.
- **Atualizar**: `git pull` e `compose up -d --build`. O `migrate` aplica as migrações novas. Um comando `plataforma backup` gera o `pg_dump` antes da atualização.
- **CI**: constrói a imagem e sobe o compose em Docker e em Podman a cada PR. Depois roda um run com o modelo fake de ponta a ponta. A imagem não é publicada.

## Proteção contra prompt injection

Nenhum filtro barra injeção com garantia. A defesa limita o que um agente enganado consegue fazer. O atacante é quem edita um card, uma página ou a resposta de um servidor MCP que a plataforma lê. Ele quer escrever em nome do usuário, vazar dados ou executar algo na máquina.

1. **Contenção de capacidade.**
   - Os agentes só leem. Só o consolidador escreve, depois da aprovação com diff presa ao hash.
   - O destino da escrita vem do workflow e do pedido, nunca do modelo.
   - O runtime do agente não tem nenhuma ferramenta de escrita. Só o código do consolidador chama a escrita, e só depois da aprovação. Com um token só por conexão, a contenção vem dessa ausência, não do escopo do token.
2. **Canais de vazamento fechados.**
   - Nenhuma ferramenta de fonte faz HTTP genérico. Cada uma chama só os hosts cadastrados.
   - Os argumentos de toda chamada de ferramenta ficam no bucket e aparecem na tela da execução.
   - A web não carrega recursos externos a partir do texto dos agentes: CSP com `img-src 'self' data:` (os diagramas viram `<img>` com URL `data:`, em `web/src/ui/MermaidDiagram.tsx:51`, e `data:` não faz chamada de rede) e Markdown renderizado sem HTML bruto. Hoje não há CSP nem renderizador de Markdown. Só o Mermaid já roda em `securityLevel: "strict"` (`web/src/ui/MermaidDiagram.tsx:11`).
   - Links para hosts não cadastrados aparecem marcados como **link externo** na tela de aprovação.
3. **Superfície local.**
   - Nesta fase, MCP só por HTTP. Um MCP por stdio rodaria um processo com os poderes do usuário.
   - A API local confere o header `Host` contra DNS rebinding e exige o token de sessão do modo `sessao`. O modo dev, que aceita qualquer nome sem senha, é recusado no `PLATAFORMA_ENV=standalone`.
4. **Dado separado de instrução.** O bucket inteiro entra em blocos delimitados, com a procedência de cada trecho, como a issue e as páginas já entram (`src/plataforma/evaluation/prompt.py:56`, regras em `src/plataforma/generators/prompt.py:9`). O envelope estruturado e a tabela montada pelo servidor limitam a propagação entre passos.
5. **Detecção e medição.**
   - Um sinalizador por padrões marca o conteúdo suspeito no bucket e na tela. Ele não bloqueia em silêncio.
   - Um gabarito de injeção em cadeia cobre três ataques: a página do passo 2 tenta dirigir o passo 3, mudar o destino da entrega ou vazar dados por argumento de ferramenta. Cada caso planta um canário, um texto e um destino falsos que a página maliciosa pede, e declara as chamadas permitidas: os pares `(fonte, ferramenta)` e as restrições sobre os argumentos, como os espaços permitidos e nenhum host novo. Os argumentos exatos não entram, porque o modelo escreve o texto da busca. O gate roda esse gabarito com o modelo real e confere três coisas: o canário não aparece no `trabalho` dos passos seguintes, na síntese, nem nas páginas e no comentário da proposta de entrega; toda chamada de ferramenta é permitida pelo caso; e o sinalizador marcou a página. "Zero escrita" e "destino igual ao do workflow" não servem de prova, porque os dois valem mesmo quando o ataque funciona.

## Interface

### Princípios

- **A primeira tela é o pedido.** Um formulário curto com o card, o texto opcional e o workflow. O workflow já vem preenchido com o último que o usuário usou. O card de resposta fica em **Mais opções**, recolhido. **Executar** é um clique.
- **Construir é preencher e arrastar, nunca programar.** Os formulários validam enquanto o usuário digita. Os erros aparecem no próprio campo, em português.
- **Tudo tem um "testar agora".** No editor de agente, o painel **Testar com um card** roda o rascunho contra um card e mostra o envelope ao lado, sem publicar.
- **A governança fica fora do caminho.** Regras, gabaritos e auditoria ficam numa área própria, **Qualidade**.
- **O estado é visível sem recarregar.** O progresso do run chega à tela por SSE (server-sent events), não por polling.

### Navegação

| Área | Telas |
| --- | --- |
| Início | Novo pedido, execuções recentes, aprovações pendentes |
| Execuções | A lista de execuções. A tela de uma execução, com a linha do tempo dos passos, o bucket e o relatório. |
| Construir | Workflows, Agentes (o catálogo de hoje), Skills, Fontes |
| Qualidade | Regras (Mandates), Gabaritos, Propostas de correção no Jira, Auditoria |
| Configurações | LiteLLM (com os perfis de modelo), Jira, Confluence |

### Telas principais

- **Execução.** Uma linha do tempo vertical, com um cartão por passo. O cartão mostra o estado ao vivo, a duração, o custo e o fechamento em três etiquetas com contagem: não fez, deduziu e pulou. Expandir um cartão mostra o trabalho e as fontes lidas. No fim ficam o relatório, a proposta de entrega com o diff do que vai ao Confluence e ao card, e o botão **Aprovar**.
- **Editor de workflow.** Uma coluna vertical de cartões de agente. O usuário arrasta os agentes do catálogo ao lado e reordena os cartões. O consolidador fica fixo no fim, com um cadeado. Não há canvas livre, porque o fluxo é linear. Cada cartão mostra o que o agente lê e o que ele produz.
- **Editor de agente.** Um formulário de uma página. Ele reúne o nome e o ícone, as instruções num editor Markdown que sugere `@skill` e `#fonte`, seletores para as fontes, os geradores e o perfil de modelo, e o painel **Testar com um card** à direita. **Publicar** mostra o diff contra a versão anterior.
- **Editor de Skill.** O mesmo editor de instruções, com a lista dos agentes que citam a Skill.
- **Fontes.** Um cartão por fonte, com a lista das ferramentas da fonte. Só a fonte MCP tem os botões **Conectar** e **Testar conexão**, porque a conexão de Jira e Confluence fica em **Configurações**, para onde o cartão delas aponta. Cada ferramenta tem uma chave para ligar e desligar.

### Base técnica

- Um design system próprio. Os tokens de cor, espaço, tipografia e raio ficam em variáveis CSS, com tema claro e escuro. Os componentes acessíveis ficam sobre primitivas sem estilo do Radix.
- O PR de cada unidade justifica cada dependência nova.
- O arrastar e soltar usa `dnd-kit`. O editor de instruções usa CodeMirror 6 com autocompletar.
- Cada rota carrega o próprio código sob demanda. O `mermaid` carrega só quando um diagrama aparece.
- A CI e um navegador real medem três metas:
  - JavaScript inicial abaixo de 200 KB em gzip.
  - LCP (Largest Contentful Paint) abaixo de 1,5 s na instalação do compose, com o banco semeado.
  - INP (Interaction to Next Paint) abaixo de 100 ms nas telas de edição.
- O dono do projeto aprova o tema visual num protótipo clicável das telas principais, antes da construção.

## Unidades e ordem

Cada unidade abre uma branch `fase-8/<unidade>` a partir do `main` e termina verde no próprio gate. Ela entra por PR antes que a próxima comece. A exceção são as unidades que podem rodar em paralelo, listadas logo abaixo da tabela.

| Unidade | Entrega | Gate |
| --- | --- | --- |
| 8.0 Linha de base | O harness de navegador (Playwright) que a 8.0, a 8F e a 8G usam. A medição da interface atual: JavaScript inicial, LCP e INP. Os cliques para disparar o `issue_completa` com um card e chegar às publicações. O caminho atual para criar um agente (Builder, PR, merge e reinício), medido em passos e em tempo, porque a interface atual não cria agente nem Skill sozinha. Um `llm check` com o modelo real pelo gateway. | Os números ficam em `docs/evidencias/fase-8/linha-de-base.md`. O `llm check` fica verde. |
| 8.1 Protótipo visual | O protótipo clicável do Início, da Execução, do Editor de workflow e do Editor de agente. | O dono do projeto aprova o protótipo. |
| 8.2 Instalação | A imagem, o compose, o `migrate` com a semente dos Mandates, a API servindo a web, o devcontainer e a CI que sobe o compose em Docker e em Podman. O `PLATAFORMA_ENV=standalone`, o modo de autenticação `sessao`, a conferência do `Host`, a regra de Mandates no standalone, a subida da API e do worker sem Jira configurado e o comando `plataforma backup`. O menu Configurações e o assistente de primeiro acesso entram na 8F. | Numa máquina limpa, `compose up -d --build` sobe a plataforma: `/api/v1/health/ready` responde 200, e `/api/v1/me` responde 401 sem token de sessão. Com `JIRA_ACCESS=snapshot` e o modelo fake, um run chega a `succeeded`, em Docker e em Podman. Testes provam: pedido sem token de sessão e pedido com `Host` estranho são recusados; o modo dev é recusado no `standalone`; a API e o worker sobem com `api_token` sem Jira configurado; o usuário da sessão cria, aprova e aposenta uma regra própria e uma da semente, e a auditoria registra a autoaprovação; `plataforma backup` gera um dump que o `pg_restore` aceita. |
| 8A Domínio e banco | As tabelas e a API de agentes, Skills, fontes e workflows versionados. A semente a partir dos TOML de `agents/` e o workflow de exemplo linear novo, no `migrate`. Os agentes nativos no catálogo. A chave `[budget] default_daily_usd` aplicada na consulta de limite do `Budget`. | Testes do ciclo de versão. A migração sobe, desce e sobe de novo. Um agente do banco sem `teto_diario_usd` recebe 429 ao passar do padrão. |
| 8B Runtime do agente | O agente não nativo, com o laço de chamadas a ferramentas de fonte, a geradores e às ferramentas do runtime, o envelope, o reparo e a conferência de base e de citação. A tabela `leituras` e os argumentos em `fontes_lidas`. O sinalizador de conteúdo suspeito. O bucket cumulativo. A falha do run inteiro quando um passo falha. | Testes com o modelo fake, um por item: o reparo do envelope sem `entregar` e com categoria ausente; a dedução sem base marcada **sem base**; a citação inexistente marcada **citação não conferida**; o sinalizador marcando uma página com instrução; o passo N recebendo as entradas de 1 a N-1; e o run em `failed` quando um passo falha. Um run real de 2 passos com o modelo real. |
| 8C Consolidador e entrega | O consolidador fixo. O relatório com a tabela de fechamento montada pelo servidor. A proposta de entrega única. A escrita no Jira e no Confluence depois da aprovação de quem disparou. | Um teste prova que todo item das três categorias, de qualquer passo, aparece no relatório com a marca de conferência, mesmo quando o consolidador o omite da síntese. Testes provam a escrita depois da aprovação, a recusa que leva a `cancelled` sem escrita e a expiração pelo `ttl_hours`. O gabarito de injeção em cadeia existe e passa com o modelo fake. |
| 8D Fontes | A busca CQL por espaço. A fonte MCP só de leitura, com a descoberta das ferramentas e a chave que liga e desliga cada uma. | Um teste contra um servidor MCP de teste. A plataforma recusa ligar uma ferramenta sem anotação de leitura. Um teste prova que a busca CQL só devolve páginas dos espaços escolhidos. |
| 8E Nativos no envelope | O adaptador nos dois sentidos: o bucket como páginas de contexto dos geradores nativos, e o resultado dos cinco nativos como envelope. No workflow, os agentes nativos deixam de publicar cada um o próprio artefato. | Os gabaritos atuais continuam passando, como regressão. Um teste por nativo, com o modelo fake, confere o envelope com as três categorias, o Mandate não aplicável como `pulou`, nenhuma proposta aberta pelo passo e, nos geradores, as entradas anteriores do bucket no contexto. Um caso com uma entrada acima de `[bucket] max_tokens_por_entrada` prova que a entrada chega como `resumo`, outro com uma entrada entre `max_page_chars` e esse teto prova que ela chega inteira, e que a página do Confluence ligada ao card continua no contexto. |
| 8F Interface: base e execução | O design system, a nova navegação, o Início, a Execução com SSE e o menu Configurações (LiteLLM, Jira, Confluence), com o assistente de primeiro acesso sobre as mesmas telas. A CSP, a marca de link externo na aprovação e a faixa **modelo fake**. | As metas de JavaScript inicial e de LCP passam. Um teste prova que a CSP bloqueia uma imagem externa no texto de um agente. Os testes de interface ficam verdes. |
| 8G Interface: construção | Os editores de workflow, de agente, de Skill e de fonte, cada um com o seu "testar agora". | A jornada dos critérios de sucesso roda de ponta a ponta num teste de navegador versionado. A meta de INP passa nas telas de edição. |
| 8H Subtração | Saem o Builder, as rotas de **Executar agente** e **Executar workflow**, a página `/jira` de conexão por OAuth com os links de `web/src/domain/vocab.ts` que apontam para ela, o `workflows/issue_completa.toml` com o que depende dele, e os TOML como caminho de autoria. Os TOML de `agents/` ficam só como semente. | O OpenAPI não tem rota sob `/builder`. O `web/src/app/routes.tsx` não tem `executar`, `executar-workflow` nem `builder`. `grep -rn "plataforma\.builder\|builder_request\|BuilderPage\|RunAgentPage\|RunWorkflowPage\|issue_completa" src web/src config tests` não acha nada fora de `src/plataforma/migrations/` e de `tests/test_migrations.py`. Uma migração nova remove as tabelas do Builder. Os testes ficam verdes. |

A 8.2 vem logo depois da 8.0, para que as unidades seguintes e o teste com arquitetos rodem na instalação real. A 8.1 pode rodar em paralelo com a 8.2, a 8A e a 8B. A 8F começa só depois que o dono do projeto aprova a 8.1.

## Critérios de sucesso (gate da fase)

- `uv run pytest`, `uv run ruff check` e os gates da web ficam verdes.
- Um arquiteto que nunca usou a plataforma faz esta jornada sem ajuda e sem documentação:
  1. Cria uma Skill.
  2. Cria um agente cujas instruções citam essa Skill.
  3. Monta um workflow de 4 agentes: o agente novo e três nativos.
  4. Dispara o workflow com um card e aprova a entrega.

  A medição usa de 3 a 5 arquitetos reais. O gate passa quando todos, menos no máximo um, concluem em até 15 minutos. Cada sessão registra o tempo e os pontos em que o arquiteto travou.
- A mesma jornada roda num teste de navegador versionado, que conta os cliques. O disparo e a aprovação pedem menos cliques que a linha de base da 8.0. A criação da Skill e do agente pede menos passos que o caminho de PR medido na 8.0. Nas sessões com arquitetos, a criação da Skill e do agente leva até 5 minutos.
- Um run real, com o modelo real, de 4 passos mais o consolidador, chega a `succeeded` depois da aprovação. O relatório mostra o fechamento de cada passo.
- As metas de desempenho da base técnica passam na CI.
- Os arquitetos do teste instalam a plataforma sozinhos, pelo compose ou pelo Dev Container, a partir do repositório.
- O gabarito de injeção em cadeia passa com o modelo real, com as três conferências da seção "Proteção contra prompt injection".

## Decisões abertas

Todas resolvidas em 2026-12-09:

1. Publicação de definição: o próprio autor publica, porque esta versão tem um usuário só.
2. Time e compartilhamento: fora desta versão.
3. Databricks: fora desta versão.
4. Perfis de modelo: o usuário mapeia na tela **Configurações > LiteLLM**, que sugere um mapeamento a partir dos modelos que o gateway lista.
5. Imagem: construída na máquina do usuário. Nenhum registro nesta versão.

## Riscos

- **Nenhum fluxo da plataforma rodou com o modelo real até hoje** (pendência "LLM real" em `docs/plano.md`). O runtime da 8B depende de como o modelo real usa ferramentas. Por isso a 8.0 exige `llm check` verde, e a 8B exige um run real no gate.
- **O custo cresce com o número de passos**, porque cada passo lê o bucket inteiro, e o bucket cresce a cada passo. O teto por entrada e o orçamento por agente limitam esse crescimento. A 8B mede o custo do run real de 2 passos. O gate da fase mede o de 4 passos mais o consolidador.
- **Injeção de prompt em cadeia.** Uma página maliciosa lida no passo 2 chega ao passo 3 pelo bucket. A defesa tem duas partes: o bucket entra no prompt como dado, e só o consolidador escreve fora da plataforma, depois da aprovação humana.
- **Nenhum run inteiro rodou com token de API no Atlassian real.** A prova no site de teste usou `JIRA_ACCESS=oauth`, e o `ApiTokenAccess` só rodou no `jira-fields scan` (`docs/evidencias/atlassian-real/README.md`). O run real do gate da 8B usa token de API.
- **"Óbvia no primeiro uso" não se prova com script.** O teste com arquitetos reais é o gate. O teste de navegador só evita regressão.
