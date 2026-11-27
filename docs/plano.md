# Plano de desenvolvimento da plataforma de agentes

Esta página lista as fases da plataforma de agentes. Para cada fase, ela dá o estado, o objetivo, as dependências, as entregas e o gate de saída. O gate de saída é a lista de checagens que dizem se a fase terminou.

As fontes são estas:

- a especificação original, em `plataforma-de-agentes-documentacao.pdf`, na raiz do repositório
- o log de decisões, em `decisions.tsv`
- os logs de verificação de cada execução, em `.audit/`
- o histórico do Git, que `git log --oneline --all` mostra

Os desenhos detalhados das fases 1 e 2 ainda não estão versionados. Esta página resume o que eles fixam. As fases 3 a 7 ainda não têm desenho, e as entregas e os gates delas mudam quando o desenho de cada uma for escrito.

Atualize o estado de uma fase no mesmo commit que muda esse estado.

## Estado das fases

| Fase | Escopo | Estado | Branch |
| --- | --- | --- | --- |
| 0 | Decisões | Em andamento | nenhuma |
| 1 | Núcleo de avaliação read-only e gabaritos | Concluída | `fase-1/nucleo-avaliacao` |
| 1B | Validação do LiteLLM e do modelo real | Planejada | nenhuma |
| 2 | API, worker, OAuth Jira e web | Em andamento | `fase-2/api-worker-web` |
| 3 | Proposta, aprovação humana e escrita no Jira | Planejada | nenhuma |
| 4 | Gestão de Mandates e migração dos prompts Rovo | Planejada | nenhuma |
| 5 | Segundo agente | Planejada | nenhuma |
| 6 | Endurecimento | Planejada | nenhuma |
| 7 | Itens por demanda | Planejada, sem ordem entre os itens | nenhuma |

## Princípios de entrega

| Princípio | Regra | Onde aparece |
| --- | --- | --- |
| Gabarito antes de UI | A plataforma mede a qualidade da avaliação antes de existir uma tela. | A fase 1 entrega os gabaritos pela CLI. A web só chega na fase 2. |
| Fatias verticais | Cada fase entrega um fluxo que roda de ponta a ponta. | A fase 1 vai da issue até o veredito. A fase 3 vai da proposta até a escrita no Jira. Builder e busca vetorial ficam para a fase 7. |
| Gate verificável | Cada fase termina em checagens que rodam e respondem sim ou não. | A seção de gate de saída de cada fase. |

## Fase 0: decisões

Estado: em andamento. As decisões que bloqueavam a fase 1 estão fechadas. Três decisões continuam abertas.

Objetivo: fechar as decisões de produto e de infraestrutura que mudam o código antes de o código existir.

Dependências: nenhuma.

### Decisões fechadas

| Decisão | Efeito no código | Linha em `decisions.tsv` |
| --- | --- | --- |
| Uma organização só. | Nenhuma tabela tem `tenant_id`. | `2026-11-27T04:41:01Z` |
| OAuth 3LO do Jira por usuário, com acesso plugável. | A interface `JiraAccess` aceita várias implementações. A conta de serviço entra depois como mais uma. | `2026-11-27T04:41:01Z` |
| O solicitante pode aprovar a própria proposta. | A escrita no Jira usa o token de quem aprovou. Os hashes do payload e do valor-base ainda protegem contra conteúdo trocado e contra base desatualizada. | `2026-11-27T04:41:01Z` |
| Mapeamento de campos do Jira em TOML, pelo nome visível do campo. | `config/jira_fields.toml` guarda nomes de campo. A plataforma resolve o `customfield_ID` no boot, e `plataforma jira-fields scan` gera um rascunho do arquivo. | `2026-11-27T04:43:04Z` |
| Alias `avaliacao-padrao` no LiteLLM. | O código só conhece o alias. O LiteLLM local aponta o alias para `claude-opus-5-5` em `infra/litellm.yaml`. | `2026-11-27T04:45:23Z` |
| Postgres local via `wslc`. | Postgres 17 roda no container `plataforma-pg`, só em `127.0.0.1:5432`. Os testes de Postgres leem `TEST_DATABASE_URL`. | `2026-11-27T06:15:10Z` |

### Decisões abertas

