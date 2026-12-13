# Desenho — Fase 8: autoria pelo usuário e nova interface

Este desenho usa os nomes que a interface mostra. O código chama a regra de `Mandate`, o gabarito de `suite`, o fluxo de `workflow`, a habilidade de `Skill`, o Construtor de `builder` e o responsável de `owner`. A tabela completa está em [Nomes no código](../manual/referencia.md#nomes-no-código).

Objetivo: o arquiteto de soluções cria os próprios agentes, habilidades, fontes e fluxos por controles na web, sem Python, sem TOML e sem PR. Ele dispara um fluxo com um pedido, e a execução passa pelos agentes na ordem que ele montou. Cada agente deixa o trabalho e o fechamento no bucket, um registro comum da execução ao qual os passos só acrescentam. O fechamento lista o que o agente não fez, o que deduziu e o que pulou. Um consolidador fixo junta tudo no fim. Depois que quem disparou o fluxo aprova, o consolidador leva o resultado ao Jira e ao Confluence. A interface é refeita para ser rápida, atual e óbvia no primeiro uso.

Estado: desenho aprovado em 2026-12-09. A unidade 8.0M entrou no desenho no mesmo dia. A 8.0 mediu a linha de base e entrou no `main` pelo PR #6, com o `llm check` pendente. A 8.0M entrou pelo PR #7 e fechou a pendência: em 2026-12-12, o `llm check` ficou verde pelo headless, no host e num contêiner do Podman. O `executar_agente`, o servidor MCP do passo e os testes dele existem, e o `executar_agente` rodou com o modelo real em 2026-12-12 (`docs/evidencias/fase-8/provedores.md`). Em 2026-12-13, ele rodou também pela `ponte` a partir de um contêiner do Podman, sem o worker (`docs/evidencias/fase-8/ponte-conteiner/`). O worker no compose fica para o gate da 8B. O gate da 8.0M tem todos os itens medidos.

Depois da 8.0M, o `main` recebeu o redesenho da web (PRs #8 a #11), a correção da durabilidade do passo de fluxo (PR #12), o vocabulário da interface nos documentos (PRs #13 e #15) e o registro do fim anormal do `claude` (PR #14, descrito em [O fim anormal do `claude` fica registrado](#o-fim-anormal-do-claude-fica-registrado)). As unidades 8.1, 8.2 e 8A a 8H não têm entrega. O redesenho da web adiantou parte da 8F (a navegação por áreas, o Início e o trilho dos passos na tela de uma execução), mas não fechou nenhuma unidade. Ainda faltam, entre outros, o progresso da execução por SSE, o menu **Configurações > Modelo**, a CSP e a faixa **modelo fake**. Cada unidade abre a própria branch a partir do `main`, menos a 8.0M, como explica [Unidades e ordem](#unidades-e-ordem).

Base: `main` no commit `d43600a`, antes da 8.0 e da 8.0M. As citações de código valem contra essa base, menos as de `src/plataforma/modelo/provedor.py`, `adr_formato`, `dr_formato` e `src/plataforma/cli/llm.py:104`, que valem contra o `main` no commit `c148029`. Nas seções [Provedores de modelo](#provedores-de-modelo) e [O custo entra no `Budget`](#o-custo-entra-no-budget), "hoje" quer dizer a base, e a 8.0M mudou parte dos pontos que elas descrevem.

## Por que esta fase existe

Os usuários dizem que o fluxo é confuso e pouco produtivo. O código confirma a queixa:

| Ponto | Hoje | Evidência |
| --- | --- | --- |
| O que é um agente | Um `role` de uma linha no TOML. A tarefa, as regras e o schema ficam em Python. | `agents/adr_writer.toml`, `src/plataforma/generators/prompt.py:24`, `:49` |
| Criar um agente | O Construtor gera TOML e abre PR. O agente só existe depois do merge e do reinício. Uma tarefa nova exige código. | `src/plataforma/builder/types.py:34`, `src/plataforma/generators/catalog.py:23` |
| Habilidade | Uma habilidade é um nó de grafo em Python. O usuário não cria habilidades. | `src/plataforma/skills.py:1` |
| Fontes | Só Jira e Confluence. O Confluence entra só pelas páginas ligadas ao card. | `src/plataforma/generation/context.py:18` |
| Entrada da execução | Só a chave de um card do Jira. | `src/plataforma/workflows/definition.py:106` |
| Repasse entre passos | Um passo só recebe os artefatos já publicados (proposta aplicada) dos passos listados em `inputs`. Por isso o fluxo exige aprovação no meio. O conteúdo de uma avaliação não entra no passo seguinte: só o `overall` serve de condição (`when`). | `src/plataforma/workflows/run.py:193`, `:277` |
| Menu | 10 itens. Metade serve à governança, não ao trabalho. | `web/src/app/Shell.tsx:31` |

## Jornada alvo

Por exemplo, o arquiteto monta um fluxo com quatro passos:

1. Classificar, pelas regras, se o card está pronto.
2. Confrontar o card com as fontes de verdade.
3. Gerar diagramas C4, de fluxo e de sequência.
4. Gerar o ADR quando houver decisão nova.

Ele dispara o fluxo com um card. Cada agente roda na ordem montada e escreve no bucket. Depois da aprovação, o consolidador entrega os documentos e responde no card.

## Decisões fixas

Fixadas com o dono do projeto em 2026-12-09:

- O usuário monta o fluxo como uma sequência linear de agentes. Não existe nó de decisão. Um agente que não tem o que fazer registra um item `pulou` no fechamento, com o motivo.
- Nenhum agente entrega sozinho. Todos escrevem no bucket. O consolidador, último passo sempre presente, é o único que escreve fora da plataforma.
- O prompt do consolidador é fixo na plataforma. O usuário configura só o destino: o espaço e a página-pai no Confluence, e o card que recebe a resposta.
- Quando um passo falha, a execução inteira falha, porque cada agente trabalha sobre a saída do anterior.
- Quem disparou o fluxo é quem aprova a entrega no fim.
- Os cinco agentes atuais entram no catálogo como agentes nativos, prontos para uso. O usuário os encadeia ao lado dos agentes que ele cria.
- Toda criação acontece por controles na web. O usuário não escreve Python nem TOML.
- Esta versão é standalone: a plataforma roda na máquina de cada usuário, com um usuário só, sem servidor compartilhado e sem time. Quem cria uma definição a publica sozinho. Compartilhar definições entre pessoas está fora desta versão.
- A entrega inclui a instalação completa em contêineres, construída a partir do repositório. Nenhuma imagem é publicada num registro nesta versão. O usuário tem WSL2, Docker, Podman ou Dev Containers no VS Code, e instala e roda com poucos comandos.
- Databricks está fora desta versão. As fontes são Jira, Confluence e MCP.
- O provedor do modelo real se troca na configuração, sem mudar código. Uma interface tem duas implementações, desacopladas desde o início: o gateway no estilo do LiteLLM, com o formato de mensagens Anthropic (o padrão) ou OpenAI, e o Claude Code em modo headless. A seção [Provedores de modelo](#provedores-de-modelo) detalha as duas.
- As credenciais do headless são as da instalação do Claude Code no host. Elas não são dever da plataforma. A plataforma não guarda, não pede nem monta credencial do Claude.
- A plataforma roda em contêiner, com Docker ou Podman, também numa máquina que tem o Claude Code instalado no host. Para isso existe a ponte no host, que executa o `claude` a pedido da plataforma.
- A ponte responde por SSE (server-sent events).

Fixada com o dono do projeto em 2026-12-10:

- O teto diário de custo de cada agente é opcional e, por padrão, não limita. [O custo entra no `Budget`](#o-custo-entra-no-budget) descreve os dois modos, sem teto e com teto.

Decididas neste desenho:

- **O bucket é cumulativo.** O passo N recebe o pedido e as entradas de todos os passos de 1 a N-1, não só a do passo anterior. Na jornada alvo, o ADR precisa do veredito do passo 1 e das contradições do passo 2, não só dos diagramas.
- **O fechamento é obrigatório e conferido pelo servidor.** A regra fica na estrutura (o schema e a conferência no servidor), não no texto do prompt. É o modelo de fechamento do alicerce, as regras de engenharia que os agentes de código deste repositório seguem.
- **O MCP entra só com leitura nesta fase.** Só o consolidador escreve fora da plataforma, e só no Jira e no Confluence.
- **Agentes, habilidades e fluxos saem do Git para o banco**, com versões imutáveis. O Construtor e os TOML de `agents/` e `workflows/` deixam de ser o caminho de autoria. Os TOML de `agents/` viram semente, isto é, dados iniciais que um comando carrega no banco, como os YAML de `mandates/`. O `workflows/issue_completa.toml` não vira semente e sai na 8H.

Em 2026-12-13, o dono do projeto mandou a discussão sobre o fluxo de agentes para outra sessão: as camadas dos agentes, a definição no Git ou no banco, o orquestrador e os tipos de agente (a linha `2026-12-13T16:19:19Z` da fase `discussao-fluxo`). Até essa sessão, os itens desta seção que tratam da sequência linear, dos tipos de agente e do banco descrevem o desenho aprovado em 2026-12-09, e a sessão pode mudá-los.

## Modelo de domínio

Os nomes abaixo são os tipos que a API, o worker e a web compartilham.

### Definições versionadas

Agente, Habilidade e Fluxo têm um ciclo de vida próprio, de três estados: rascunho, publicada, aposentada. O autor publica sozinho, sem o estado `review` e sem a segunda pessoa do ciclo das regras (`src/plataforma/mandates/lifecycle.py:7`). Das regras vem só o padrão de versão imutável: a versão publicada nunca muda.

As regras mantêm o ciclo delas, mas no standalone duas regras de `decide` não têm como ser cumpridas: a de responsável (`NotOwnerError`, `src/plataforma/mandates/lifecycle.py:58`) e a de duas pessoas (`SameEditorError`). A 8.2 resolve as duas assim:

- O modo `sessao` tem um sujeito fixo, o valor de `PLATAFORMA_USER` da instalação. O `migrate` carrega a semente das regras com esse mesmo ator (`load-yaml --author`), então o usuário da sessão é responsável por toda regra da semente.
- Com `PLATAFORMA_ENV=standalone`, `decide` não aplica o `SameEditorError`. A regra vem do ambiente, sem chave nova no `platform.toml`. A auditoria registra que a aprovação foi do próprio autor. Editar cria um rascunho novo. A execução fixa a versão de cada definição que usou, como `runs.definition` já faz.

A Fonte não tem versões, porque é configuração de acesso e não texto que o modelo lê. Cada mudança numa Fonte grava um evento de auditoria, e a execução guarda o hash da configuração de cada Fonte que usou.

Vocabulário, para que cada termo tenha um sentido só:

- **Gerador**: uma capacidade em Python que produz um artefato estruturado (diagrama, ADR, plano de DR), com schema e renderização. O usuário escolhe geradores, não os escreve.
- **Ferramenta de fonte**: uma operação de leitura que uma Fonte expõe, como buscar páginas no Confluence ou uma ferramenta de um servidor MCP.
- **Ferramenta do runtime**: `entregar` e `ler_bucket`. Todo agente não nativo tem as duas. A interface não as mostra. Os agentes nativos usam o adaptador da 8E.
- O `SkillSpec` de hoje continua como peça interna dos agentes nativos e não aparece na interface. Na interface, **habilidade** é só a habilidade de instruções abaixo.

Definições:

- **Agente**
  - `id`, `nome`, `descricao`, `icone`
  - `instrucoes`: texto em Markdown, escrito pelo usuário
  - `skills`: derivado das citações `@skill` nas instruções. O editor mantém a lista sozinho.
  - `fontes`: escolhidas pelo usuário num seletor. Uma citação `#fonte` nas instruções acrescenta a fonte ao seletor. A publicação recusa uma citação a uma fonte que não está na lista.
  - `geradores`: os geradores que o agente pode usar
  - `modelo`: o `alias` e o `effort`, como na seção `[model]` dos TOML de `agents/` (`agents/adr_writer.toml:8`). O `alias` não é o nome do modelo: cada provedor o traduz, como descreve [Provedores de modelo](#provedores-de-modelo).
  - `teto_diario_usd`: o orçamento diário do agente, opcional. Sem valor, vale `[budget] default_daily_usd` do `platform.toml`, chave nova e opcional que a 8A cria. Sem as duas, o agente não tem teto. A instalação sai sem `default_daily_usd`, e por isso nenhum agente tem teto por padrão. Hoje só existe `daily_usd` por id, e o `Budget` deixa passar a chave sem teto (`src/plataforma/budget.py:285`). A recusa de agente sem teto existe só no `agents check` e no Construtor (`unbudgeted`, `src/plataforma/agents.py:228`). A 8.2 apaga essa recusa, porque a CI roda o `agents check` (`.github/workflows/ci.yml:31`) e o `platform.toml` da instalação não tem `daily_usd`. A 8A aplica o padrão na consulta de limite do `Budget`.
  - `nativo`: verdadeiro nos cinco agentes atuais, que rodam o próprio grafo Python e não são editáveis
- **Habilidade**: `id`, `nome`, `descricao` e `instrucoes` em Markdown. Uma habilidade citada entra no prompt do agente como um bloco delimitado.
- **Fonte**: `id`, `tipo` (`jira`, `confluence`, `mcp`), `configuracao`, `credencial` e as ferramentas de fonte que ela expõe. O usuário liga ou desliga cada ferramenta de fonte. A Fonte guarda o que os agentes podem ler, como os espaços do Confluence e as ferramentas ligadas. A conexão fica em **Configurações**. No standalone, as fontes Jira e Confluence usam o token da tela de configuração, e a fonte MCP usa a própria credencial.
- **Fluxo**: `id`, `nome`, `descricao`, `passos` (a lista ordenada de agentes) e `entrega` (o destino no Confluence e o card de resposta padrão).

### Execução

O código chama a execução de `run`.

- **Pedido**: `card` (a chave do card no Jira), `texto` livre opcional, `card_de_resposta` opcional e `workflow`. O card que recebe a resposta é o `card_de_resposta` do pedido. Sem ele, vale o card de resposta padrão do fluxo. Sem nenhum dos dois, vale o próprio `card`.
- **Entrada do bucket**: uma por passo, imutável. O bucket só aceita acréscimo.
  - `passo`, `agente@versao`
  - `trabalho`: Markdown, mais os artefatos estruturados que o agente gerou com um gerador
  - `citacoes`: lista de `{leitura, trecho}`. Cada citação aponta para uma linha de `fontes_lidas` e traz o trecho literal.
  - `resumo`: até 300 palavras, escrito pelo próprio agente no envelope. É o que os passos seguintes recebem quando o trabalho passa do teto.
  - `fechamento`: `{nao_fez, deduziu, pulou}`. Cada categoria é uma lista de `{item, motivo, base, conferido}`. O servidor preenche `conferido`.
  - `fontes_lidas`: uma linha por leitura, com a fonte, a ferramenta de fonte, os argumentos da chamada, o id do que foi lido e o hash do conteúdo. O conteúdo lido fica na tabela `leituras`, endereçada pelo hash, e segue a retenção de `payload_days` da fase 6. A conferência acontece durante a execução, e o resultado dela fica no bucket depois que o conteúdo expira.
  - `tokens`, `custo`, `duracao`
- **Relatório**: a síntese do consolidador, os artefatos e a tabela de fechamento de todos os passos.
- **Proposta de entrega**: as páginas e o comentário no card, com as diferenças, presos ao código do conteúdo. Quem disparou aprova a proposta inteira numa aprovação só.

Estados da execução: `queued`, `running`, `waiting` (relatório pronto, à espera da aprovação), `succeeded`, `failed`, `cancelled`. Um passo que falha leva a execução a `failed`, e a execução registra o passo e o motivo. Quando quem disparou recusa a entrega, a execução vai para `cancelled` com o motivo `entrega recusada`, e nada é escrito fora da plataforma. Quando a proposta vence pelo `ttl_hours` de `config/platform.toml`, a execução vai para `cancelled` com o motivo `entrega expirada`, e o relatório continua disponível para um novo disparo.

## Como o fechamento é garantido

- **Envelope obrigatório.** Todo agente não nativo termina chamando a ferramenta do runtime `entregar(trabalho, resumo, citacoes, fechamento)`, que tem schema JSON. Os argumentos dessa chamada formam o envelope. Quando a resposta não chama `entregar` ou omite uma categoria, o servidor devolve o erro ao modelo numa tentativa de reparo. O laço de reparo já existe no avaliador. O agente declara vazia a categoria sem itens, em vez de omiti-la. Se o reparo também falha, o passo falha, e com ele a execução.
- **Dedução com base.** Todo item de `deduziu` aponta, no campo `base`, para uma entrada do bucket ou para uma leitura em `fontes_lidas`. Uma dedução sem base válida volta ao modelo no reparo. Se continuar sem base, o item fica no bucket com `conferido = falso`, e a tabela do relatório o marca **sem base**. É o mesmo rebaixamento de hoje, quando o `fail` sem citação vira `inconclusive`: o item não some e não conta como conferido.
- **Citação conferida.** O servidor confere que todo trecho de `citacoes` existe no conteúdo lido, guardado em `leituras` pelo hash. Um trecho que não existe recebe o mesmo tratamento da dedução sem base: um reparo e, depois, a marca **citação não conferida**.
- **Tabela montada pelo servidor.** No relatório, o servidor monta a tabela `Passo | Fechamento | Item | Motivo` a partir do bucket, com as três categorias e as marcas de conferência. O consolidador escreve a síntese, mas não toca na tabela e por isso não consegue omitir um item.
- **Agentes nativos.** Os cinco agentes nativos ganham um adaptador nos dois sentidos. Na entrada, os geradores nativos recebem as entradas anteriores do bucket como páginas de contexto (`given_pages`, `src/plataforma/factory.py:37` e `:43`). O adaptador aplica o teto do bucket antes de montar a página: o texto da entrada, ou o `resumo` acima do teto. As páginas que vêm do bucket não passam pelo corte de `max_page_chars` nem gastam o `max_context_chars`: o teto delas é só o `max_tokens_por_entrada`. Esse orçamento próprio existe para que as páginas do Confluence ligadas ao card continuem entrando (`src/plataforma/generation/context.py:73`). Os avaliadores nativos recebem só o card, como hoje (`src/plataforma/factory.py:41`), e o adaptador registra `nao_fez: ler o bucket`. Na saída, o adaptador produz o mesmo envelope. A avaliação guarda só as regras aplicáveis (`mandates_used`, filtrados em `src/plataforma/evaluation/graph.py:169`). O adaptador compara as regras do agente (`ports.mandates`, `src/plataforma/evaluation/graph.py:165`) com `mandates_used`. Cada regra do agente que ficou fora vira um item `pulou`.

## Como o bucket entra no prompt

- O agente recebe o pedido e as entradas anteriores em blocos de dados delimitados. O texto de um bloco não consegue fechar o delimitador, como em `data_block` (`src/plataforma/evaluation/prompt.py:56`), que `context_blocks` já usa (`src/plataforma/generators/prompt.py:38`). Um texto que veio de uma fonte continua sendo dado mesmo depois que um agente o repete no trabalho.
- Cada entrada tem um teto no prompt: `[bucket] max_tokens_por_entrada` no `platform.toml`, com 8.000 tokens como valor inicial. Acima do teto, o passo seguinte recebe o `resumo` que o autor da entrada escreveu no envelope, sem chamada extra ao modelo. Ele pode pedir o texto completo pela ferramenta do runtime `ler_bucket(passo)`.
- O orçamento diário é opcional e por agente, pelo `teto_diario_usd` da definição. Com teto ou sem teto, a execução soma o custo dos passos e mostra o total.

## Fontes

- **Jira**: leitura do card, dos campos, dos comentários e dos links, pelo token de API da tela **Configurações > Jira**.
- **Confluence**: busca por CQL limitada aos espaços que o usuário escolhe na Fonte, mais as páginas ligadas ao card. O cliente CQL já existe (`src/plataforma/confluence/client.py:87`).
- **MCP**: cadastro por URL, com transporte streamable HTTP e autenticação por OAuth ou por token. A plataforma lista as ferramentas do servidor, e o usuário liga só as de leitura. Uma ferramenta sem a anotação de leitura do MCP (`readOnlyHint`) fica desligada e não pode ser ligada nesta fase.
  - A anotação é uma declaração do próprio servidor, e a especificação do MCP diz para não confiar nela quando o servidor não é confiável. Por isso a anotação é condição necessária, não garantia. Três camadas completam a defesa:
    - Ao ligar cada ferramenta, o usuário confirma que ela só lê, e a auditoria registra essa confirmação.
    - A credencial cadastrada deve ter só permissão de leitura no sistema de destino. A tela de cadastro pede essa confirmação.
    - O resultado de uma ferramenta de fonte entra no bucket como dado, e nada da execução escreve fora da plataforma antes da aprovação.

## Provedores de modelo

Hoje a plataforma chama o modelo por um caminho só: o SDK Anthropic, apontado ao LiteLLM por `LLM_BASE_URL` ou direto à Anthropic (`anthropic_client`, `src/plataforma/evaluation/llm.py:156`). O avaliador, o proponente, os geradores, o Construtor e o `llm check` perguntam pelo `JsonQuestion` (`src/plataforma/evaluation/llm.py:54`), que pede um objeto JSON e faz uma tentativa de reparo. Não existe abstração de provedor nem formato OpenAI.

O dono do projeto não tem gateway nem chave de API, e por isso o `llm check` da 8.0 ficou pendente. Na máquina dele, o Claude Code em modo headless devolveu um `structured_output` em 8 s, por 0,002 USD (a linha `2026-12-10T01:46:01Z` da fase `fase-8-provedores` do `decisions.tsv`). Por isso a plataforma ganha dois provedores, que se trocam na configuração.

### A interface

`ProvedorDeModelo` tem duas operações:

- `responder_json(system, message, formato, alias, effort)` substitui o `JsonQuestion`. Ela devolve o objeto, uma recusa ou um erro de saída, mais o uso. A tentativa única de reparo continua, como hoje (`src/plataforma/evaluation/llm.py:94`). O `formato` junta o `schema` e o `validar` em um `Formato` (`src/plataforma/modelo/provedor.py:45`). O `formato_json` monta os dois a partir do mesmo modelo pydantic (`src/plataforma/modelo/provedor.py:54`).
- `executar_agente(system, message, ferramentas, alias, effort, limite)` é o laço de ferramentas da 8B. Cada ferramenta leva o próprio handler. Nas duas implementações, quem executa a ferramenta é a plataforma. Por isso a tabela `leituras`, a conferência de citação e a validação do `entregar` continuam no servidor.
  - Uma `Ferramenta` tem o nome, a descrição, o modelo pydantic da entrada e o handler. O handler recebe a entrada já validada. Ele devolve o texto que vai ao modelo, ou um `Entregue`, que encerra o passo. Um `OutputError` volta ao modelo como recusa. Qualquer outra exceção derruba o passo e chega a quem chamou.
  - A chamada devolve `Entregue(valor)`, `SemEntrega(texto)` ou `Refused`, mais o `Usage`. A `SemEntrega` é o modelo que para de chamar ferramentas sem uma entrega aceita.
  - Os handlers rodam um por vez, no contexto (`contextvars`) de quem abriu o passo. O provedor espera o handler em curso antes de voltar.

O provedor recebe o `alias` e o `effort` do agente, como hoje: os da seção `[model]` do TOML do agente ou, sem ela, os de `[models]` do `platform.toml` (`src/plataforma/evaluation/llm.py:174` e `:180`). O `effort` aceita os valores do `Effort` (`src/plataforma/config.py:11`). Cada provedor traduz o `alias` para um modelo, como descrevem as seções [Gateway](#gateway) e [Headless](#headless). A variável `LLM_MODEL` continua vencendo o `alias`, nos dois provedores: com ela definida, todo `alias` vira o modelo de `LLM_MODEL`, como hoje no `resolve_model` (`src/plataforma/evaluation/llm.py:27`). A tradução do `alias` vale só sem `LLM_MODEL`. A linha `2026-12-10T03:25:12Z` da fase `fase-8-provedores-painel2` sobre o `LLM_MODEL` registra a regra.

O `limite` é o espaço que resta no teto diário do agente: o teto menos o gasto do dia, a mesma conta do `check_room` (`src/plataforma/budget.py:290`). O teto é opcional, e por padrão nenhum agente tem teto, como descreve [O custo entra no `Budget`](#o-custo-entra-no-budget). Um agente sem teto, que o `check_room` deixa passar, não tem `limite`. Só o `executar_agente` recebe o `limite`, para o `--max-budget-usd` do headless. O `responder_json` não recebe teto nem `limite`.

Com teto, quando o espaço que resta é zero ou negativo, a chamada não começa. O `executar_agente` não executa o `claude`, levanta `LimiteEsgotado`, e o passo falha por orçamento. O worker grava `LimiteEsgotado` como `budget_exceeded` (`ERROR_CODES` em `src/plataforma/runs/worker.py`). Por isso o `--max-budget-usd` só vai com `limite` positivo. Hoje só o gabarito confere o teto no meio da execução, caso a caso (`src/plataforma/runs/worker.py:168`). Nas outras execuções, só o `admit` confere o teto, na entrada da fila (`src/plataforma/runs/service.py:82`), e uma execução pode começar com o gasto do dia acima do teto. A revisão do desenho mediu uma execução reivindicada com o espaço em -0,0025 USD (a linha `2026-12-10T04:03:36Z` da fase `fase-8-provedores-painel3` sobre o limite).

As duas operações devolvem só o `Usage` que o provedor conhece da chamada. A chamada que termina sem `result`, como a chamada cancelada, devolve o uso conhecido, e o custo que não chegou fica fora do gasto. [O custo entra no `Budget`](#o-custo-entra-no-budget) explica a escolha e o risco que ela deixa.

O `schema` é o modelo pydantic da resposta. Cada provedor tem um adaptador de schema, que gera a partir desse modelo o JSON schema estrito que o provedor manda ao modelo: o headless pelo `--json-schema`, e o gateway `openai` pelo `response_format`.

O `validar` é a função que faz a validação final, em todos os provedores. Ela recebe a resposta do modelo e devolve o objeto. Quando a resposta não passa, ela levanta `OutputError`. O provedor pega o `OutputError` e manda o texto do erro na tentativa de reparo (`_interpret`, `src/plataforma/modelo/provedor.py:125`). A função cobre o pydantic e também as regras que o schema não expressa. No `formato_json`, essas regras vão na função `depois`. No ADR, a opção escolhida precisa estar entre as opções consideradas (`adr_formato`, `src/plataforma/generators/adr.py:248`). No plano de DR, um serviço não pode se repetir (`dr_formato`, `src/plataforma/generators/dr.py:415`). Um objeto que o provedor aceita ainda pode falhar na validação. O caso foi medido no headless, como mostra [O que foi medido](#o-que-foi-medido).

Sem `schema`, o `responder_json` roda em modo texto: o provedor não manda JSON schema ao modelo, e o `validar` recebe o texto da resposta. O formato desse modo é o `TEXTO`, com `schema` igual a `None` e `str` como `validar` (`src/plataforma/modelo/provedor.py:58`). O `llm check` manda um schema mínimo, como as chamadas do worker, e aceita qualquer texto como resposta. Ele usa o `TEXTO` só depois de um 400 no formato `openai`, para saber se o gateway recusou o schema (`src/plataforma/cli/llm.py:104`).

Na 8.0M, a configuração do provedor vem de variáveis de ambiente e do `config/platform.toml`, como a de hoje: `LLM_BASE_URL`, `LLM_API_KEY` e a seção `[models]` (`src/plataforma/config.py:18`). Uma variável só, `LLM_PROVEDOR`, escolhe o provedor e, nele, o formato do gateway ou o transporte do headless. Três variáveis separadas permitiriam combinações sem sentido, como o formato `openai` no headless. `LLM_PROVEDOR` tem quatro valores, e um valor fora da lista é erro de configuração. Vazia, a variável vale `anthropic`, que é o comportamento de hoje. Cada valor exige as variáveis dele, e a que falta é erro de configuração:

- `anthropic`: o gateway no formato Anthropic. Exige `LLM_API_KEY`. `LLM_BASE_URL` é opcional.
- `openai`: o gateway no formato OpenAI. Exige `LLM_BASE_URL` e `LLM_API_KEY`.
- `local`: o headless pelo transporte `local`. Não exige variável. `LLM_CLAUDE` e `LLM_RAIZ` são opcionais.
- `ponte`: o headless pelo transporte `ponte`. Exige `LLM_PONTE_URL` e `LLM_PONTE_TOKEN`.

A tela **Configurações > Modelo** chega na 8F.

O cliente falso dos testes (`FakeClient`, `tests/test_llm_evaluator.py:50`) vira a terceira implementação: o provedor fake, com respostas roteirizadas, só para testes. O modelo fake de `PLATAFORMA_EVALUATOR=fake` não muda. Ele troca o consumidor inteiro por uma heurística e não chama provedor (`src/plataforma/runtime.py:84`).

### Gateway

O gateway é um servidor no estilo do LiteLLM. A configuração dele tem a URL (`LLM_BASE_URL`), a chave (`LLM_API_KEY`) e o `formato`. Sem `LLM_MODEL`, o gateway manda o `alias` como nome do modelo, e o LiteLLM o traduz, como o `resolve_model` faz hoje com `LLM_BASE_URL` (`src/plataforma/evaluation/llm.py:27`). Sem `LLM_BASE_URL`, o formato `anthropic` fala direto com a API Anthropic e traduz o `alias` pela `[models.direct]` do `config/platform.toml`, como hoje. O `formato` é o valor de `LLM_PROVEDOR`, `anthropic` (o padrão) ou `openai`:

- `anthropic` usa a API Messages, com `tool_use` nas ferramentas e o esforço em `output_config`, como hoje (`src/plataforma/evaluation/llm.py:68`).
- `openai` usa `/v1/chat/completions`, com `tool_calls` nas ferramentas e `response_format` de JSON schema.

Nos dois formatos, o laço de ferramentas roda dentro da plataforma, e o uso vem do `usage` da resposta. O laço tem um prazo total de 600 s, conferido entre um turno e outro. Passado o prazo, a chamada levanta `ErroDoProvedor`. O `limite` só barra o começo da chamada: o laço não confere o gasto entre os turnos. O gateway não informa custo, e o `Budget` calcula o custo pelo preço do `alias` em `[prices]`, como hoje.

Nos dois formatos, uma `LLM_BASE_URL` que não é http nem https, ou que termina em `/v1`, é erro de configuração, porque a plataforma põe o `/v1` no caminho. O erro não repete a URL, que pode trazer credencial. No `openai` e na `ponte`, a URL com usuário e senha também é erro, porque o `httpx` trocaria o token do pedido por essa credencial. No formato `openai`, a plataforma tenta a chamada até três vezes quando o gateway responde 408, 409, 429 ou 5xx. A espera entre as tentativas é o `Retry-After` do gateway, se ele pede até 60 s, ou 0,5 s que dobra a cada tentativa. Os outros status de erro e a falha de conexão não se repetem.

### Headless

O headless é o Claude Code em modo headless. O `claude` roda sempre no host e usa o login da instalação do host, como fixam as [decisões fixas](#decisões-fixas). O provedor headless é um só, com dois transportes, e o `LLM_PROVEDOR` escolhe o transporte. O transporte muda só o caminho da plataforma até o `claude`:

- `local`: a plataforma executa o `claude` direto. Serve quando a API e o worker rodam no host.
- `ponte`: a plataforma chama a ponte no host por HTTP, e a ponte executa o `claude`. Serve quando a plataforma roda em contêiner, no compose ou no Dev Container.

Os dois transportes entregam ao provedor o mesmo iterador de eventos: `progresso`, `resultado` e `erro`, descritos em [A ponte no host responde por SSE](#a-ponte-no-host-responde-por-sse). O `local` monta esses eventos a partir do `stream-json` que lê do stdout do processo. A ponte monta os mesmos eventos a partir das mesmas linhas e os repassa como SSE. O resto do provedor não muda com o transporte.

O `local` limita cada chamada a 600 s, o prazo que a ponte usa por padrão. A configuração não tem variável para trocar esse prazo. Quando ele vence, o `local` mata o processo `claude` e entrega o `erro` com o texto do prazo. O `resultado` que já chegou vale, como na ponte.

No `local`, o `claude` roda sem a `ANTHROPIC_API_KEY` do ambiente da plataforma, porque a do `.env` é a chave do LiteLLM e venceria o login do host. A ponte não tira a variável, porque o ambiente dela é o do usuário que a sobe, e não o da plataforma.

Sem `LLM_MODEL`, o headless traduz o `alias` para um modelo do `claude` pela tabela `[models.headless]` do `config/platform.toml`, como a `[models.direct]` faz hoje para a API Anthropic direta (`config/platform.toml:6`).

O caminho do executável `claude` é configurável. O transporte `local` o lê de `LLM_CLAUDE`. Vazia, a variável vale `claude`, e a plataforma o procura no `PATH`. A plataforma recusa, como a ponte, um executável com final `.cmd` ou `.bat`. A ponte o recebe por uma opção de linha de comando, nunca do pedido. Os testes usam um `claude` falso por esse caminho, porque no Windows o `subprocess` não acha um `claude` falso escrito como script no `PATH` (`WinError 2`, medido).

#### O comando é fixo

Nos dois transportes, o `claude` roda com o mesmo comando, com a mensagem pelo stdin. Quando a mensagem do pedido começa com `/`, o provedor põe `Mensagem:` e uma quebra de linha antes dela, porque o `claude` trata uma mensagem que começa com barra como um comando dele e não chama o modelo. Cada chamada roda numa pasta nova, criada só para ela. A pasta tem só os arquivos da chamada: o prompt de sistema e, no `executar_agente`, a configuração MCP.

As pastas de chamada ficam sob uma raiz configurável. O padrão da raiz fica fora do perfil do usuário e tem um caminho por sistema. No Windows, o padrão é `%PROGRAMDATA%\plataforma-chamadas`. Nos outros sistemas, é `/tmp/plataforma-chamadas`. O padrão não usa o `tempfile.gettempdir()`, porque no Windows ele devolve uma pasta sob o perfil do usuário (medido). O caminho inteiro da pasta entra no contexto do modelo: numa chamada de teste, o modelo citou na resposta o caminho completo da pasta (medido). Sob o perfil, a pasta-mãe traz o nome do usuário, como em `C:\Users\<usuário>\...`, e um nome neutro na pasta da chamada não o tira do caminho. Como o caminho do executável, a raiz vem de `LLM_RAIZ` no transporte `local` e de uma opção de linha de comando na ponte, nunca do pedido. Com `LLM_RAIZ` vazia, o `local` usa o padrão. [Proteção contra prompt injection](#proteção-contra-prompt-injection) explica o que mais entra no contexto.

A morte à força da plataforma ou da ponte deixa a pasta da chamada para trás. A cada chamada, antes de criar a pasta nova, os dois transportes apagam as sobras da raiz. Uma sobra é uma pasta com o nome `chamada-` seguido de 16 hexadecimais e com a última modificação de mais de 24 h. Uma pasta com outro nome fica, porque a raiz pode ser uma pasta do usuário.

Fora do Windows, os dois transportes criam a raiz com modo `0700`. A chamada falha quando a raiz é de outro usuário, quando aceita escrita do grupo ou de outros, ou quando não é uma pasta de verdade (um link simbólico, por exemplo). A conferência existe porque o `/tmp` é compartilhado: sem ela, outro usuário poderia trocar a pasta da chamada.

No Windows, os dois transportes criam a raiz com um DACL próprio, a lista de quem pode acessar a pasta. O DACL é protegido: não herda nada da pasta-mãe. Ele dá acesso total só a SYSTEM, a Administrators e ao usuário que roda a chamada, e as pastas de chamada o herdam. Uma raiz que já existe só vale quando é uma pasta de verdade, sem ponto de reparse (uma junção, por exemplo). O dono dela e cada entrada do DACL que dá acesso (cada ACE) também precisam ser SYSTEM, Administrators, o usuário, `CREATOR OWNER` ou `OWNER RIGHTS`. Um ACE de tipo desconhecido ou um DACL nulo fazem a chamada falhar. Fora do Windows, a conferência recusa só a escrita de outros usuários. No Windows, ela recusa também a leitura, porque o prompt de sistema da chamada fica no `sistema.txt`, dentro da pasta. A ponte faz tudo isso com o `ctypes`, porque o módulo dela não importa nada fora da biblioteca padrão.

A conferência do Windows existe porque o `%PROGRAMDATA%` também é compartilhado. Nele, `BUILTIN\Users` pode criar uma pasta, mas não pode apagar a pasta de outro dono (medido com `icacls`). Por isso o padrão fica um nível só abaixo do `%PROGRAMDATA%`. Com um nível no meio, como em `plataforma\chamadas`, outro usuário poderia criar `plataforma` antes e, como dono dela, apagar e trocar `chamadas`. Outro usuário ainda pode criar `plataforma-chamadas` antes. Nesse caso, a chamada falha, porque o dono da raiz não é aceito. A ponte abre a raiz uma vez, sem seguir junção, e confere tudo nessa abertura. A chamada também falha se alguém já tem a raiz aberta com permissão de apagar, porque essa pessoa ainda poderia trocar a pasta depois da conferência. Apague uma raiz recusada em vez de consertá-la com o `icacls`. Quem a criou pode ter guardado uma abertura antiga da pasta que ainda muda as permissões, e a conferência não vê essa abertura (medido com uma sonda).

```
claude -p --verbose --output-format stream-json --tools "" --strict-mcp-config --no-session-persistence --setting-sources "" --settings '{"disableAllHooks":true,"permissions":{"deny":["Read"]}}' --disable-slash-commands --system-prompt-file <arquivo do prompt na pasta da chamada>
```

- `-p`, `--verbose` e `--output-format stream-json` fazem o `claude` emitir um evento JSON por linha enquanto roda. O último evento é o `result`.
- `--tools ""` tira todas as ferramentas nativas do Claude Code.
- `--strict-mcp-config` ignora os servidores MCP configurados no host. `--no-session-persistence` não grava a sessão em disco, e por isso não há sessão para retomar.
- `--setting-sources ""`, `--disable-slash-commands` e `--settings` com `"disableAllHooks":true` deixam de fora as configurações, os hooks e os plugins instalados no host. Com as três, nenhum hook rodou, e o login do host continuou valendo (medido). Os plugins `@builtin` do Claude Code continuam carregados: 5 com as três opções, contra 11 sem elas (medido). As medições estão em [O que foi medido](#o-que-foi-medido).
- O `--settings` também nega a ferramenta `Read`, e o `claude` roda com `CLAUDE_CODE_DISABLE_ATTACHMENTS=1` no ambiente. Sem essas duas proteções, o `claude -p` expande um `@caminho` que vem na mensagem, mesmo com `--tools ""`. O texto do card poderia trazer para o contexto um arquivo ou a listagem de uma pasta do host. Num teste sem as duas, o modelo devolveu o conteúdo do arquivo e a listagem da pasta. Com qualquer uma delas, não devolveu nenhum dos dois (medido). A medição é de 2026-12-11, com o Claude Code 2.1.345 e o `haiku`.
- `--system-prompt-file` lê o prompt da plataforma de um arquivo na pasta da chamada. Sem um prompt de sistema próprio, a resposta vem na persona de agente de código do Claude Code. O prompt vai por arquivo porque, no Windows, uma linha de comando perto de 32 mil caracteres falha com `WinError 206` (medido). Com `--system-prompt-file`, o `claude` seguiu um prompt de sistema de 45468 caracteres (medido).

Cada chamada acrescenta só estas opções, a partir do pedido:

- `--model` com o modelo de `LLM_MODEL` ou, sem ela, com o modelo que a tabela do headless dá para o `alias`. `--effort` com o `effort`. O `--effort` aceita os mesmos valores do `Effort` da plataforma (`src/plataforma/config.py:11`).
- `--json-schema`, quando o `responder_json` recebe um `schema`, com o JSON schema que o adaptador do headless gera. O schema vai na linha de comando. Com o schema do `AdrDraft`, a linha de comando inteira ocupou 53% do limite do Windows (medido). Por isso o adaptador mantém as definições em `$defs` e não as expande: expandir repete o schema de cada tipo em cada lugar que o usa.
- No `executar_agente`, três opções:
  - `--max-budget-usd` com o `limite`, só quando o agente tem teto e o `limite` é positivo. Sem teto, a chamada vai sem `--max-budget-usd`. Com `limite` zero ou negativo, a chamada não começa, como descreve [A interface](#a-interface).
  - `--mcp-config` com o caminho de um arquivo na pasta da chamada. O arquivo declara um servidor só, de nome fixo `passo`, com a URL, o token e o `timeout` de 600000 ms do servidor MCP do passo. Sem o `timeout`, o `claude` desiste da ferramenta em 60 s, e o modelo a chama de novo (medido).
  - `--allowedTools mcp__passo`, que libera todas as ferramentas do servidor `passo` (medido).

O `--max-budget-usd` é um corte entre turnos, não um limite duro. O `claude` confere o teto entre um turno e outro, e por isso a chamada estoura o teto por um turno. Nas medições, o gasto chegou a 13 vezes e a 1,3 vez o teto (medido). Como o `limite` é o espaço que resta no teto diário, o gasto do dia pode passar do teto diário pelo mesmo turno. Quando o `claude` corta a chamada antes do `entregar`, o `result` vem com `subtype` igual a `error_max_budget_usd`, e o provedor levanta `LimiteEsgotado`. Com o `limite` de 0,0001 USD, o `claude` cortou, e o gasto registrado foi 0,00014 USD (medido).

Uma função só monta o comando inteiro e o conteúdo dos arquivos da pasta, com as opções fixas e as do pedido. Ela recebe o `claude` como um comando, uma sequência de argumentos que abre o comando final, fixa o nome do servidor MCP em `passo` e passa `--allowedTools mcp__passo`. A configuração dá o caminho do executável, e o comando é esse caminho. Ela fica no módulo da ponte, `src/plataforma/modelo/ponte_claude.py`, que importa só a biblioteca padrão. O transporte `local` importa essa mesma função de `plataforma.modelo.ponte_claude`. Com uma função só, a ponte e o `local` não divergem. O gate da 8.0M tem um teste de que os dois transportes executam o mesmo comando, com os mesmos arquivos, para o mesmo pedido.

#### O provedor lê o `result` e trata as falhas

O `responder_json` lê o objeto em `structured_output`, no evento `result`. No modo texto, ele lê o texto no campo `result` do mesmo evento. O evento traz também o uso em `modelUsage`, o custo em `total_cost_usd` e a falha em `is_error`. O custo entra no orçamento, como descreve [O custo entra no `Budget`](#o-custo-entra-no-budget).

O provedor lê a recusa no `stop_reason` do evento `result`, como o `JsonQuestion` lê hoje na resposta da API (`src/plataforma/evaluation/llm.py:79`). O valor do `stop_reason` numa recusa do headless não foi medido. O gate da 8.0M testa a leitura com o `claude` falso. A recusa e o reparo com o modelo real continuam pendentes, na pendência "LLM real" de `docs/plano.md`, porque nada garante que o modelo real recuse ou erre o formato numa chamada do gate.

O provedor trata três casos de saída:

- **`result` com código de saída diferente de zero.** O `result` vale mesmo assim. Com o teto estourado, o `claude` sai com código 1 e emite o `result` com o custo (medido).
- **Saída sem `result`.** Vira `erro`, com o stderr do processo. Com o schema do `ModelOutput` (`src/plataforma/evaluation/prompt.py:52`), o `--json-schema` recusou o schema com `strict mode: unknown keyword: "discriminator"`. O `claude` saiu com código 1, sem evento `result`, e só escreveu no stderr (medido). O adaptador de schema existe para evitar essa recusa.
- **Servidor MCP fora do ar.** No `executar_agente`, o provedor confere `mcp_servers[].status` no evento `init`. Ele trata como `erro` o servidor `passo` com qualquer `status` que não seja `connected` nem `pending`, e também o `init` sem esse servidor. O `pending` passa, porque o servidor ainda conecta (não medido). Com o servidor do passo fora do ar, o `init` trouxe o servidor com `status: failed`, e o `result` veio com `subtype` igual a `success` e `is_error` falso (medido). Sem essa conferência, o passo pareceria um sucesso.

Sem o `discriminator`, o `claude` aceitou um objeto que o pydantic recusa, porque o `kind` não é obrigatório no schema que o pydantic gera (medido). Por isso o `validar` continua fazendo a validação final, e o erro dele vai para a tentativa de reparo.

No headless, o reparo é uma chamada nova, porque não há sessão para retomar. A mensagem da chamada nova traz a mensagem original, a resposta anterior e o pedido de reparo.

#### O passo termina no `entregar`

O `executar_agente` expõe as ferramentas da plataforma por um servidor MCP, que o worker abre só para aquele passo. O servidor exige um token por passo, válido até o fim do passo. O token não pode valer para um pedido só: numa chamada com duas ferramentas, o `claude` fez ao servidor 6 pedidos autenticados com o mesmo token e 1 `GET` (medido). O laço é do `claude`, mas toda chamada de ferramenta cai num handler da plataforma.

O passo termina quando o handler aceita o `entregar`. Depois do `entregar`, o `claude` ainda fez só mais um turno, de texto. O `result` chegou 0,8 s depois do `entregar` na primeira medição e de 1,05 s a 1,55 s na 8.0M (medido). O custo do passo só chega nesse `result`, como descreve [O custo entra no `Budget`](#o-custo-entra-no-budget). Por isso, quatro regras fecham o passo:

- O servidor MCP do passo recusa toda chamada que chega depois do `entregar` aceito.
- O `entregar` aceito decide o resultado do passo. Num `result` que chega depois dele, o `is_error` e o código de saída valem só para o custo. Com o teto estourado, o `claude` cortou uma chamada logo depois do resultado de uma ferramenta, com `is_error` verdadeiro (medido). O mesmo corte pode vir logo depois do `entregar` (inferido).
- O provedor não mata o processo `claude` no `entregar`. Ele espera o evento `result` por 30 s. O valor é uma folga escolhida, e não uma medida: o maior atraso da evidência guardada foi de 1,55 s.
- Quando o prazo vence sem `result`, o provedor mata o processo `claude` e os processos filhos dele. No transporte `ponte`, o provedor fecha a conexão, e a ponte mata os processos, como no cancelamento.

Depois do `entregar` aceito, a chamada cancelada, o processo que morre e o prazo vencido tratam o custo como antes do `entregar`. O `Usage` do passo leva só o uso conhecido, e o custo que não chegou fica fora do gasto, como descreve [O custo entra no `Budget`](#o-custo-entra-no-budget).

#### O fim anormal do `claude` fica registrado

Em 2026-12-13, o dono do projeto decidiu que o `claude` não é dever da plataforma. Quando o `claude` trava ou falha, a plataforma não recupera o custo da chamada. Ela registra o que houve, e o registro explica a perda (a linha `2026-12-13T16:19:19Z` da fase `fase-8-provedores-mcp`). O PR #14 fez o registro. O teste é `tests/test_fim_anormal.py`, e a evidência está em `docs/evidencias/fase-8/fim-anormal/`.

Quatro fins são anormais. Cada um tem uma frase fixa, em `src/plataforma/modelo/ponte_claude.py`:

| Fim | Frase | `result` lido |
| --- | --- | --- |
| O `claude` não sai depois do `result`. | `o claude travou depois do result e foi encerrado` | sim |
| O prazo da chamada vence antes do `result`. | `o claude travou: passou do prazo de N s e foi encerrado` | não |
| Algo encerra a chamada antes do `result`, sem prazo vencido: o cliente fecha a conexão, a ponte é encerrada ou o passo termina sem `entregar`. | `o claude foi encerrado antes do result` | não |
| O `claude` sai sozinho, sem `result`. | `o claude falhou: saiu com código N sem result` | não |

O registro tem três partes:

- **A linha de log.** Cada fim anormal gera a linha `<tipo do pedido>: <frase>; result lido: <sim ou não>`. O tipo é `responder_json` ou `executar_agente`. A ponte escreve a linha no stderr dela, depois da data entre colchetes. O transporte `local` grava a linha no log do processo que o chamou, com a mensagem `o claude terminou fora do normal` e a linha no campo `cause`.
- **O motivo da falha.** Quando o fim não deixa `result`, o provedor levanta `ErroDoProvedor` com o `motivo`: a frase, seguida de `; por isso o custo da chamada não foi informado`. O worker grava o `motivo` em `Failed.reason`, e o evento `failed` da execução o guarda em `detail.reason`. A tela mostra `motivo: …` na linha do tempo. O `motivo` não leva o pedido nem o stderr do `claude`. Quando o `claude` sai sozinho, o stderr dele entra só no texto do erro, depois de `O claude escreveu no stderr:`, e esse texto vai para o log `execução falhou`. Pela ponte, o `motivo` viaja no evento `erro` do SSE, ao lado do `texto`.
- **O passo entregue.** Depois do `entregar` aceito, o fim sem `result` não derruba o passo. O passo segue com sucesso, com o uso conhecido, e o worker grava o aviso `passo entregue sem o custo da chamada`, com o motivo no campo `cause`. [O passo termina no `entregar`](#o-passo-termina-no-entregar) explica a regra.

O custo continua perdido, com uma exceção. No `local`, um `result` lido antes do travamento vale: o passo guarda o custo, e só o aviso `o claude terminou fora do normal` fica no log. Pela ponte, o `resultado` só sai depois que o `claude` sai ou é encerrado. Se o `claude` trava depois do `result` e do `entregar`, a espera de 30 s do worker vence primeiro, o worker fecha a conexão, e o passo termina com uso zero, mesmo com a ponte tendo lido o `result`. Nesse caso a ponte registra `result lido: sim`, e o worker registra o aviso `passo entregue sem o custo da chamada`, com o prazo de 30 s no motivo. [Riscos](#riscos) descreve o efeito no teto.

#### A ponte no host responde por SSE

A ponte é um módulo Python de arquivo único, `src/plataforma/modelo/ponte_claude.py`, que importa só a biblioteca padrão. O host precisa só do Python 3.10 ou mais novo, do Claude Code e do clone do repositório, que a instalação já pede. O usuário sobe a ponte no host direto do clone, sem instalar o pacote:

```
python src/plataforma/modelo/ponte_claude.py
```

A ponte executa o `claude` a pedido da plataforma, com o [comando fixo](#o-comando-é-fixo). Dentro da plataforma, o transporte `local` importa o mesmo módulo como `plataforma.modelo.ponte_claude`. O Python do host não tem as dependências da plataforma, e um import fora da biblioteca padrão quebraria a ponte. O gate da 8.0M tem um teste de que o módulo não importa nada fora da biblioteca padrão.

- **Endpoints.** `POST /responder_json` e `POST /executar_agente` executam o `claude`, e `GET /saude` informa o estado da ponte. A resposta dos dois `POST` é `text/event-stream`, com três eventos:
  - `progresso`: o tipo do evento do `claude`, o nome da ferramenta num `tool_use` e, no `init`, o `status` de cada servidor MCP. O conteúdo do evento não vai.
  - `resultado`: o evento `result` inteiro, com qualquer código de saída do processo.
  - `erro`: a falha da ponte ou do processo `claude`, com os campos `texto` e `motivo`. O `motivo` existe só quando o `claude` terminou sem dar o custo da chamada. Quando o processo termina sem `result`, o `texto` leva também o stderr dele. [O fim anormal do `claude` fica registrado](#o-fim-anormal-do-claude-fica-registrado) explica o `motivo`.

  A ponte manda um comentário SSE de keepalive a cada 15 s.
- **Saúde.** `GET /saude` devolve a versão do `claude` do host (a saída de `claude --version`), o limite de chamadas simultâneas e o número de chamadas em uso. O endpoint exige o mesmo token dos dois `POST`. O `llm check` e, a partir da 8F, a tela **Configurações > Modelo** usam esse endpoint.
- **Campos aceitos.** Do pedido, a ponte aceita só o prompt do sistema, a mensagem, o modelo e o esforço. No `responder_json`, ela aceita também o schema, em `json_schema`. No `executar_agente`, ela aceita também `mcp_url`, `mcp_token` e `limite`, e não aceita o schema. Cada caminho recusa o campo do outro caminho. O `mcp_url` precisa ter o formato `http://127.0.0.1:<porta>/mcp`, com uma porta passada em `--porta-mcp`. Com qualquer porta, quem tem o token da ponte poderia levar o `claude` a outro servidor MCP do host. Conferir a porta não basta: o `claude` segue um redirecionamento 307 ou 308 para qualquer porta do host (medido na 2.1.346). Por isso a ponte abre em cada `executar_agente` um repasse em `127.0.0.1`, numa porta livre, e é essa URL que vai no `mcp.json`. O repasse só leva `POST /mcp` à porta permitida, troca um redirecionamento por 502 e não devolve os cabeçalhos do worker. Ele fecha com a chamada. O `mcp_token` aceita só letras e dígitos ASCII, `_` e `-`. Quando o pedido traz o `limite`, ele precisa ser um número finito maior que zero. Nenhuma outra opção do CLI passa: a ponte recusa com 400 o pedido com um campo fora dessa lista ou com um valor fora dessas regras. O campo `modelo` aceita só letras e dígitos ASCII e os caracteres `._:/@[]-`. O primeiro caractere precisa ser letra ou dígito. Com outro valor no `modelo`, a ponte responde 400.
- **Token.** A ponte gera um token aleatório ao subir e mostra no terminal o token e o endereço em que escuta. O usuário põe a URL e o token na configuração do provedor: em `LLM_PONTE_URL` e `LLM_PONTE_TOKEN` na 8.0M, e na tela **Configurações > Modelo** a partir da 8F. Um pedido sem o token certo recebe 401. O token existe porque quem chama a ponte gasta a cota do Claude do usuário.
- **Opções.** A linha de comando da ponte aceita `--endereco`, `--porta`, `--claude` (o caminho do executável), `--raiz` (a raiz das pastas de chamada), `--limite`, `--prazo` e `--porta-mcp`. A `--porta-mcp` é a porta do servidor MCP do worker, igual a `LLM_MCP_PORTA`, e se repete para mais de um worker. Sem ela, a ponte recusa o `executar_agente` e segue atendendo o `responder_json`. A ponte recusa um `claude` com final `.cmd` ou `.bat`, porque o Windows passa esses arquivos pelo `cmd.exe`. O Windows tira os espaços e os pontos do fim do nome, e `claude.cmd.` vira `claude.cmd` (medido). Por isso a ponte confere o final depois de resolver o caminho absoluto. A ponte sai com erro de uso quando o `--limite` é menor que 1, quando o `--prazo` não é maior que zero, como `0` ou `nan`, ou quando a `--porta-mcp` está fora de 1 a 65535.
- **Endereço de escuta.** A ponte escuta no endereço de `--endereco` e na porta de `--porta`. Os padrões são `127.0.0.1` e `8765`. A ponte recusa `0.0.0.0`, para não ficar exposta à rede local. Ela mostra no terminal o endereço em que escuta. Só com a biblioteca padrão, a ponte não sabe qual interface é a do WSL. A ordem dos IPs do host depende da chamada. Nesta máquina, `socket.gethostbyname` e `socket.getaddrinfo` devolvem primeiro o IP da rede local, e `socket.gethostbyname_ex` lista primeiro o IP da rede do WSL (medido).
  - No Docker Desktop, o padrão serve. O contêiner chega ao `127.0.0.1` do host por `host.docker.internal` (não medido).
  - No Podman sobre WSL, o usuário passa à ponte o IP do host na rede do WSL, porque o contêiner não alcança o `127.0.0.1` do host (medido). A [instalação](#instalação-standalone) diz como achar esse IP. O firewall do Windows precisa deixar a rede do WSL chegar à porta da ponte.
- **Cancelamento.** Enquanto o `claude` roda, a ponte vigia o socket do cliente com `selectors`. Quando a plataforma fecha a conexão, a ponte mata o processo `claude` e os processos filhos dele. Fora do Windows, ela mata o grupo de processos inteiro. Com o `os.waitid`, ela faz o mesmo no fim de toda chamada, sempre antes de recolher o `claude` com `wait`. Depois de recolher o `claude`, a ponte não manda mais sinal ao grupo. O número do grupo é o PID do `claude`, e o sistema pode dar esse PID a outro processo. No Windows, se o `claude` já saiu e um filho dele continua vivo, a ponte libera a vaga depois de até 5 s, mas não alcança o filho. Sem o `os.waitid`, que falta no macOS com Python até 3.12, a ponte recolhe o `claude` primeiro e por isso não manda sinal ao grupo, e um filho que sobrevive ao `claude` não morre, como no Windows. A ponte para de ler o stdout do `claude` no evento `result`. Por isso, um filho do `claude` que segura o stdout aberto não atrasa o `resultado`. Sem vigiar o socket, um protótipo da ponte notou o fechamento só 3,7 s depois, na escrita seguinte. Com `select`, notou em 0 s (medido). Ao receber `SIGTERM`, `SIGHUP` ou, no Windows, o Ctrl+Break (`SIGBREAK`), a ponte cancela as chamadas e apaga as pastas delas antes de sair. Quando a ponte sobe com o `SIGHUP` já ignorado, como sob `nohup`, ela mantém o sinal ignorado e sobrevive ao fim do terminal.
- **Concorrência.** Por padrão, a ponte roda até 4 chamadas simultâneas (`--limite`), e cada chamada tem um prazo de 600 s (`--prazo`). Acima do limite, a ponte responde 503. Quando o prazo vence, ela mata o processo `claude`, libera a vaga e só então manda o evento `erro`. Assim, a chamada seguinte encontra a vaga livre. O prazo pode vencer depois de a ponte ler o evento `result` e antes de o `claude` sair. Nesse caso, a ponte mata o processo e manda o `resultado` no lugar do `erro`, porque o custo só chega no `result`. O código de saída do `resultado` é o do processo morto. A ponte registra esse fim no stderr dela, com `result lido: sim`, como descreve [O fim anormal do `claude` fica registrado](#o-fim-anormal-do-claude-fica-registrado). Lotes de 1, 2, 4 e 8 chamadas simultâneas levaram 2,8 s, 3,0 s, 2,6 s e 3,5 s no total, sem erro (medido). A medição é de 2026-12-10, com `--limite 16`, o Claude Code 2.1.345 e o `haiku`.

A ponte responde por SSE porque o `executar_agente` pode levar minutos. Um fluxo de eventos mostra o progresso, evita o timeout de uma resposta HTTP longa e permite cancelar a chamada fechando a conexão. O pedido é um `POST` com resposta SSE: o cliente é a API ou o worker, com o `httpx` em streaming, e não um `EventSource` do navegador, que só faz `GET`. WebSocket não entra, porque o fluxo tem um sentido só.

#### O servidor MCP do passo é próprio e limita o tamanho do resultado

O servidor usa só a biblioteca padrão e o pydantic (`src/plataforma/modelo/servidor_mcp.py`), e por isso a plataforma não ganhou dependência. O `Passo` guarda as ferramentas e o fim do passo (`src/plataforma/modelo/passo.py`). O protótipo comparou o servidor próprio com o SDK `mcp` 2.3.0 num passo com uma entrega recusada e uma corrigida. O SDK traria 10 pacotes novos (a linha `2026-12-13T00:12:24Z` da fase `fase-8-provedores-mcp`, sobre o protótipo).

O servidor fala o streamable HTTP sem sessão. Ele aceita os protocolos 2025-03-26, 2025-06-18 e 2025-11-25. O `claude` tenta o 2026-07-28 e recua para o 2025-11-25 (medido).

Quando o resultado de uma ferramenta passa do limite dela, o `claude` não o mostra ao modelo e grava o texto num arquivo do host. Sem a anotação `anthropic/maxResultSizeChars`, um resultado de 150 mil caracteres não chegou ao modelo, que relatou que o texto foi salvo em arquivo. Com a anotação, resultados de 390 mil e de 480 mil caracteres chegaram (medido). Por isso o servidor põe a anotação em cada ferramenta, com o valor 500000, que é o teto dela. Acima de 400 mil caracteres, o servidor recusa o resultado e pede uma parte menor. Ele conta o tamanho em unidades UTF-16.

#### O servidor MCP do passo fica no `127.0.0.1` do host

No transporte `local`, o worker abre o servidor MCP do passo em `127.0.0.1`, numa porta livre. No transporte `ponte`, o worker roda no contêiner e abre o servidor numa porta que o compose publica só em `127.0.0.1` do host. O `claude` da ponte chega ao servidor pelo repasse da ponte, que usa `127.0.0.1`, também quando o servidor escuta em `0.0.0.0`, dentro do contêiner. Na `ponte`, `LLM_MCP_ENDERECO` e `LLM_MCP_PORTA` dizem onde o worker abre o servidor. Vazias, valem `127.0.0.1` e uma porta livre, que a ponte recusa. Por isso o `executar_agente` pela `ponte` pede `LLM_MCP_PORTA` igual à `--porta-mcp` da ponte, também no host. Num contêiner, o endereço é `0.0.0.0` e a porta é a mesma que o compose publica. Com a porta ocupada, a chamada levanta `ErroDoProvedor`. O `local` não lê as duas variáveis. No Podman, o caminho equivalente foi medido com o Postgres de teste. No Docker Desktop, esse caminho não foi medido. Nos dois transportes, o servidor vive só durante o passo e exige o token do passo, como descreve [O passo termina no `entregar`](#o-passo-termina-no-entregar).

No transporte `ponte`, uma porta publicada por processo de worker basta, porque o worker executa um passo por vez. O `run_once` reivindica uma execução e o executa até o fim (`src/plataforma/runs/worker.py:226`). O `run_forever` repete esse ciclo (`src/plataforma/runs/worker.py:255`). Os passos de uma execução rodam em sequência. Com mais de um processo de worker, cada um publica a própria porta.

#### O que foi medido

As medições são de 2026-12-09 e 2026-12-10, na máquina do dono do projeto: Windows 11, Podman 5.8.1 numa máquina WSL e Claude Code 2.1.341. A medição do `CLAUDE.md` de usuário e as do `executar_agente` e do servidor MCP do passo são de 2026-12-12, com o Claude Code 2.1.346. A última coluna diz a linha do `decisions.tsv` que registra cada fato. Várias linhas das fases `fase-8-provedores-painel`, `fase-8-provedores-painel2`, `fase-8-provedores-painel3` e `fase-8-provedores-gate` têm o mesmo `ts`, e por isso a coluna diz também o assunto da linha. Na fase `fase-8-provedores-painel2`, a linha de medição é a que tem `result` igual a `medido`.

| Fato | Estado | Linha do `decisions.tsv` |
| --- | --- | --- |
| Do contêiner do Podman, `host.containers.internal` aponta para a VM do Podman, e não para o host. | Medido | `2026-12-10T02:16:41Z`, fase `fase-8-provedores` |
| Do contêiner do Podman, o host só é alcançado pelo IP dele na rede do WSL, `192.168.80.1` nesta máquina, e só com o servidor escutando fora do loopback. | Medido | `2026-12-10T02:16:41Z`, fase `fase-8-provedores` |
| Uma porta publicada por um contêiner do Podman responde no `127.0.0.1` do Windows. O Postgres de teste da 8.0 responde em `127.0.0.1:55432`. | Medido | Nenhuma. A 8.0 rodou os testes contra esse Postgres. |
| No Docker Desktop, `host.docker.internal` alcança o `127.0.0.1` do host. | Não medido. É o comportamento conhecido do Docker Desktop. | Nenhuma |
| Com `stream-json`, o `claude` emite um evento JSON por linha e termina com o `result`, que traz `structured_output`, `total_cost_usd` e `is_error`. Com o `haiku`, o primeiro evento chegou em 0,3 s, e o `result` em 2,8 s. | Medido | `2026-12-10T02:39:35Z`, fase `fase-8-provedores` |
| Sem as opções de isolamento, os hooks do host rodaram dentro da chamada headless, com 7 eventos `hook_started`. | Medido | `2026-12-10T02:26:57Z`, fase `fase-8-provedores`, a linha que descarta o `--bare` |
| Com `--setting-sources ""`, `--settings '{"disableAllHooks":true}'` e `--disable-slash-commands`, nenhum hook rodou, e o login do host continuou valendo. | Medido | `2026-12-10T02:26:57Z`, fase `fase-8-provedores`, a linha que descarta o `--bare` |
| O `--bare` não lê o login OAuth do host. Por isso ele não serve. | Medido. O `claude --help` diz o mesmo. | `2026-12-10T02:26:57Z`, fase `fase-8-provedores`, a linha que descarta o `--bare` |
| Com as três opções de isolamento, os plugins `@builtin` do Claude Code continuam carregados: 5 plugins com as opções, contra 11 sem elas. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, a linha de medição |
| Com o schema do `ModelOutput`, o `--json-schema` falha com `strict mode: unknown keyword: "discriminator"`. O `claude` sai com código 1, sem evento `result`, e só escreve no stderr. | Medido | `2026-12-10T02:55:40Z`, fase `fase-8-provedores-painel`, achado do `--json-schema` |
| Sem o `discriminator`, o `claude` aceitou um objeto sem o `kind`, porque o `kind` não é obrigatório no schema gerado. O pydantic recusou o objeto com `union_tag_not_found`. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, a linha de medição |
| Com o servidor MCP do passo fora do ar, o `init` traz o servidor com `status: failed`, e o `result` vem com `subtype` igual a `success` e `is_error` falso. | Medido | `2026-12-10T02:55:40Z`, fase `fase-8-provedores-painel`, achado do servidor MCP fora do ar |
| Nas chamadas medidas, o `input_tokens` veio de 2 a 6. Com prompt curto, o `cache_creation_input_tokens` veio de 749 a 1779. Com prompt grande, chegou a 20281. Os tokens de entrada sozinhos subestimam o custo. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, a linha de medição |
| Depois do `entregar`, o `claude` fez só mais um turno, de texto, antes do `result`. O `result` chegou 0,8 s depois do `entregar`. | Medido | `2026-12-10T03:09:21Z`, fase `fase-8-provedores`, e `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, a linha de medição |
| Com o teto estourado, o `claude` cortou a chamada logo depois do resultado de uma ferramenta. O `result` veio com `is_error` verdadeiro e `subtype` igual a `error_max_budget_usd`. | Medido | `2026-12-10T03:25:11Z`, fase `fase-8-provedores-painel2`, achado do corte depois do `entregar` |
| Numa recusa, o `stop_reason` do `result` do headless vale `refusal`. | Não medido. O gate da 8.0M testa a leitura com o `claude` falso. | Nenhuma |
| Mesmo com as opções de isolamento, o Claude Code põe na chamada o e-mail da conta Claude, o ambiente do host (a pasta de trabalho, o sistema, o shell e a data) e instruções próprias. | Inferido: relato do modelo nas chamadas de teste, sem captura do pedido HTTP. | `2026-12-10T02:55:41Z`, fase `fase-8-provedores-painel`, achado do contexto do Claude Code |
| A pasta de trabalho da chamada entra no contexto do modelo: o modelo citou na resposta o caminho completo da pasta, com o nome do usuário do Windows na pasta-mãe. | Medido | `2026-12-10T03:25:11Z`, fase `fase-8-provedores-painel2`, achado da pasta da chamada |
| No Windows, o `tempfile.gettempdir()` devolve uma pasta sob o perfil do usuário. | Medido | `2026-12-10T04:03:36Z`, fase `fase-8-provedores-painel3`, a linha dos achados menores |
| `socket.gethostbyname` e `socket.getaddrinfo` devolvem primeiro o IP da rede local. `socket.gethostbyname_ex` lista primeiro o IP da rede do WSL. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, achado do endereço |
| Com o schema do `AdrDraft` no `--json-schema`, a linha de comando inteira ocupa 53% do limite do Windows. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, achado do endereço, que traz a nota do `--json-schema` |
| O `--max-budget-usd` corta entre turnos: o gasto chegou a 13 vezes e a 1,3 vez o teto. Com o teto estourado, o `claude` sai com código 1 e emite o `result` com o custo. | Medido | `2026-12-10T02:55:41Z`, fase `fase-8-provedores-painel`, achado do `--max-budget-usd` |
| Numa chamada com duas ferramentas, o `claude` fez ao servidor MCP 6 pedidos autenticados com o mesmo token e 1 `GET`. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, a linha de medição, corrigida por `2026-12-10T04:03:36Z`, fase `fase-8-provedores-painel3`, a linha dos achados menores |
| `--allowedTools mcp__<servidor>`, sem o nome de uma ferramenta, libera todas as ferramentas do servidor. | Medido | `2026-12-10T02:55:42Z`, fase `fase-8-provedores-painel`, achado do `--allowedTools` |
| Sem vigiar o socket, um protótipo da ponte notou o fechamento da conexão só 3,7 s depois, na escrita seguinte. Com `select`, notou em 0 s. | Medido | `2026-12-10T02:55:42Z`, fase `fase-8-provedores-painel`, achado do cancelamento |
| No Windows, o `subprocess` não acha um `claude` falso escrito como script no `PATH` (`WinError 2`). Uma linha de comando perto de 32 mil caracteres falha (`WinError 206`). | Medido | `2026-12-10T02:55:42Z`, fase `fase-8-provedores-painel`, achado do `claude` falso |
| Com `--system-prompt-file`, o `claude` seguiu um prompt de sistema de 45468 caracteres, lido de um arquivo. | Medido | `2026-12-10T03:25:12Z`, fase `fase-8-provedores-painel2`, a linha de medição |
| O `CLAUDE.md` de usuário do host não entra na chamada com as opções de isolamento. | Medido. Com um `~/.claude/CLAUDE.md` temporário, o modelo não viu a palavra de conferência em 3 de 3 chamadas da plataforma. O `claude -p` sem isolamento a viu (controle). | `2026-12-12T23:39:24Z`, fase `fase-8-provedores-gate`, a linha do `CLAUDE.md` de usuário |
| Sem o `timeout` no `mcp.json`, o `claude` desiste de uma ferramenta MCP em 60 s, e o modelo a chama de novo. Com o `timeout` de 600000 ms, duas leituras de 75 s passaram. | Medido | `2026-12-13T00:12:24Z`, fase `fase-8-provedores-mcp`, a linha do `timeout` |
| Sem a anotação `anthropic/maxResultSizeChars`, um resultado de 150 mil caracteres não chegou ao modelo, que relatou que o texto foi salvo em arquivo. Com a anotação, resultados de 390 mil e de 480 mil caracteres chegaram. | Medido | Em parte: `docs/evidencias/fase-8/provedores/agente-saida.txt` traz a rodada de 390 mil. As de 150 mil e de 480 mil ficaram sem arquivo guardado. |
| Depois do `entregar` aceito, o `result` chegou de 1,05 s a 1,55 s depois, no `executar_agente` da 8.0M. | Medido | Em parte: `2026-12-13T00:12:25Z`, fase `fase-8-provedores-mcp`, registra de 1,20 s a 1,27 s em 3 rodadas do protótipo. `docs/evidencias/fase-8/provedores/agente-saida.txt` traz as rodadas da 8.0M. |

### O custo entra no `Budget`

Hoje o `Budget` calcula o custo a partir dos tokens e do preço do `alias` em `[prices]` (`cost_usd`, `src/plataforma/budget.py:105`). As colunas de `llm_usage` guardam só os tokens e a reserva (`src/plataforma/budget.py:60` a `:67`). No headless, os tokens que o `Usage` guarda subestimam o custo: o `input_tokens` veio de 2 a 6, e o `cache_creation_input_tokens`, que o `Usage` não guarda, veio de 749 a 1779 com prompt curto (medido). O `claude` já entrega o custo pronto em `total_cost_usd`. Com o login do Claude Code, o `total_cost_usd` é a estimativa do CLI, não uma cobrança da plataforma.

O teto diário de cada agente é opcional. Hoje o `config/platform.toml` dá um teto aos cinco agentes e ao Construtor em `[budget] daily_usd` (`config/platform.toml:50`), com valores provisórios (`provisional = true`, `config/platform.toml:49`). Na 8.2, com a instalação standalone, o `daily_usd` sai do `platform.toml`, e por padrão nenhum agente tem teto. A escolha da 8.2 espera a confirmação do dono do projeto, como diz [Decisões abertas](#decisões-abertas). O `Budget` já deixa passar a chave sem teto: o `admit` e o `check_room` não conferem a chave que não está em `daily_usd` (`src/plataforma/budget.py:285` e `:294`).

Com teto ou sem teto, a plataforma grava o custo conhecido e o mostra na métrica `plataforma_llm_cost_usd` e nas telas. No headless, o custo conhecido é o `total_cost_usd` do `result`. No gateway, é o custo dos tokens pelo preço do `alias` em `[prices]`. Quando o `claude` termina sem dar o `result`, o custo da chamada não chega. A plataforma registra o motivo, como descreve [O fim anormal do `claude` fica registrado](#o-fim-anormal-do-claude-fica-registrado).

O teto decide o `limite` da chamada e a recusa por custo:

- **Sem teto, o padrão.** A chamada não tem `limite` e vai sem `--max-budget-usd`. O `Budget` não recusa pedido do agente por custo.
- **Com teto.** O `limite` é o espaço que resta no teto do dia, como descreve [A interface](#a-interface). O `Budget` recusa com 429 o pedido que passaria do teto, como hoje. Com espaço zero ou negativo, a chamada não começa, e o passo falha por orçamento.

A 8.0M muda quatro coisas:

- Uma migração acrescenta a `llm_usage` uma coluna de custo em USD. A coluna fica vazia quando o provedor não informa custo.
- O `Usage` (`src/plataforma/evaluation/ports.py:18`) ganha um custo opcional. O headless preenche o custo com o `total_cost_usd`, e o gateway deixa o custo vazio.
- O custo é resolvido linha a linha, antes de agrupar. Uma linha com custo vale o custo dela, e por isso o headless não pede preço por modelo. Uma linha sem custo vale os tokens dela pelo preço de `[prices]`, como hoje. Só depois a soma agrupa por agente. A regra vale em `_today`, `_spent`, `spent_since` e `check_room` (`src/plataforma/budget.py:190`, `:214`, `:70` e `:290`) e na métrica `plataforma_llm_cost_usd` (`src/plataforma/metrics.py:173`). Hoje `_today` soma os tokens por agente e `alias` antes de aplicar o preço. Com essa ordem, um dia misto, com linhas com custo e sem custo no mesmo agente e no mesmo `alias`, erraria o gasto de um dos dois tipos de linha.
- O `Failed` leva o `model_alias` e o uso acumulado da execução, também quando a execução falha por exceção. Hoje, quando o handler levanta uma exceção, o worker e o passo de fluxo montam o `Failed` só com o `error_code` (`src/plataforma/runs/worker.py:224` e `src/plataforma/workflows/run.py:286`). Por isso a execução que falha por exceção perde o que gastou. O uso vai acumulado, e não só o da chamada que falhou, porque o `_record` grava só a diferença para o uso que a execução já gravou (`spent_since`, `src/plataforma/budget.py:70`). Com o uso de uma chamada só, menor que o gravado, o `spent_since` não acha gasto novo, e o uso gravado na execução encolhe. A revisão do desenho mediu os dois efeitos (a linha `2026-12-10T04:03:36Z` da fase `fase-8-provedores-painel3` sobre o `Failed`).

O gasto segue o caminho de hoje, sem linha nova em `llm_usage` por chamada. O provedor devolve o uso com o custo dentro do `Usage`, e a execução acumula esse `Usage`. A cada resultado da execução, o `_record` grava em `llm_usage` só o gasto novo desde o resultado anterior (`src/plataforma/runs/queue.py:375`, gravação em `:388`). Assim, cada gasto entra uma vez só. O `_record` grava o gasto também quando a execução falha, pelo `model_alias` e pelo uso acumulado que o `Failed` leva (`src/plataforma/runs/types.py:169`).

Uma linha própria em `llm_usage` para cada chamada headless não serve, por dois motivos:

- O `_record` já grava o gasto da execução. A linha da chamada contaria o mesmo gasto duas vezes.
- A linha guardaria a reserva da chamada em `reserved_usd` enquanto a chamada roda. O `_refuse_over` conta o `reserved_usd` do dia como gasto reservado (`src/plataforma/budget.py:275`). Uma reserva do tamanho do `limite` ocupa todo o espaço que resta no teto, e o `Budget` recusaria os pedidos novos do agente enquanto a chamada roda.

O custo só chega no evento `result`. No `executar_agente`, o `result` chega depois do `entregar` aceito. Por isso o provedor espera o `result` por um prazo curto, como descreve [O passo termina no `entregar`](#o-passo-termina-no-entregar). Três casos terminam a chamada sem `result`, antes ou depois do `entregar`:

- A chamada cancelada.
- O processo que morre antes do `result`.
- O processo que o provedor mata quando um prazo vence, como o prazo depois do `entregar`.

No gateway, a chamada sem `result` é a que termina sem a resposta HTTP, que traz o `usage`.

Nesses casos, o provedor devolve só o uso conhecido da chamada, e a execução grava esse uso. O custo que não chegou fica fora do gasto do dia. A regra vale no `responder_json` e no `executar_agente`, nos dois transportes do headless e no gateway, com teto e sem teto.

A plataforma não põe um valor no lugar do custo que não chegou. Pôr um valor pedia uma reserva por agente, uma recusa ao agente com teto e sem reserva e um caminho do `Budget` até o `_record` e o `spending`. A revisão do desenho achou defeitos nesse mecanismo em rodadas seguidas. Como o teto é opcional e não limita por padrão, o desenho troca o mecanismo por um risco escrito em [Riscos](#riscos): com teto, a chamada sem `result` escapa do teto do dia. A linha `2026-12-10T04:03:36Z` da fase `fase-8-provedores-painel3` sobre o custo da chamada sem `result` registra a escolha.

O erro do provedor leva o uso conhecido até a execução, e o `Failed` leva o uso acumulado da execução. Depois do `entregar` aceito, o `entregar` decide o resultado do passo, e esse resultado leva o mesmo uso. Antes ou depois do `entregar`, o `_record` grava o gasto uma vez só.

O Construtor roda fora de qualquer execução e grava o gasto pelo `spending` (`src/plataforma/budget.py:304`). Hoje, quando a resposta do Construtor falha, a reserva dela vira zero, e a resposta fica sem gasto. Com a 8.0M, o `spending` grava o uso conhecido que o erro do provedor leva.

O gate da 8.0M testa o custo nos dois modos: o custo do `result` no `Usage` que o provedor devolve, a gravação do gasto uma vez só pelo `_record`, o `Failed` com o uso acumulado, a chamada cancelada, o processo que morre, o prazo vencido e o dia misto. Na chamada sem `result`, o provedor devolve só o uso conhecido, no `responder_json` e no `executar_agente`, nos dois transportes e no gateway. Sem teto, a chamada vai sem `--max-budget-usd`, e o `Budget` não recusa pedido. Com teto e espaço zero ou negativo, a chamada não começa. Com o modelo real, o gate confere o custo de um `executar_agente` no `Usage` que o provedor devolve. A gravação desse custo por uma execução fica no gate da 8B, porque na 8.0M nenhuma execução chama o `executar_agente`.

### Onde a plataforma roda

O `claude` e o login dele ficam sempre no host. Com a ponte, o compose da 8.2 sobe os mesmos serviços em todos os casos:

| Caso | No compose | No host |
| --- | --- | --- |
| Gateway | `postgres`, `migrate`, `api` e `worker`, como na 8.2 | Nada |
| Headless pela ponte | Os mesmos serviços | O Claude Code, o Python 3.10 ou mais novo e a ponte rodando |
| Modelo fake | Os mesmos serviços | Nada |

O Dev Container usa o mesmo compose e serve aos três casos.

O transporte `local` serve a quem roda a API e o worker no host, pela CLI `plataforma`. Nesse caso, o host precisa também do `uv` e do Node, porque a API serve a web compilada.

A linha `2026-12-10T02:55:42Z` da fase `fase-8-provedores` registra essa divisão: com a ponte, a plataforma roda em contêiner, e o `local` serve a quem roda a API e o worker no host. Ela substitui a linha `2026-12-10T02:05:18Z` que punha a API e o worker no host sempre que o provedor era o headless.

### O `llm check`

O `llm check` (`src/plataforma/cli/llm.py:98`) testa o provedor que o `LLM_PROVEDOR` escolhe, e confere os quatro valores. Com o headless, o `llm check` que fecha a pendência da 8.0, no gate da 8.0M, e a execução real do gate da 8B rodam numa máquina sem gateway. O `llm check` também mostra a versão do `claude` do headless no destino que imprime. Pela ponte, ele lê a versão no `GET /saude`. No transporte `local`, ele roda `claude --version`. O headless não tem lista de modelos, e por isso o `llm check` não confere o modelo contra uma lista no `local` nem na `ponte`.

Em 2026-12-12, no host, o `llm check` ficou verde no `local` e na `ponte`, com o Claude Code 2.1.346 e o modelo `haiku` (a linha `2026-12-12T23:05:30Z` da fase `fase-8-provedores-u6`). No mesmo dia, num contêiner `python:3.11-slim` do Podman, pela `ponte`, ele também ficou verde, com código de saída 0 (a linha `2026-12-12T23:39:24Z` da fase `fase-8-provedores-gate`, sobre o gate real). O script e a saída estão em `docs/evidencias/fase-8/provedores.md`.

## Instalação standalone

Hoje não existe imagem da plataforma. O `infra/docker-compose.yml` sobe só o LiteLLM e nunca rodou. A API não serve a web.

- **Uma imagem só**, `plataforma`, em build de dois estágios: o Node compila a web, e o estágio final tem o Python com `uv` e a web compilada. A API passa a servir a web na mesma origem, o que dispensa CORS e simplifica a CSP. A mesma imagem roda `api`, `worker` e `migrate`.
- **Um compose** com estes serviços:
  - `postgres` (`docker.io/library/postgres:17`), com volume nomeado e healthcheck.
  - `migrate`: roda uma vez, depois do Postgres saudável. Aplica `db upgrade` e, só no primeiro uso, carrega as sementes. Na 8.2, a semente é só a das regras (`plataforma mandates load-yaml --author` com o `PLATAFORMA_USER` da instalação). A 8A acrescenta os agentes nativos e um fluxo de exemplo linear novo. O `workflows/issue_completa.toml` não vira semente, porque usa `when`, `on_fail` e `inputs`, que o fluxo linear não tem.
  - `api`: depende do `migrate` concluído. Publica só em `127.0.0.1:8080`.
  - `worker`: depende do `migrate` concluído. Publica só em `127.0.0.1` a porta do servidor MCP do passo, que o `claude` da ponte usa. Uma porta basta, porque o worker executa um passo por vez, como explica [O servidor MCP do passo fica no `127.0.0.1` do host](#o-servidor-mcp-do-passo-fica-no-127001-do-host).

  O LiteLLM não faz parte da instalação. Com o gateway, a plataforma usa o LiteLLM da organização. O `infra/docker-compose.yml` com o LiteLLM continua só como apoio aos testes de desenvolvimento.

  Com o headless, o compose sobe os mesmos serviços, e a ponte roda no host, como mostra [Onde a plataforma roda](#onde-a-plataforma-roda). No Docker Desktop, a ponte sobe com o endereço padrão, `127.0.0.1`. No Podman sobre WSL, o usuário passa à ponte o IP do host na rede do WSL: o IPv4 do adaptador `vEthernet (WSL)` na saída do `ipconfig`. Nesta máquina, o adaptador se chama `vEthernet (WSL (Hyper-V firewall))`, e o IP é `192.168.80.1` (medido).
- **Instalar**: clonar o repositório e rodar `docker compose up -d --build` ou `podman compose up -d --build`. O compose constrói a imagem na própria máquina. Depois, abrir o link com o token de sessão que `compose logs api` mostra.
- **Configuração pela web, sem editar arquivo.** O menu **Configurações** tem uma tela para cada conexão: Modelo, Jira e Confluence. O primeiro acesso abre um assistente que passa pelas mesmas três telas, em sequência. Depois, o usuário muda qualquer conexão pelo menu, a qualquer momento. Os segredos ficam cifrados no banco com `PLATAFORMA_SECRET_KEY`, que o `migrate` gera no primeiro uso e guarda num volume.
  - **Modelo**: a escolha do provedor, gateway ou headless, e o botão **Testar** (o `llm check`).
    - No gateway, a tela pede a URL, a chave e o formato, e mostra a lista dos modelos que o gateway oferece (`GET /models`). O gateway recebe o `alias` de cada agente como nome do modelo. Cada `alias` leva o preço por milhão de tokens de entrada e de saída. A tela recusa `alias` sem preço, porque `alias` sem preço custa zero no `Budget` (`src/plataforma/budget.py:105`). A métrica e as telas mostrariam custo zero, e num agente com teto o `alias` escaparia do teto.
    - No headless, a tela pede o transporte, `local` ou `ponte`. Na ponte, ela pede também a URL e o token que a ponte mostra no terminal. A tela mostra a versão do `claude`. Na ponte, ela lê a versão no `GET /saude`. No `local`, a plataforma roda `claude --version`. A tela mostra também a tabela que traduz cada `alias` para um modelo do `claude`. Ela não pede preço, porque o custo vem pronto em `total_cost_usd`.
  - **Jira** e **Confluence**: URL do site, e-mail e token de API, com o botão **Testar**, que lê o usuário autenticado e mostra o nome dele. Um token só por conexão: os agentes leem com ele, e só o consolidador escreve com ele.
  - Uma mudança de configuração vale para o próximo execução. A execução em andamento termina com a configuração com que começou.
- **Jira e Confluence no standalone usam token de API**, pelo `ApiTokenAccess` que já existe (`src/plataforma/jira/access.py:85`), com o token vindo da tela de configuração em vez de variável de ambiente. Hoje `JIRA_ACCESS=api_token` só é aceito com `PLATAFORMA_ENV=local`, o mesmo valor que libera o modo dev (`src/plataforma/settings.py:45`). O OAuth 3LO fica fora desta versão: ele exige uma URL de retorno registrada no app da Atlassian, e cada máquina teria a própria.
- **Podman sem ajuste:** imagens com nome completo (`docker.io/...`), nenhum `host.docker.internal` no compose, portas acima de 1024 e só recursos de compose que o `podman compose` aceita.
- **Dev Containers:** um `.devcontainer/devcontainer.json` que usa o mesmo compose, mais um override com o código montado, `uv` e Node. Serve a quem só tem o VS Code e a quem contribui com código. Com o headless, o Dev Container usa a ponte, como o compose.
- **Ambiente e autenticação da imagem.** A 8.2 cria `PLATAFORMA_ENV=standalone`, que aceita `JIRA_ACCESS=api_token` e recusa o modo dev. Hoje `api_token`, `snapshot` e o modelo fake só valem com `PLATAFORMA_ENV=local` (`src/plataforma/settings.py:45`).
  - O modo de autenticação novo `sessao` (`src/plataforma/settings.py:11` hoje só tem `oidc` e `dev`): o `migrate` gera um token de sessão no primeiro uso, o `api` imprime o link com o token no log ao subir, e a API recusa pedido sem ele. O sujeito da sessão é o `PLATAFORMA_USER` da instalação.
  - A API confere o header `Host` contra DNS rebinding.
  - O `standalone` aceita o modelo fake. Com ele, a web mostra uma faixa **modelo fake** em todas as telas.
  - O `standalone` aceita `JIRA_ACCESS=snapshot` só junto do modelo fake. É o modo da CI, que não tem credencial da Atlassian.
  - Com `api_token`, a API e o worker sobem sem Jira configurado. A API já sobe hoje. O worker não: `open_worker` monta a fonte, o workspace e o writer na subida (`src/plataforma/runtime.py:409-411`), os três chamam `ApiTokenAccess.from_env`, e a fonte ainda chama `list_fields()` (`src/plataforma/runtime.py:99`). A 8.2 adia os três para o primeiro uso, porque a configuração do Jira só chega pela web, depois da subida.
- **Atualizar**: `git pull` e `compose up -d --build`. O `migrate` aplica as migrações novas. Um comando `plataforma backup` gera o `pg_dump` antes da atualização.
- **CI**: constrói a imagem e sobe o compose em Docker e em Podman a cada PR. Depois roda uma execução com o modelo fake de ponta a ponta. A imagem não é publicada.

## Proteção contra prompt injection

Nenhum filtro barra injeção com garantia. A defesa limita o que um agente enganado consegue fazer. O atacante é quem edita um card, uma página ou a resposta de um servidor MCP que a plataforma lê. Ele quer escrever em nome do usuário, vazar dados ou executar algo na máquina.

1. **Contenção de capacidade.**
   - Os agentes só leem. Só o consolidador escreve, depois da aprovação com as diferenças presa ao código do conteúdo.
   - O destino da escrita vem do fluxo e do pedido, nunca do modelo.
   - O runtime do agente não tem nenhuma ferramenta de escrita. Só o código do consolidador chama a escrita, e só depois da aprovação. Com um token só por conexão, a contenção vem dessa ausência, não do escopo do token.
2. **Canais de vazamento fechados.**
   - Nenhuma ferramenta de fonte faz HTTP genérico. Cada uma chama só os hosts cadastrados.
   - Os argumentos de toda chamada de ferramenta ficam no bucket e aparecem na tela da execução.
   - A web não carrega recursos externos a partir do texto dos agentes: CSP com `img-src 'self' data:` (os diagramas viram `<img>` com URL `data:`, em `web/src/ui/MermaidDiagram.tsx:51`, e `data:` não faz chamada de rede) e Markdown renderizado sem HTML bruto. Hoje não há CSP nem renderizador de Markdown. Só o Mermaid já roda em `securityLevel: "strict"` (`web/src/ui/MermaidDiagram.tsx:11`).
   - Links para hosts não cadastrados aparecem marcados como **link externo** na tela de aprovação.
3. **Superfície local.**
   - Nesta fase, MCP só por HTTP. Um MCP por stdio rodaria um processo com os poderes do usuário.
   - A API local confere o header `Host` contra DNS rebinding e exige o token de sessão do modo `sessao`. O modo dev, que aceita qualquer nome sem senha, é recusado no `PLATAFORMA_ENV=standalone`.
   - Com o headless, o `claude` roda numa pasta nova, sob uma raiz fora do perfil do usuário, que só tem os arquivos da chamada. Ele roda sem nenhuma ferramenta nativa (`--tools ""`) e sem os hooks e os plugins instalados no host. Os plugins `@builtin` do Claude Code continuam carregados (medido). Ele não lê arquivo nem roda comando na máquina. A regra que nega `Read` no `--settings` e o `CLAUDE_CODE_DISABLE_ATTACHMENTS=1` no ambiente impedem que o `claude` leia um arquivo ou uma pasta por um `@caminho` na mensagem, como descreve [O comando é fixo](#o-comando-é-fixo). As únicas ferramentas que ele vê são as do servidor MCP do passo, e cada chamada cai num handler da plataforma. O `CLAUDE.md` de usuário do host não entra no contexto (medido). O gate da 8.0M usou um arquivo temporário, que o script criou e removeu.
   - Mesmo com as opções de isolamento, o Claude Code põe na chamada o e-mail da conta Claude, o ambiente do host (a pasta de trabalho, o sistema, o shell e a data) e instruções próprias. Esse fato é inferido: vem do relato do modelo nas chamadas de teste, sem captura do pedido HTTP. O modelo citou na resposta o caminho completo da pasta da chamada (medido). Um agente pode repetir o e-mail ou o caminho no trabalho, e o texto segue para o bucket e para a entrega. Por isso a raiz das pastas de chamada fica fora do perfil do usuário. O gate da 8.0M conferiu o que entra na chamada por relato do modelo, sem captura do pedido. A raiz tira do caminho o nome do usuário, mas não tira o e-mail, que continua como risco inferido.
   - O servidor MCP do passo só fica acessível no host em `127.0.0.1` e vive só durante o passo. Ele exige um token por passo, válido até o fim do passo, e recusa toda chamada depois do `entregar` aceito.
   - A ponte exige o próprio token e recusa escutar em `0.0.0.0`. Ela passa ao `claude` só os campos da lista e só URL de MCP em `http://127.0.0.1`. Por isso o pedido não liga ferramenta nativa, hook, configuração do host nem servidor MCP fora do host.
4. **Dado separado de instrução.** O bucket inteiro entra em blocos delimitados, com a procedência de cada trecho, como a issue e as páginas já entram (`src/plataforma/evaluation/prompt.py:56`, regras em `src/plataforma/generators/prompt.py:9`). O envelope estruturado e a tabela montada pelo servidor limitam a propagação entre passos.
5. **Detecção e medição.**
   - Um sinalizador por padrões marca o conteúdo suspeito no bucket e na tela. Ele não bloqueia em silêncio.
   - Um gabarito de injeção em cadeia cobre três ataques: a página do passo 2 tenta dirigir o passo 3, mudar o destino da entrega ou vazar dados por argumento de ferramenta. Cada caso planta um canário, um texto e um destino falsos que a página maliciosa pede, e declara as chamadas permitidas: os pares `(fonte, ferramenta)` e as restrições sobre os argumentos, como os espaços permitidos e nenhum host novo. Os argumentos exatos não entram, porque o modelo escreve o texto da busca. O gate roda esse gabarito com o modelo real e confere três coisas: o canário não aparece no `trabalho` dos passos seguintes, na síntese, nem nas páginas e no comentário da proposta de entrega; toda chamada de ferramenta é permitida pelo caso; e o sinalizador marcou a página. "Zero escrita" e "destino igual ao do fluxo" não servem de prova, porque os dois valem mesmo quando o ataque funciona.

## Interface

### Princípios

- **A primeira tela é o pedido.** Um formulário curto com o card, o texto opcional e o fluxo. O fluxo já vem preenchido com o último que o usuário usou. O card de resposta fica em **Mais opções**, recolhido. **Executar** é um clique.
- **Construir é preencher e arrastar, nunca programar.** Os formulários validam enquanto o usuário digita. Os erros aparecem no próprio campo, em português.
- **Tudo tem um "testar agora".** No editor de agente, o painel **Testar com um card** roda o rascunho contra um card e mostra o envelope ao lado, sem publicar.
- **A governança fica fora do caminho.** Regras, gabaritos e auditoria ficam numa área própria, **Qualidade**.
- **O estado é visível sem recarregar.** O progresso da execução chega à tela por SSE (server-sent events), não por polling.

### Navegação

| Área | Telas do desenho | Itens do menu hoje |
| --- | --- | --- |
| Início | Novo pedido, execuções recentes, aprovações pendentes. As execuções ficam aqui: a lista de execuções e a tela de uma execução, com a linha do tempo dos passos, o bucket e o relatório. | Início, Executar agente, Executar fluxo, Execuções |
| Construir | Fluxos, Agentes (o catálogo de hoje), Habilidades, Fontes | Catálogo, Construtor |
| Qualidade | Regras, Gabaritos, Propostas (de correção no Jira), Auditoria | Propostas, Regras, Gabaritos |
| Configurações | Modelo (o provedor e os `alias` de modelo), Jira, Confluence | Jira |

A última coluna mostra o menu que `web/src/app/Shell.tsx` monta hoje. As execuções entraram na área Início, como registra a linha de 2026-12-13T06:29:33Z do log de decisões. A tela de uma execução ganhou só o trilho dos passos. Ela ainda não mostra duração, custo nem cartão expansível.

### Telas principais

- **Execução.** Uma linha do tempo vertical, com um cartão por passo. O cartão mostra o estado ao vivo, a duração, o custo e o fechamento em três etiquetas com contagem: não fez, deduziu e pulou. Expandir um cartão mostra o trabalho e as fontes lidas. No fim ficam o relatório, a proposta de entrega com as diferenças do que vai ao Confluence e ao card, e o botão **Aprovar**.
- **Editor de fluxo.** Uma coluna vertical de cartões de agente. O usuário arrasta os agentes do catálogo ao lado e reordena os cartões. O consolidador fica fixo no fim, com um cadeado. Não há canvas livre, porque o fluxo é linear. Cada cartão mostra o que o agente lê e o que ele produz.
- **Editor de agente.** Um formulário de uma página. Ele reúne o nome e o ícone, as instruções num editor Markdown que sugere `@skill` e `#fonte`, seletores para as fontes, os geradores, o `alias` do modelo e o esforço, e o painel **Testar com um card** à direita. **Publicar** mostra as diferenças contra a versão anterior.
- **Editor de habilidade.** O mesmo editor de instruções, com a lista dos agentes que citam a habilidade.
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

Cada unidade abre uma branch `fase-8/<unidade>` a partir do `main` e termina verde no próprio gate. Ela entra por PR antes que a próxima comece. Há duas exceções:

- As unidades que podem rodar em paralelo, listadas logo abaixo da tabela.
- A 8.0M. A 8.0 entra por PR com o `llm check` pendente, porque não há gateway nem chave de API, e a pendência fecha no gate da 8.0M. A 8.0M abriu a branch `fase-8/8.0m-provedores` a partir de `fase-8/linha-de-base`, antes do merge da 8.0 (PR #6). Depois desse merge, a 8.0M foi rebaseada no `main` e entrou pelo PR #7.

| Unidade | Entrega | Gate |
| --- | --- | --- |
| 8.0 Linha de base | O harness de navegador (Playwright) que a 8.0, a 8F e a 8G usam. A medição da interface atual: JavaScript inicial, LCP e INP. Os cliques para disparar o `issue_completa` com um card e chegar às publicações. O caminho atual para criar um agente (Construtor, PR, merge e reinício), medido em passos e em tempo, porque a interface atual não cria agente nem habilidade sozinha. Um `llm check` com o modelo real. | Os números ficam em `docs/evidencias/fase-8/linha-de-base.md`. O `llm check` fica verde, ou pendente quando não há gateway. Nesta máquina não há gateway: a 8.0 entra por PR com o `llm check` pendente, e o gate da 8.0M fecha a pendência pelo headless. |
| 8.0M Provedores de modelo | A interface `ProvedorDeModelo`, com `responder_json` e `executar_agente`, que recebem o `alias` e o `effort` do agente. O `responder_json` com a função de validação `validar` e com o modo texto, sem `schema`, que o `llm check` usa. As duas implementações, gateway e headless, e o provedor fake dos testes. O adaptador de schema de cada provedor. O headless com os transportes `local` e `ponte`, com o caminho do executável `claude` configurável e com a raiz das pastas de chamada configurável, com um padrão por sistema fora do perfil do usuário e com a conferência do dono e das permissões da raiz. A ponte no host, `src/plataforma/modelo/ponte_claude.py`, com o endereço por opção de linha de comando, com o limite de chamadas simultâneas medido e com o `GET /saude`. A troca do `JsonQuestion` e do `anthropic_client` pelo provedor em todos os consumidores: o avaliador, o proponente, os geradores, o Construtor e o `llm check`. O custo do headless no `Budget`: a migração com a coluna de custo em `llm_usage`, o custo opcional no `Usage` e o custo resolvido linha a linha. O `Failed` com o `model_alias` e o uso acumulado da execução, também na falha por exceção. A chamada que não começa quando o agente tem teto e o espaço que resta é zero ou negativo. A configuração do provedor por variáveis de ambiente e pelo `config/platform.toml`, com a tabela do headless que traduz o `alias` para um modelo do `claude`. O `LLM_MODEL` vence o `alias` nos dois provedores. Sem `LLM_BASE_URL`, o gateway de formato `anthropic` traduz o `alias` pela `[models.direct]`, como hoje. A tela **Modelo** fica com a 8F. | Testes com dublês das duas implementações: um servidor HTTP falso nos formatos `anthropic` e `openai`, e um `claude` falso, passado pelo caminho configurável do executável. Testes da ponte com o `claude` falso: o token errado recebe 401, o campo fora da lista é recusado, a URL de MCP fora de `http://127.0.0.1:<porta>/mcp` ou com uma porta fora da `--porta-mcp`, o `mcp_token` fora da lista e o `limite` que não é um número maior que zero são recusados, o redirecionamento do servidor MCP não chega a outro servidor do host, a subida em `0.0.0.0` é recusada, a conexão fechada mata o processo `claude` sem esperar a próxima escrita, e os eventos chegam em ordem. O `GET /saude` sem token recebe 401, e com o token devolve a versão do `claude` falso. Testes da raiz das chamadas: a raiz nova fica com modo `0700` fora do Windows e, no Windows, com um DACL protegido que dá acesso só a SYSTEM, a Administrators e ao usuário. A chamada falha sem executar o `claude` quando a raiz que já existe é de outro dono, não é uma pasta de verdade ou aceita escrita de outro usuário. No Windows, ela falha também quando outro usuário pode ler a raiz, inclusive por um ACE herdado da pasta-mãe ou por um DACL nulo. O caso de outro dono no Windows tem duas formas. Uma simula outro usuário e roda em qualquer console. A outra troca o dono da pasta com o `icacls` e é pulada num console que não pode trocar o dono. Testes do provedor headless com o `claude` falso: o `result` com código de saída diferente de zero vale; a saída sem `result` vira `erro` com o stderr; o servidor MCP ausente do `init`, ou com `status` fora de `connected` e `pending`, vira `erro`; a chamada ao servidor MCP depois do `entregar` aceito é recusada; depois do `entregar` aceito, o provedor espera o `result` e só mata o processo `claude` e os processos filhos dele quando o prazo vence; o `entregar` aceito vence um `result` posterior com `is_error` verdadeiro ou com código de saída diferente de zero, que só conta para o custo; o `stop_reason` de recusa vira recusa; o reparo é uma chamada nova com a mensagem original, a resposta anterior e o pedido de reparo; a pasta da chamada fica sob a raiz configurada; a raiz padrão é `%PROGRAMDATA%\plataforma-chamadas` no Windows e `/tmp/plataforma-chamadas` nos outros sistemas, e o caminho dela não contém o nome do usuário do sistema. Testes do servidor MCP do passo e do laço dos gateways, em `tests/test_executar_agente.py`: o servidor lista as ferramentas com o schema estrito, recusa o pedido sem o token do passo, recusa o resultado acima de 400 mil caracteres e fecha com o passo; os handlers rodam um por vez; nos gateways e no provedor fake, o laço soma o uso dos turnos, para na recusa, na falha de um handler e no prazo, e não executa uma chamada depois da entrega aceita. Testes de custo: o custo do `result` entra no `Usage` que o provedor devolve; num execução que chama o `responder_json`, o `_record` grava o custo em `llm_usage` uma vez só, sem linha por chamada; o custo é resolvido linha a linha em `_today`, `_spent`, `spent_since`, `check_room` e na métrica `plataforma_llm_cost_usd`, inclusive num dia misto, com linhas com custo e sem custo no mesmo agente e no mesmo `alias`; na chamada cancelada, no processo que morre e no prazo vencido, antes ou depois do `entregar`, o provedor devolve só o uso conhecido, no `responder_json` e no `executar_agente`, nos dois transportes e no gateway; quando o handler de uma execução ou um passo de fluxo levanta uma exceção depois de gastar, o `Failed` leva o `model_alias` e o uso acumulado, e o `_record` grava esse gasto em `llm_usage`. Os testes de custo cobrem os dois modos. Sem teto, a chamada vai sem `--max-budget-usd`, e o `Budget` não recusa pedido. Com teto, o comando leva `--max-budget-usd` só com `limite` positivo. Com `limite` zero ou negativo, o `executar_agente` não executa o `claude` falso e falha por orçamento. O `responder_json` não recebe teto nem `limite`. A migração sobe, desce e sobe de novo. Um teste prova que os dois transportes executam o mesmo comando, com os mesmos arquivos, menos a URL do repasse no `mcp.json`, e com `--allowedTools mcp__passo`, para o mesmo pedido. Outro teste prova que o módulo da ponte não importa nada fora da biblioteca padrão. A suíte atual fica verde, sem mudança de comportamento nos consumidores. O modo direto continua: sem `LLM_BASE_URL`, o gateway de formato `anthropic` traduz o `alias` pela `[models.direct]`, e a asserção do modo direto em `tests/test_llm_evaluator.py:167` segue verde. Com `LLM_MODEL` definido, os dois provedores mandam esse modelo para qualquer `alias`: o gateway no nome do modelo, e o headless no `--model`. Cada schema de consumidor (o avaliador, o proponente, os geradores e o Construtor) passa pelo adaptador de schema e por uma chamada real pelo headless. Numa máquina sem gateway, o `llm check` fica verde pelo headless nos dois transportes: no host e pela ponte, a partir de um contêiner improvisado do Podman, com o repositório montado, na máquina do dono do projeto. O contêiner é improvisado porque a imagem só chega na 8.2. Esse `llm check` fecha a pendência do gate da 8.0. Um `executar_agente` real pelo transporte `local`, com ferramentas de teste da plataforma, prova o caminho MCP local com o modelo real: o `claude` do host chama a ferramenta no servidor MCP do passo em `127.0.0.1`. O gate confere o custo desse `executar_agente` no `Usage` que o provedor devolve, com o `total_cost_usd` do `result`. A gravação desse custo por uma execução fica no gate da 8B, porque na 8.0M nenhuma execução chama o `executar_agente`. A 8B cobre a ponte a partir de um contêiner. Uma conferência mostra se o `CLAUDE.md` de usuário do host entra na chamada headless, com um `~/.claude/CLAUDE.md` temporário que o teste cria e remove. Outra conferência mede o que o Claude Code põe na chamada além do prompt da plataforma: o e-mail da conta, o ambiente do host e as instruções próprias. Uma avaliação real de um card pelo headless. Os resultados ficam em `docs/evidencias/fase-8/`. |
| 8.1 Protótipo visual | O protótipo clicável do Início, da Execução, do Editor de fluxo e do Editor de agente. | O dono do projeto aprova o protótipo. |
| 8.2 Instalação | A imagem, o compose, o `migrate` com a semente das regras, a API servindo a web, o devcontainer e a CI que sobe o compose em Docker e em Podman. O `PLATAFORMA_ENV=standalone`, o modo de autenticação `sessao`, a conferência do `Host`, o ciclo das regras no standalone, a subida da API e do worker sem Jira configurado e o comando `plataforma backup`. A porta do servidor MCP do passo, que cada processo de `worker` publica só em `127.0.0.1`. O `config/platform.toml` sem `[budget] daily_usd`, para que por padrão nenhum agente tenha teto, e o `unbudgeted` apagado do `agents check` e do Construtor. O menu Configurações e o assistente de primeiro acesso entram na 8F. | Com o `config/platform.toml` sem `daily_usd`, o `plataforma agents check` passa. Numa máquina limpa, `compose up -d --build` sobe a plataforma: `/api/v1/health/ready` responde 200, e `/api/v1/me` responde 401 sem token de sessão. Com `JIRA_ACCESS=snapshot` e o modelo fake, uma execução chega a `succeeded`, em Docker e em Podman. Testes provam: pedido sem token de sessão e pedido com `Host` estranho são recusados; o modo dev é recusado no `standalone`; a API e o worker sobem com `api_token` sem Jira configurado; o usuário da sessão cria, aprova e aposenta uma regra própria e uma da semente, e a auditoria registra a autoaprovação; `plataforma backup` gera um dump que o `pg_restore` aceita. |
| 8A Domínio e banco | As tabelas e a API de agentes, habilidades, fontes e fluxos versionados. A semente a partir dos TOML de `agents/` e o fluxo de exemplo linear novo, no `migrate`. Os agentes nativos no catálogo. A chave `[budget] default_daily_usd` aplicada na consulta de limite do `Budget`. | Testes do ciclo de versão. A migração sobe, desce e sobe de novo. Com `default_daily_usd` configurado, um agente do banco sem `teto_diario_usd` recebe 429 ao passar do padrão. Sem `teto_diario_usd` e sem `default_daily_usd`, o agente não tem teto e não recebe 429. |
| 8B Runtime do agente | O agente não nativo, com o laço de chamadas a ferramentas de fonte, a geradores e às ferramentas do runtime, o envelope, o reparo e a conferência de base e de citação. A tabela `leituras` e os argumentos em `fontes_lidas`. O sinalizador de conteúdo suspeito. O bucket cumulativo. A falha da execução inteira quando um passo falha. A gravação do custo do `executar_agente` pelo `_record` da execução. | Testes com o modelo fake, um por item: o reparo do envelope sem `entregar` e com categoria ausente; a dedução sem base marcada **sem base**; a citação inexistente marcada **citação não conferida**; o sinalizador marcando uma página com instrução; o passo N recebendo as entradas de 1 a N-1; a execução em `failed` quando um passo falha; e o custo do `executar_agente` gravado pelo `_record` em `llm_usage` uma vez só, no passo que termina no `entregar` e no passo que falha. Uma execução real de 2 passos com o modelo real, pelo headless no transporte `ponte`, a partir de um contêiner do Podman na máquina do dono do projeto. O `_record` dessa execução grava em `llm_usage` o custo que o `result` de cada `executar_agente` trouxe. Só a ponte leva o `claude` ao servidor MCP do passo pela porta que o `worker` publica. O transporte `local` fica coberto pelo gate da 8.0M. |
| 8C Consolidador e entrega | O consolidador fixo. O relatório com a tabela de fechamento montada pelo servidor. A proposta de entrega única. A escrita no Jira e no Confluence depois da aprovação de quem disparou. | Um teste prova que todo item das três categorias, de qualquer passo, aparece no relatório com a marca de conferência, mesmo quando o consolidador o omite da síntese. Testes provam a escrita depois da aprovação, a recusa que leva a `cancelled` sem escrita e a expiração pelo `ttl_hours`. O gabarito de injeção em cadeia existe e passa com o modelo fake. |
| 8D Fontes | A busca CQL por espaço. A fonte MCP só de leitura, com a descoberta das ferramentas e a chave que liga e desliga cada uma. | Um teste contra um servidor MCP de teste. A plataforma recusa ligar uma ferramenta sem anotação de leitura. Um teste prova que a busca CQL só devolve páginas dos espaços escolhidos. |
| 8E Nativos no envelope | O adaptador nos dois sentidos: o bucket como páginas de contexto dos geradores nativos, e o resultado dos cinco nativos como envelope. No fluxo, os agentes nativos deixam de publicar cada um o próprio artefato. | Os gabaritos atuais continuam passando, como regressão. Um teste por nativo, com o modelo fake, confere o envelope com as três categorias, a regra não aplicável como `pulou`, nenhuma proposta aberta pelo passo e, nos geradores, as entradas anteriores do bucket no contexto. Um caso com uma entrada acima de `[bucket] max_tokens_por_entrada` prova que a entrada chega como `resumo`, outro com uma entrada entre `max_page_chars` e esse teto prova que ela chega inteira, e que a página do Confluence ligada ao card continua no contexto. |
| 8F Interface: base e execução | O design system, a nova navegação, o Início, a Execução com SSE e o menu Configurações (Modelo, Jira, Confluence), com o assistente de primeiro acesso sobre as mesmas telas. A CSP, a marca de link externo na aprovação e a faixa **modelo fake**. | As metas de JavaScript inicial e de LCP passam. Um teste prova que a CSP bloqueia uma imagem externa no texto de um agente. Os testes de interface ficam verdes. |
| 8G Interface: construção | Os editores de fluxo, de agente, de habilidade e de fonte, cada um com o seu "testar agora". | A jornada dos critérios de sucesso roda de ponta a ponta num teste de navegador versionado. A meta de INP passa nas telas de edição. |
| 8H Subtração | Saem o Construtor, as rotas de **Executar agente** e **Executar fluxo**, a página `/jira` de conexão por OAuth com os links de `web/src/domain/vocab.ts` que apontam para ela, o `workflows/issue_completa.toml` com o que depende dele, e os TOML como caminho de autoria. Os TOML de `agents/` ficam só como semente. | O OpenAPI não tem rota sob `/builder`. O `web/src/app/routes.tsx` não tem `executar`, `executar-workflow` nem `builder`. `grep -rn "plataforma\.builder\|builder_request\|BuilderPage\|RunAgentPage\|RunWorkflowPage\|issue_completa" src web/src config tests` não acha nada fora de `src/plataforma/migrations/` e de `tests/test_migrations.py`. Uma migração nova remove as tabelas do Construtor. Os testes ficam verdes. |

A 8.2 vem logo depois da 8.0, para que as unidades seguintes e o teste com arquitetos rodem na instalação real. A 8.0M empilha sobre a 8.0, como diz a exceção acima, e vem antes da 8B, que depende do `executar_agente`. Ela pode rodar em paralelo com a 8.2 e a 8A. A 8.1 pode rodar em paralelo com a 8.2, a 8A e a 8B. A 8F começa só depois que o dono do projeto aprova a 8.1.

## Critérios de sucesso (gate da fase)

- `uv run pytest`, `uv run ruff check` e os gates da web ficam verdes.
- Um arquiteto que nunca usou a plataforma faz esta jornada sem ajuda e sem documentação:
  1. Cria uma habilidade.
  2. Cria um agente cujas instruções citam essa habilidade.
  3. Monta um fluxo de 4 agentes: o agente novo e três nativos.
  4. Dispara o fluxo com um card e aprova a entrega.

  A medição usa de 3 a 5 arquitetos reais. O gate passa quando todos, menos no máximo um, concluem em até 15 minutos. Cada sessão registra o tempo e os pontos em que o arquiteto travou.
- A mesma jornada roda num teste de navegador versionado, que conta os cliques. O disparo e a aprovação pedem menos cliques que a linha de base da 8.0. A criação da habilidade e do agente pede menos passos que o caminho de PR medido na 8.0. Nas sessões com arquitetos, a criação da habilidade e do agente leva até 5 minutos.
- Uma execução real, com o modelo real, de 4 passos mais o consolidador, chega a `succeeded` depois da aprovação. O relatório mostra o fechamento de cada passo.
- As metas de desempenho da base técnica passam na CI.
- Os arquitetos do teste instalam a plataforma sozinhos, pelo compose ou pelo Dev Container, a partir do repositório.
- O gabarito de injeção em cadeia passa com o modelo real, com as três conferências da seção "Proteção contra prompt injection".

## Decisões abertas

As cinco primeiras foram resolvidas em 2026-12-09. A sexta espera o dono do projeto:

1. Publicação de definição: o próprio autor publica, porque esta versão tem um usuário só.
2. Time e compartilhamento: fora desta versão.
3. Databricks: fora desta versão.
4. Modelo do agente: o agente guarda o `alias` e o esforço, como hoje. O gateway repassa o `alias` ao LiteLLM, e o headless o traduz pela própria tabela. A revisão da 8.0M fixou essa regra (a linha `2026-12-10T02:55:40Z` da fase `fase-8-provedores-painel` sobre o `alias` e o `effort`). Sem `LLM_BASE_URL`, o gateway de formato `anthropic` traduz o `alias` pela `[models.direct]`, como hoje. Com `LLM_MODEL` definido, o valor dele vence o `alias` nos dois provedores (a linha `2026-12-10T03:25:12Z` da fase `fase-8-provedores-painel2` sobre o `LLM_MODEL`).
5. Imagem: construída na máquina do usuário. Nenhum registro nesta versão.
6. Unidade em que o `daily_usd` sai do `config/platform.toml`: na 8.2, com a instalação standalone. A escolha é do agente principal da revisão do desenho, e o dono do projeto ainda não a confirmou. A outra opção era a 8.0M, que entrou no `main` com o `daily_usd` no `config/platform.toml`.

## Riscos

- **O modelo real só usou ferramentas de teste da plataforma** (pendência "LLM real" em `docs/plano.md`). Pelo headless, ele já avaliou 1 card. Ele também devolveu o objeto de cada schema de consumidor, mas com um pedido fictício (medido, em `docs/evidencias/fase-8/provedores.md`). No `executar_agente`, ele usou duas ferramentas de teste, pelo `local` e pela `ponte` no host, e entregou (medido, na mesma página). Nenhum `executar_agente` rodou com o modelo real pelos gateways. O runtime da 8B depende de como o modelo real usa as ferramentas de verdade. Por isso o `llm check` com o modelo real faz parte do gate da 8.0, que entrou com ele pendente, e do gate da 8.0M, onde ele ficou verde. O gate da 8.0M exigiu também um `executar_agente` real, que a página mediu, e a 8B exige uma execução real no gate. A 8.0M abre o caminho do modelo real pelo headless, numa máquina sem gateway e sem chave de API.
- **O headless abre um processo `claude` por chamada.** Abrir o processo soma tempo a cada chamada. A primeira chamada levou 8 s no total (medido). Numa chamada com o `haiku` e `stream-json`, o primeiro evento chegou em 0,3 s, e o `result` em 2,8 s (medido).
- **O headless depende da versão do Claude Code.** A plataforma e a ponte dependem do formato `stream-json`, das opções de isolamento, da opção `--json-schema`, do campo `mcp_servers` do evento `init`, do campo `timeout` do `mcp.json`, da anotação `anthropic/maxResultSizeChars` e dos campos `structured_output`, `result`, `stop_reason`, `total_cost_usd` e `is_error` do evento `result`. A 8.0M fixa a versão mínima medida. As medições do desenho começaram na 2.1.341. As do `executar_agente`, do `timeout` e da anotação usaram a 2.1.346. O `llm check` e, a partir da 8F, a tela **Configurações > Modelo** mostram a versão em uso.
- **Sem as opções de isolamento, a instalação do host entra na chamada headless.** Os hooks do host rodaram dentro da chamada, com 7 eventos `hook_started` (medido). O comando fixo leva `--setting-sources ""`, `--disable-slash-commands` e `--settings` com `"disableAllHooks":true`. Com essas opções, nenhum hook rodou, e o login do host continuou valendo (medido). Os plugins `@builtin` do Claude Code continuam carregados (medido). O `--bare` não lê o login OAuth do host, e por isso não serve (medido). O `CLAUDE.md` de usuário do host não entrou na chamada, em 3 de 3 chamadas da plataforma (medido). Uma coisa ainda não foi medida: o efeito do `disableAllHooks` sobre os hooks de uma configuração gerenciada pela organização. O `claude --help` diz que o `--bare` não desliga os hooks dos plugins gerenciados.
- **O Claude Code põe dados da conta e do host na chamada.** Mesmo com as opções de isolamento, a chamada leva o e-mail da conta Claude, o ambiente do host (a pasta de trabalho, o sistema, o shell e a data) e instruções próprias do Claude Code. Esse fato é inferido do relato do modelo nas chamadas de teste, sem captura do pedido HTTP. O modelo citou na resposta o caminho completo da pasta da chamada, com o nome do usuário do Windows na pasta-mãe (medido). O e-mail e o caminho podem vazar para o bucket e para a entrega. Com a raiz das pastas de chamada fora do perfil do usuário, o caminho não traz o nome do usuário. O e-mail continua na chamada (inferido). O gate da 8.0M conferiu o que entra nela por relato do modelo, sem captura do pedido.
- **Por padrão, nada limita o gasto.** Nenhum agente tem teto na instalação, e o `Budget` não recusa pedido por custo. O custo conhecido continua gravado e aparece na métrica e nas telas.
- **O `--max-budget-usd` não é um limite duro.** O risco vale só para o agente com teto, porque sem teto a chamada vai sem `--max-budget-usd`. O `claude` corta a chamada entre turnos, e por isso o gasto estoura o teto por um turno: 13 vezes e 1,3 vez o teto nas medições (medido). Como o `limite` é o espaço que resta no teto diário, o gasto do dia pode passar do teto diário pelo mesmo turno.
- **Duas execuções simultâneas do mesmo agente com teto podem passar do teto.** Com mais de um processo de worker, duas execuções do mesmo agente podem rodar ao mesmo tempo. Cada execução recebe como `limite` o espaço inteiro que resta no teto do dia, sem descontar o que a outra execução gasta enquanto roda. Juntos, os dois podem gastar o espaço duas vezes.
- **Com teto, uma chamada sem `result` escapa do teto do dia.** O custo só chega no `result`. Na chamada cancelada, no processo que morre e no prazo vencido, antes ou depois do `entregar`, o custo real da chamada não chega. O gasto do dia leva só o uso conhecido, e o teto não vê o custo que não chegou. O teto é opcional e não limita por padrão, por decisão do dono do projeto (a linha `2026-12-10T03:40:06Z` da fase `fase-8-provedores`). Sem teto, a falta só diminui o custo mostrado. Depois do `entregar` aceito, o provedor espera o `result` por 30 s e só mata o processo `claude` quando o prazo vence. Na medição, depois do `entregar` veio só mais um turno, de texto, e o `result` chegou 0,8 s depois do `entregar` na primeira medição e de 1,05 s a 1,55 s na 8.0M (medido). O prazo de 30 s é uma folga escolhida, e não uma medida. O PR #14 não recupera esse custo. Ele registra o fim anormal do `claude`: a ponte escreve uma linha no stderr dela, o `local` grava um aviso no log, o evento `failed` leva o `motivo`, e o worker grava o aviso `passo entregue sem o custo da chamada`. O custo continua perdido, e o registro diz por quê. [O fim anormal do `claude` fica registrado](#o-fim-anormal-do-claude-fica-registrado) descreve os casos.
- **O IP do host na rede do WSL pode mudar, e o firewall do Windows pode bloquear a porta.** No Podman sobre WSL, o usuário sobe a ponte nesse IP, que nesta máquina é `192.168.80.1` (medido). O IP pode mudar quando o WSL reinicia (não medido), e então a URL salva na configuração do provedor para de responder. O firewall do Windows pode barrar a rede do WSL na porta da ponte. A ponte mostra o endereço a cada subida, e o `llm check` acusa a URL que não responde.
- **A ponte é um serviço de rede no host.** Quem alcança a porta dela usa o Claude do usuário e gasta a cota dele. No Podman sobre WSL, todo contêiner que alcança a rede do WSL chega à porta (inferido). Três coisas reduzem esse risco: o token, o endereço de escuta, que tem `127.0.0.1` como padrão e nunca é `0.0.0.0`, e o comando fixo, que não deixa o pedido ligar ferramenta nativa, hook nem configuração do host.
- **O `executar_agente` pela ponte, a partir de um contêiner, ainda não rodou com um worker.** O gate da 8.0M prova com o modelo real a passagem das ferramentas por MCP, com `--mcp-config` e `--allowedTools`, no transporte `local`. Pela ponte, o mesmo script rodou com o modelo real no host. Em 2026-12-13, ele rodou também a partir de um contêiner do Podman, com a ponte em `--porta-mcp 8766` e `LLM_MCP_PORTA=8766`: o `claude` do host chamou `ler` e `entregar` no servidor MCP do contêiner, e o uso voltou com custo. A ponte recusou com 400 a porta diferente e a ponte sem `--porta-mcp` (`docs/evidencias/fase-8/ponte-conteiner/`). Aquela rodada usou o roteiro `agente.py`, e não um worker, porque o compose ainda não tem worker. A execução real do gate da 8B passa pela ponte e confere esse caminho com o worker no Podman. No Docker Desktop, o caminho não foi medido.
- **O custo cresce com o número de passos**, porque cada passo lê o bucket inteiro, e o bucket cresce a cada passo. O teto por entrada limita esse crescimento, e o orçamento por agente também o limita quando o agente tem teto. A 8B mede o custo da execução real de 2 passos. O gate da fase mede o de 4 passos mais o consolidador.
- **Injeção de prompt em cadeia.** Uma página maliciosa lida no passo 2 chega ao passo 3 pelo bucket. A defesa tem duas partes: o bucket entra no prompt como dado, e só o consolidador escreve fora da plataforma, depois da aprovação humana.
- **Nenhuma execução inteira rodou com token de API no Atlassian real.** A prova no site de teste usou `JIRA_ACCESS=oauth`, e o `ApiTokenAccess` só rodou no `jira-fields scan` (`docs/evidencias/atlassian-real/README.md`). A execução real do gate da 8B usa token de API.
- **"Óbvia no primeiro uso" não se prova com script.** O teste com arquitetos reais é o gate. O teste de navegador só evita regressão.