| Decisão | O que ela bloqueia | Como fecha |
| --- | --- | --- |
| Alias real da infra | O uso do gateway LiteLLM da infra no lugar do gateway local. | A infra cria o alias `avaliacao-padrao`. A troca de gateway não muda código. |
| Mapeamento de campos real | A avaliação de issues reais. | Alguém com credencial roda `plataforma jira-fields scan --project <PROJETO>` e `plataforma jira-fields check` contra o Jira real. |
| Prompts Rovo reais para os Mandates | A fase 4. Hoje só existem os Mandates ARQ-014 e ARQ-021, exemplos tirados da especificação e marcados com `example: true`. | O time entrega os prompts Rovo em uso. |

### Gate de saída da fase 0

- Cada decisão aberta tem uma linha com `result` igual a `decidido` no `decisions.tsv`.

## Fase 1: núcleo de avaliação read-only e gabaritos

Estado: concluída na branch `fase-1/nucleo-avaliacao`, no commit `f1be8df`, com 221 testes. Para contar de novo, rode `uv run pytest` nessa branch.

Objetivo: avaliar uma issue do Jira contra os Mandates aplicáveis e medir a qualidade dessa avaliação contra gabaritos. O servidor calcula o veredito e confere a evidência. A fase não escreve no Jira e não tem web. A superfície é uma CLI sobre uma camada de serviço que a fase 2 embrulha.

Dependências: as decisões fechadas da fase 0.

### Entregas da fase 1

A fase entregou estas peças:

- Tipos de domínio em Pydantic v2 e regras puras, sem I/O, em `src/plataforma/evaluation/rules.py`. `check_evidence` confere cada citação contra o texto da issue. `reconcile` garante um finding por Mandate aplicável. `overall` calcula o veredito geral a partir dos Mandates obrigatórios. Um Mandate que depende de campo não mapeado vira `inconclusive` com motivo `field_unmapped`.
- Um grafo LangGraph fixo em código: `load_issue → select_mandates → evaluate → validate`. A issue vem do Jira ou de um snapshot em YAML.
- O `LlmEvaluator`, que chama o SDK `anthropic` com `base_url` no LiteLLM e o alias `avaliacao-padrao`. Um JSON inválido recebe uma tentativa de reparo. Se o reparo falha, a avaliação vira `inconclusive` com motivo `invalid_llm_output`. Uma recusa do modelo vira `inconclusive` com motivo `llm_refusal`.
- O acesso ao Jira pela interface `JiraAccess`, com `ApiTokenAccess` só para dev e CLI. Inclui a resolução de campos por nome, com precedência por projeto e por tipo de issue. Inclui também a conversão de ADF, o formato de texto rico do Jira, para texto plano.
- Os Mandates em `mandates/*.yaml`: ARQ-014 na versão 3 e ARQ-021 na versão 2.
- Os gabaritos, descritos em [Curadoria de gabaritos](#curadoria-de-gabaritos).
- A CLI `plataforma`, com os comandos `evaluate`, `jira-fields` e `gabarito`.

### Curadoria de gabaritos

Um gabarito é uma suite de casos. Cada caso é o snapshot congelado de uma issue, com o veredito que os arquitetos esperam para cada Mandate. A curadoria tem quatro verbos:

- Configurar. O owner da suite define nome, owners, Mandates cobertos, metas e status. Só suite com status `active` roda no CI.
- Incrementar. Qualquer arquiteto propõe casos e dá rótulos. Um caso segue `proposed → accepted → retired` ou `proposed → rejected`, e só caso `accepted` entra na métrica. Os rótulos são append-only: mudar um rótulo cria um rótulo novo que substitui o anterior.
- Criticar. Qualquer arquiteto abre uma crítica sobre uma suite, um caso, um rótulo ou um Mandate. Só o owner da suite resolve a crítica, sempre com uma nota. O efeito de aceitar depende do tipo da crítica e vem de uma tabela em `src/plataforma/gabarito/lifecycle.py`.
- Medir. `plataforma gabarito run` avalia os casos aceitos e compara cada finding com o consenso dos rótulos. Depois, aplica o gate contra as metas da suite e lista as regressões contra o run anterior. O comando sai com código 1 quando o gate falha.

O consenso é derivado e nunca é gravado. Rótulos atuais iguais dão acordo. Rótulos divergentes dão disputa. Casos disputados e casos sem rótulo ficam fora das métricas de acerto e aparecem no relatório como pendência.

A semente `eval/seed/solution_architect.yaml` cria a suite `solution_architect-smoke`, com 12 casos escritos à mão e 24 rótulos do autor `seed`. A semente prova o encanamento e não mede qualidade real. O gabarito real vem do feedback por achado no piloto read-only da fase 2, como registra a linha `2026-11-27T04:45:24Z` do `decisions.tsv`.

### Rodadas de segurança do import

`import_bundle`, em `src/plataforma/gabarito/service.py`, carrega um gabarito a partir de YAML. A revisão de segurança exigiu três rodadas de correção:

| Rodada | Commit | Problema | Correção |
| --- | --- | --- | --- |
| 1 | `31a019e` | O import não checava autorização. Qualquer pessoa criava casos `accepted` numa suite sem ser owner dela. | O import passa a exigir um autor que seja owner. |
| 2 | `2e76826` | A rodada 1 contrariava o desenho, em que qualquer arquiteto propõe casos. | Um não-owner importa casos numa suite existente, sempre como `proposed`. A configuração da suite não muda. |
| 3 | `218bb5a` | A inserção direta, mesmo com checagens, deixava um não-owner forjar autor, `supersedes` e status de crítica. A revisão classificou os dois achados como HIGH. | O import de não-owner chama os mesmos verbos do serviço, com a identidade dele. Só o owner faz restauração confiável, que grava o arquivo como está. Dos 9 testes novos, 6 falham contra `2e76826`. |

Na mesma revisão, o commit `6b11345` restringiu o LiteLLM de `infra/docker-compose.yml` a `127.0.0.1` e tornou `ANTHROPIC_API_KEY` e `LITELLM_MASTER_KEY` obrigatórias.

### Gate de saída da fase 1

O gate foi cumprido no commit `f1be8df`:

- `uv run pytest` passa os 221 testes.
- `uv run ruff check` não acha problema.
- `uv run plataforma gabarito import eval/seed/solution_architect.yaml`, com `PLATAFORMA_USER=arquitetura`, cria a suite com 12 casos e 24 rótulos, sem rede.
- `uv run plataforma gabarito run --suite solution_architect-smoke --fake` roda sem rede e termina com o gate PASSOU e código de saída 0. O avaliador `--fake` é uma heurística: ele acerta 23 dos 24 pares, e o erro é um `false_fail` no caso limítrofe `sa-11`. O resultado prova o encanamento, não a qualidade.
- Um teste exercita o grafo com `SnapshotIssueSource` e um avaliador fake.
- Nenhum segredo está em arquivo versionado, e `.env.example` lista as variáveis.

## Fase 1B: validação do LiteLLM e do modelo real

Estado: planejada.

Objetivo: provar que a avaliação funciona pelo LiteLLM com o modelo real, e registrar a primeira baseline do gabarito `solution_architect-smoke`.

Dependências: só a existência de uma `ANTHROPIC_API_KEY`. A fase roda em paralelo à fase 2.

### Entregas da fase 1B

O LiteLLM sobe com `wslc run`, porque o `wslc` não suporta compose. O container usa a mesma configuração de `infra/docker-compose.yml`:

| Item | Valor em `infra/docker-compose.yml` |
| --- | --- |
| Porta | `127.0.0.1:4000:4000`. O bind fica só em loopback. |
| Volume | `./litellm.yaml:/app/litellm.yaml:ro` |
| Variáveis | `ANTHROPIC_API_KEY` e `LITELLM_MASTER_KEY`, as duas obrigatórias |
| Comando | `--config /app/litellm.yaml --port 4000` |
| Imagem | `ghcr.io/berriai/litellm:main-stable`, uma tag móvel |

A infraestrutura da fase tem estas entregas:

- A imagem do LiteLLM fica fixada por tag de versão ou por digest.
- O equivalente `wslc` substitui `infra/docker-compose.yml`, ou fica documentado ao lado dele.

A fase prova estes comportamentos contra o modelo real:

- O proxy recusa chamada sem `LITELLM_MASTER_KEY`.
- O alias `avaliacao-padrao` resolve para o modelo.
- `uv run plataforma evaluate <ISSUE> --snapshot <arquivo.yaml>` devolve uma avaliação válida.
- O proxy repassa ao modelo o `output_config` com o `effort` de `config/platform.toml`.
- Uma recusa do modelo vira `inconclusive` com motivo `llm_refusal`.
- Um JSON inválido recebe uma única tentativa de reparo.
- O uso de tokens de cada avaliação fica registrado.

A fase também mede estes pontos:

- o comportamento da avaliação sob 429, sob 5xx e sob timeout
- a latência por avaliação
- o custo por avaliação

O primeiro eval real da suite roda com `uv run plataforma gabarito run --suite solution_architect-smoke`, sem `--fake`. O `EvalRun` gravado vira a baseline. Hoje as metas da suite são as da semente smoke: `max_false_fail_rate`, `max_false_pass_rate` e `max_inconclusive_rate` valem 0.25, `max_invalid_evidence_rate` vale 0.0 e `min_cases` vale 10.

### Gate de saída da fase 1B

- A baseline está registrada: um `EvalRun` real da suite `solution_architect-smoke`, com o id anotado no `decisions.tsv`.
- A baseline não tem evidência inválida. A taxa de `invalid_evidence` é 0.
- As metas da suite foram revisadas a partir da baseline, e as metas novas estão versionadas.

## Fase 2: API, worker, OAuth Jira e web

Estado: em andamento na branch `fase-2/api-worker-web`. A unidade 2A está concluída, com 329 testes contra Postgres 17. As unidades 2B e 2C estão em andamento.

Objetivo: as pessoas usam a avaliação read-only e a curadoria de gabaritos pelo navegador. As execuções sobrevivem a reinício. Cada pessoa lê o Jira com a própria permissão. Discordar de um achado cria um caso proposto no gabarito. A fase não escreve no Jira.

Dependências: a fase 1. A API e a web embrulham a camada de serviço da fase 1 e não reimplementam regra de domínio.

### Unidades da fase 2

| Unidade | Escopo | Depende de | Estado |
| --- | --- | --- | --- |
| 2A | Backend: Alembic, usuários, autenticação OIDC e modo dev, fila de execuções, worker, checkpointer Postgres, rotas da API, logs JSON, rotas `/jira/*` como stub que responde 501, e exportação do OpenAPI para `web/openapi.json` com `plataforma openapi`. | Fase 1 | Concluída |
| 2B | `UserOAuthAccess` real: OAuth 2.0 3LO da Atlassian com os escopos `read:jira-work` e `offline_access`, refresh token cifrado com Fernet, rotação atômica do token e estado `needs_reconnect`. Os testes usam `httpx.MockTransport`. | 2A | Em andamento |
| 2C | A web em `web/`, com React, TypeScript e Vite: execução, feedback por achado e curadoria de gabaritos. Os testes usam Vitest e Testing Library contra uma API mockada com MSW. | 2A. Roda em paralelo com 2B. | Em andamento |

A unidade 2A tem, entre outros, estes commits:

- `7f11928`: Alembic, com a migração `0001` criando todas as tabelas, inclusive as de gabarito.
- `ebe68dd`: autenticação OIDC, modo dev só com `PLATAFORMA_ENV=local`, e usuário criado no primeiro acesso.
- `efe196b`: fila durável na tabela `runs`, com claim por `SELECT ... FOR UPDATE SKIP LOCKED`, lease e heartbeat, além do worker e do checkpointer Postgres.
- `42ce236`: testes de Postgres contra o servidor de `TEST_DATABASE_URL`, no lugar do `pgserver` do commit `0fe1374`.

Para listar os commits atuais da fase, rode `git log --oneline fase-1/nucleo-avaliacao..fase-2/api-worker-web`.

- `38486e6`: rotas de execuções, feedback, gabaritos, Mandates e health, com o ator vindo do token.
- `8208558`: rotas `/jira/*` como stub 501, logs JSON e os comandos `plataforma api`, `plataforma worker` e `plataforma openapi`.

O ator de cada ação é o `subject` do token, não o nome exibido, porque o nome pode colidir ou ser editado pela própria pessoa.

### Gate de saída da fase 2

- `uv run pytest` e `uv run ruff check` passam, com os testes de Postgres rodando contra `TEST_DATABASE_URL`.
- Um teste enfileira uma execução, mata o worker no meio, sobe outro worker e vê a execução terminar `succeeded` uma única vez.
- Um teste prova que a aplicação recusa subir em modo dev fora de `PLATAFORMA_ENV=local`.
- Outro teste prova que o autor nos gabaritos vem do token, nunca do corpo da requisição.
- Um terceiro teste prova que a execução de um usuário responde 404 para outro usuário.
- Na web, `npm run build`, `npm run lint`, `npm run typecheck` e `npm test` passam.
- Uma demo local roda API, worker e web em modo dev com o avaliador fake. Na demo, uma pessoa executa uma avaliação de snapshot e discorda de um achado. Depois, ela vê o caso proposto no gabarito, aceita o caso como owner, roda o eval do gabarito e lê o relatório.

## Fase 3: proposta, aprovação humana e escrita no Jira

Estado: planejada.

Objetivo: o agente propõe uma alteração na issue, uma pessoa aprova, e a plataforma escreve no Jira com o token de quem aprovou.

Dependências: a fase 2. A fase usa o OAuth por usuário da unidade 2B, o worker e o checkpointer Postgres da unidade 2A, e a web da unidade 2C.

### Entregas da fase 3

A fase entrega estas peças:

- A máquina de estados da aprovação, gravada no banco.
- O hash do payload e o hash do valor-base. O valor-base é o conteúdo do campo no Jira quando a proposta é criada. A escrita é invalidada se a issue mudou desde então.
- O interrupt e o resume do grafo LangGraph, ligados por `approval_id`.
- A escrita com reconciliação. Como o Jira não oferece idempotency key, a plataforma lê a issue antes de repetir uma escrita e confere se a escrita anterior já aconteceu.
- A tela de diff.
- O escopo OAuth `write:jira-work`.
- A expiração da aprovação, configurável e com padrão de 24h.

### Gate de saída da fase 3

Os testes provam estes comportamentos:

- Uma transição inválida da máquina de estados da aprovação falha.
- Um payload alterado depois da aprovação não chega ao Jira.
- Uma issue alterada no Jira depois da proposta invalida a escrita.
- Uma aprovação vencida não escreve.
- A escrita usa o token de quem aprovou, inclusive quando o solicitante aprova a própria proposta.
- Um worker morto durante a escrita não causa escrita duplicada, porque a retomada reconcilia com o estado da issue.

Na web, a tela de diff mostra o valor atual e o valor proposto antes da aprovação.

## Fase 4: gestão de Mandates e migração dos prompts Rovo

Estado: planejada.

Objetivo: os arquitetos mantêm os Mandates na plataforma, e os prompts Rovo em uso viram Mandates versionados.

Dependências: a fase 2, os prompts Rovo reais e a baseline da fase 1B. A fase 2 dá a API e a web. Os prompts Rovo reais são uma decisão aberta da fase 0. A baseline serve de comparação para o eval. A pendência do rótulo de versão antiga de Mandate, em [Pendências conhecidas](#pendências-conhecidas), também precisa de correção antes, porque o defeito aparece quando um Mandate muda de versão.

### Entregas da fase 4

A fase entrega estas peças:

- O CRUD de Mandates, com versão.
- O fluxo de aprovação de Mandate, com três estados nesta ordem: rascunho, revisão e aprovado.
- O importador dos prompts Rovo, com proveniência. Cada Mandate importado guarda a URL da página do Confluence e o prompt de origem, como pede a página 28 da especificação.
- O eval da suite re-rodado com os Mandates migrados.

### Gate de saída da fase 4

- Um teste prova que só Mandate aprovado e vigente entra na avaliação.
- Outro teste prova que uma transição inválida do fluxo de aprovação falha.
- Nenhum Mandate importado é criado como aprovado.
- Cada Mandate migrado aponta para o prompt Rovo de origem.
- O eval roda com os Mandates migrados, e o relatório compara o resultado com a baseline da fase 1B.

## Fase 5: segundo agente

Estado: planejada.

Objetivo: rodar um segundo agente na plataforma. Registry, factory e TOML de agente entram só nesta fase. Até a fase 4, o grafo do agente `solution_architect` fica fixo em código.

Dependências: as fases 3 e 4.

### Entregas da fase 5

A fase entrega estas peças:

- O registry de agentes, que lista os agentes disponíveis.
- A factory, que monta o grafo de um agente a partir do TOML dele.
- O TOML de agente, com template de fluxo.
- Uma CLI que valida o TOML de agente e roda no CI.
- O segundo agente, com o próprio gabarito.

### Gate de saída da fase 5

- O segundo agente roda de ponta a ponta, definido só pelo TOML dele.
- O `solution_architect` passa a carregar pelo registry, e o gate da suite `solution_architect-smoke` continua passando.
- A CLI de validação roda no CI e recusa um TOML inválido.

## Fase 6: endurecimento

Estado: planejada.

Objetivo: preparar a plataforma para operação contínua.

Dependências: a fase 5. O orçamento de custo parte do custo por avaliação medido na fase 1B.

### Entregas da fase 6

A fase entrega estas peças:

- A retenção de dados, com os findings guardados na auditoria por 365 dias.
- As métricas de operação.
- O orçamento de custo.
- A revisão de segurança, com issues adversariais no gabarito.
- O teste de carga.
- As migrações de banco formais.

### Gate de saída da fase 6

- Um teste prova que os findings ficam na auditoria por 365 dias.
- As métricas de operação definidas no desenho da fase são coletadas.
- O orçamento de custo é aplicado, com valores tirados da medição da fase 1B.
- O gabarito inclui issues adversariais, e o gate da suite passa com elas.
- A revisão de segurança termina sem achado HIGH aberto.
- O teste de carga roda contra a API e o worker, e o resultado fica registrado.
- Toda mudança de schema sai por migração Alembic testada contra Postgres.

## Fase 7: itens por demanda

Estado: planejada, sem ordem entre os itens.

Objetivo: atender pedidos concretos que as fases anteriores não cobrem.

Dependências: um pedido concreto. Nenhum item entra antes de alguém pedir.

### Itens da fase 7

A fase reúne estes itens:

- O Agent Builder até o PR. O Builder recebe uma necessidade em linguagem natural e prepara a mudança no catálogo de agentes até abrir um PR. Ele não faz merge.
- Perfis de modelo.
- Busca vetorial na seleção de Mandates. Hoje a seleção usa só filtro estruturado.
- O catálogo de Skills na UI.
- Preferências pessoais.
- Um backend de tracing de LLM.

### Gate de saída da fase 7

- Cada item ganha desenho e gate próprios quando entra.

## Pendências conhecidas

Estes itens ficaram sem verificação ou sem correção:

| Item | O que ficou de fora | Motivo | Fecha em |
| --- | --- | --- | --- |
| LLM real | Nenhuma avaliação chamou o modelo real. O `LlmEvaluator`, o reparo de JSON, a recusa e o `output_config` só rodaram com fakes. | Não há `ANTHROPIC_API_KEY`. | Fase 1B |
| Jira real | `ApiTokenAccess`, `plataforma jira-fields scan` e `plataforma jira-fields check` nunca falaram com um Jira. O formato da resposta do createmeta é suposição: `fields_of_type`, em `src/plataforma/jira/access.py`, aceita a lista de campos em `fields` ou em `values`. | Não há credencial de Jira. Jira Data Center em container não substitui o Jira Cloud, porque a API dele é diferente: não tem ADF nem OAuth 3LO. | Primeiro acesso a um Jira Cloud real |
| Compose | `infra/docker-compose.yml` nunca subiu. | A máquina não tem Docker, e o `wslc` não suporta compose. | Fase 1B |
| Imagem do LiteLLM | A imagem usa `ghcr.io/berriai/litellm:main-stable`, uma tag móvel. Cada pull pode trazer outra versão. | O LiteLLM nunca subiu, então nenhuma versão foi testada para ser fixada. | Fase 1B |
| Acento no stderr | Mensagens de erro da CLI saem com acento quebrado no console do Windows, como `vari�vel`. | `src/plataforma/cli/__init__.py` reconfigura só `sys.stdout` para UTF-8. Os erros saem por `sys.stderr`, em `src/plataforma/cli/common.py`. Não há correção ainda. | Sem fase definida |
| Rótulo de versão antiga de Mandate | Um rótulo dado para uma versão antiga de um Mandate conta como esperado para a versão atual. | `case_results`, em `src/plataforma/gabarito/metrics.py`, filtra os rótulos só por `mandate_id` e ignora `mandate_version`. Hoje o defeito não aparece, porque cada Mandate tem uma única versão no catálogo YAML. | Antes da fase 4 |
