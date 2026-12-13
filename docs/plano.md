# Plano de desenvolvimento da plataforma de agentes

Esta página lista as fases da plataforma de agentes. Para cada fase, ela dá o estado, o objetivo, as dependências, as entregas e o gate de saída. O gate de saída é a lista de checagens que dizem se a fase terminou.

As fontes são estas:

- a especificação original, em `plataforma-de-agentes-documentacao.pdf`, na raiz do repositório
- o log de decisões, em `decisions.tsv`
- os logs de verificação de cada execução, em `.audit/`
- o histórico do Git, que `git log --oneline --all` mostra
- o mapa da reescrita do histórico, em `docs/evidencias/mapa-sha-reescrita.tsv`

Esta página usa os nomes que a interface web mostra. O código, os arquivos e os comandos usam outros nomes: a regra é `Mandate`, a execução é `run`, o gabarito é `suite`, o fluxo é `workflow`, a habilidade é `Skill`, o Construtor é `builder` e o responsável é `owner`. A tabela completa está em [Nomes no código](manual/referencia.md#nomes-no-código).

Em 2026-11-28, a troca do e-mail de autor reescreveu 175 commits, e o SHA de cada um mudou. Quando `git show` não acha um SHA desta página, o SHA é de antes da reescrita. Procure o SHA na coluna `antigo` do mapa, e a coluna `novo` dá o SHA atual.

Os desenhos detalhados das fases 1 e 2 estão em `docs/desenho/fase-1.md` e `docs/desenho/fase-2.md` desde o commit `ae97e90`. O desenho da fase 3 está em `docs/desenho/fase-3.md` desde o commit `b11b9f1`, e o da fase 4 está em `docs/desenho/fase-4.md` desde o commit `a2c5090`. O desenho da fase 5 está em `docs/desenho/fase-5.md` desde o commit `9cf10f6`. O da fase 5.5 está em `docs/desenho/fase-5_5.md` desde o commit `0cb2d98`, e o da fase 5.6 está em `docs/desenho/fase-5_6.md` desde o commit `bdfe1d8`. O desenho da fase 6 está em `docs/desenho/fase-6.md` desde o commit `fe6996e`. Esta página resume o que eles fixam. A fase 7 ainda não tem desenho no repositório, e as entregas e o gate dela mudam quando o desenho for escrito. O desenho da fase 8 está em `docs/desenho/fase-8.md`.

Atualize o estado de uma fase no mesmo commit que muda esse estado.

## Estado das fases

| Fase | Escopo | Estado | Branch |
| --- | --- | --- | --- |
| 0 | Decisões | Em andamento | nenhuma |
| 1 | Núcleo de avaliação read-only e gabaritos | Concluída | `fase-1/nucleo-avaliacao` |
| 1B | Validação do LiteLLM e do modelo real | Descartada em 2026-12-13 | nenhuma |
| 2 | API, worker, OAuth Jira e web | Concluída, com pendências | `fase-2/api-worker-web` |
| 3 | Proposta, aprovação humana e escrita no Jira | Concluída, com pendências | `fase-3/proposta-aprovacao` |
| 4 | Gestão de regras e migração dos prompts Rovo | Em andamento: 4A e 4B concluídas; 4C bloqueada | `fase-4/mandates` |
| 5 | Segundo agente | Concluída, com pendências | `fase-5/segundo-agente` |
| 5.5 | Agentes geradores: diagramas, ADR e plano de DR | Concluída, com pendências | `fase-5_5/agentes-geradores` |
| 5.6 | Fluxos de agentes, habilidades e Construtor | Concluída, com pendências | `fase-5_6/workflows` |
| 6 | Endurecimento | Concluída, com pendências | `fase-6/endurecimento-v2` |
| 6D | Pendências menores | Concluída, no `main` pelo PR #4 | `fase-6d/pendencias` |
| 7 | Itens por demanda | Planejada, sem ordem entre os itens | nenhuma |
| 8 | Autoria pelo usuário, nova interface e instalação standalone | Em andamento: desenho aprovado em 2026-12-09. A 8.0, a 8.0M e o redesenho da web estão no `main`. | `fase-8/<unidade>` |

Em 2026-11-28, o PR #3 levou ao `main` tudo o que as branches das fases 1 a 6 tinham, no merge commit `ed328db`. No mesmo dia, o PR #4 levou a 6D, no merge commit `bad8ff9`. Os PRs #6 a #15 levaram a fase 8 até hoje, e a seção [Fase 8](#fase-8-autoria-pelo-usuário-e-nova-interface) os lista.

Em 2026-12-13, as branches da coluna Branch foram apagadas depois de entrarem no `main`. Hoje só existe o `main`. Por isso os comandos `git log` desta página usam SHAs no lugar dos nomes das branches. Os SHAs dos comandos são os atuais. Cada comando diz de quais SHAs antigos vêm os SHAs atuais, e o mapa da reescrita, em `docs/evidencias/mapa-sha-reescrita.tsv`, liga os dois.

## Princípios de entrega

| Princípio | Regra | Onde aparece |
| --- | --- | --- |
| Gabarito antes de UI | A plataforma mede a qualidade da avaliação antes de existir uma tela. | A fase 1 entrega os gabaritos pela CLI. A web só chega na fase 2. |
| Fatias verticais | Cada fase entrega um fluxo que roda de ponta a ponta. | A fase 1 vai da issue até o veredito. A fase 3 vai da proposta até a escrita no Jira. O Construtor fica para a fase 5.6, e a busca vetorial fica para a fase 7. |
| Gate verificável | Cada fase termina em checagens que rodam e respondem sim ou não. | A seção de gate de saída de cada fase. |

## Fase 0: decisões

Estado: em andamento. As decisões que bloqueavam a fase 1 estão fechadas. Duas decisões continuam abertas.

Objetivo: fechar as decisões de produto e de infraestrutura que mudam o código antes de o código existir.

Dependências: nenhuma.

### Decisões fechadas

| Decisão | Efeito no código | Linha em `decisions.tsv` |
| --- | --- | --- |
| Uma organização só. | Nenhuma tabela tem `tenant_id`. | `2026-11-27T04:41:01Z` |
| OAuth 3LO do Jira por usuário, com acesso plugável. | A interface `JiraAccess` aceita várias implementações. A conta de serviço entra depois como mais uma. | `2026-11-27T04:41:01Z` |
| O solicitante pode aprovar a própria proposta. | A escrita no Jira usa o token de quem aprovou. Os códigos do conteúdo do payload e do valor-base ainda protegem contra conteúdo trocado e contra base desatualizada. | `2026-11-27T04:41:01Z` |
| Mapeamento de campos do Jira em TOML, pelo nome visível do campo. | `config/jira_fields.toml` guarda nomes de campo. A plataforma resolve o `customfield_ID` no boot, e `plataforma jira-fields scan` gera um rascunho do arquivo. | `2026-11-27T04:43:04Z` |
| Alias `avaliacao-padrao` no LiteLLM. | O código só conhece o alias. O LiteLLM local aponta o alias para `claude-opus-5-5` em `infra/litellm.yaml`. | `2026-11-27T04:45:23Z` |
| Postgres local via `wslc`. | Postgres 17 roda no container `plataforma-pg`, só em `127.0.0.1:5432`. Os testes de Postgres leem `TEST_DATABASE_URL`. | `2026-11-27T06:15:10Z` |
| Mapeamento de campos real, no site de teste `jbravobr.atlassian.net`. | `plataforma jira-fields scan --project PSR` e `plataforma jira-fields check` rodaram contra o Jira real. `config/jira_fields.toml` reflete o site desde o commit `096e01b`, e **Critérios de aceite** resolve para `customfield_10046` no projeto `PSR`. O Jira da organização precisa do mesmo `check` no primeiro acesso. A prova está em `docs/evidencias/atlassian-real/README.md`. | `2026-11-27T15:37:11Z` |
| Depois da aprovação, a escrita não se cancela. | `POST /runs/{id}/cancel` recusa com 409 `domain_rule` toda execução que já tem `proposal_id`: em `waiting` a saída é rejeitar a proposta, e depois da aprovação a escrita segue até a situação final. A web esconde **Cancelar execução** nessas execuções. O teste é `tests/test_api_proposals.py::test_an_approved_proposal_cannot_be_cancelled_through_its_run`. | `2026-11-27` |

### Decisões abertas

| Decisão | O que ela bloqueia | Como fecha |
| --- | --- | --- |
| Alias real da infra | O uso do gateway LiteLLM da infra no lugar do gateway local. | A infra cria o alias `avaliacao-padrao`. A troca de gateway não muda código. |
| Prompts Rovo reais para as regras | A fase 4. Hoje o agente `solution_architect` só tem as regras ARQ-014 e ARQ-021, exemplos tirados da especificação e marcados com `example: true`. | O time entrega os prompts Rovo em uso. |

### Gate de saída da fase 0

- Cada decisão aberta tem uma linha com `result` igual a `decidido` no `decisions.tsv`.

## Fase 1: núcleo de avaliação read-only e gabaritos

Estado: concluída na branch `fase-1/nucleo-avaliacao`, no commit `f1be8df`, com 221 testes. O PR #3 levou a branch ao `main`. Para contar de novo, faça o checkout do commit `2bef868`, o `f1be8df` do mapa da reescrita, e rode `uv run pytest`.

Objetivo: avaliar uma issue do Jira contra as regras aplicáveis e medir a qualidade dessa avaliação contra gabaritos. O servidor calcula o veredito e confere a evidência. A fase não escreve no Jira e não tem web. A superfície é uma CLI sobre uma camada de serviço que a fase 2 embrulha.

Dependências: as decisões fechadas da fase 0.

### Entregas da fase 1

A fase entregou estas peças:

- Tipos de domínio em Pydantic v2 e regras puras, sem I/O, em `src/plataforma/evaluation/rules.py`. `check_evidence` confere cada citação contra o texto da issue. `reconcile` garante um finding por regra aplicável. `overall` calcula o veredito geral a partir das regras obrigatórias. Uma regra que depende de campo não mapeado vira `inconclusive` com motivo `field_unmapped`.
- Um grafo LangGraph fixo em código: `load_issue → select_mandates → evaluate → validate`. A issue vem do Jira ou de um snapshot em YAML.
- O `LlmEvaluator`, que chama o SDK `anthropic` com `base_url` no LiteLLM e o alias `avaliacao-padrao`. Um JSON inválido recebe uma tentativa de reparo. Se o reparo falha, a avaliação vira `inconclusive` com motivo `invalid_llm_output`. Uma recusa do modelo vira `inconclusive` com motivo `llm_refusal`.
- O acesso ao Jira pela interface `JiraAccess`, com `ApiTokenAccess` só para dev e CLI. Inclui a resolução de campos por nome, com precedência por projeto e por tipo de issue. Inclui também a conversão de ADF, o formato de texto rico do Jira, para texto plano.
- As regras em `mandates/*.yaml`: ARQ-014 na versão 3 e ARQ-021 na versão 2.
- Os gabaritos, descritos em [Curadoria de gabaritos](#curadoria-de-gabaritos).
- A CLI `plataforma`, com os comandos `evaluate`, `jira-fields` e `gabarito`.

### Curadoria de gabaritos

Um gabarito é um conjunto de casos. O código chama o gabarito de `suite`. Cada caso é o snapshot congelado de uma issue, com o veredito que os arquitetos esperam para cada regra. A curadoria tem quatro verbos:

- Configurar. O responsável do gabarito define nome, responsáveis, regras cobertas, metas e situação. Só o gabarito com situação `active` roda no CI.
- Incrementar. Qualquer arquiteto propõe casos e dá rótulos. Um caso segue `proposed → accepted → retired` ou `proposed → rejected`, e só caso `accepted` entra na métrica. Os rótulos são append-only: mudar um rótulo cria um rótulo novo que substitui o anterior.
- Criticar. Qualquer arquiteto abre uma crítica sobre um gabarito, um caso, um rótulo ou uma regra. Só o responsável do gabarito resolve a crítica, sempre com uma nota. O efeito de aceitar depende do tipo da crítica e vem de uma tabela em `src/plataforma/gabarito/lifecycle.py`.
- Medir. `plataforma gabarito run` avalia os casos aceitos e compara cada finding com o consenso dos rótulos. Depois, aplica o gate contra as metas do gabarito e lista as regressões contra a execução anterior. O comando sai com código 1 quando o gate falha.

O consenso é derivado e nunca é gravado. Rótulos atuais iguais dão acordo. Rótulos divergentes dão disputa. Casos disputados e casos sem rótulo ficam fora das métricas de acerto e aparecem no relatório como pendência.

A semente `eval/seed/solution_architect.yaml` cria o gabarito `solution_architect-smoke`, com 12 casos escritos à mão e 24 rótulos do autor `seed`. A semente prova o encanamento e não mede qualidade real. O gabarito real vem do feedback por achado no piloto read-only da fase 2, como registra a linha `2026-11-27T04:45:24Z` do `decisions.tsv`.

### Rodadas de segurança do import

`import_bundle`, em `src/plataforma/gabarito/service.py`, carrega um gabarito a partir de YAML. A revisão de segurança exigiu três rodadas de correção:

| Rodada | Commit | Problema | Correção |
| --- | --- | --- | --- |
| 1 | `31a019e` | O import não checava autorização. Qualquer pessoa criava casos `accepted` num gabarito sem ser responsável por ele. | O import passa a exigir um autor que seja responsável. |
| 2 | `2e76826` | A rodada 1 contrariava o desenho, em que qualquer arquiteto propõe casos. | Quem não é responsável importa casos num gabarito existente, sempre como `proposed`. A configuração do gabarito não muda. |
| 3 | `218bb5a` | A inserção direta, mesmo com checagens, deixava quem não é responsável forjar autor, `supersedes` e status de crítica. A revisão classificou os dois achados como HIGH. | O import de quem não é responsável chama os mesmos verbos do serviço, com a identidade dele. Só o responsável faz restauração confiável, que grava o arquivo como está. Dos 9 testes novos, 6 falham contra `2e76826`. |

Na mesma revisão, o commit `6b11345` restringiu o LiteLLM de `infra/docker-compose.yml` a `127.0.0.1` e tornou `ANTHROPIC_API_KEY` e `LITELLM_MASTER_KEY` obrigatórias.

### Gate de saída da fase 1

O gate foi cumprido no commit `f1be8df`:

- `uv run pytest` passa os 221 testes.
- `uv run ruff check` não acha problema.
- `uv run plataforma gabarito import eval/seed/solution_architect.yaml`, com `PLATAFORMA_USER=arquitetura`, cria o gabarito com 12 casos e 24 rótulos, sem rede.
- `uv run plataforma gabarito run --suite solution_architect-smoke --fake` roda sem rede e termina com o gate PASSOU e código de saída 0. O avaliador `--fake` é uma heurística: ele acerta 23 dos 24 pares, e o erro é um `false_fail` no caso limítrofe `sa-11`. O resultado prova o encanamento, não a qualidade.
- Um teste exercita o grafo com `SnapshotIssueSource` e um avaliador fake.
- Nenhum segredo está em arquivo versionado, e `.env.example` lista as variáveis.

## Fase 1B: validação do LiteLLM e do modelo real

Estado: descartada em 2026-12-13. O usuário não tem gateway real nem LiteLLM para rodar o teste, e tirou os dois do escopo (linha `2026-12-13T16:19:19Z`, fase `gateways`, do `decisions.tsv`). O caminho do modelo real é o `claude` em modo headless, da unidade 8.0M. A baseline do gabarito com o modelo real não rodou. As pendências que citam a fase 1B em "Fecha em" ficam sem fase. O texto abaixo guarda o escopo original.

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
| Imagem | `ghcr.io/berriai/litellm:main-stable`, fixada pelo digest `sha256:ce00096d…` desde o commit `e62417e` |

A infraestrutura da fase tem estas entregas:

- O LiteLLM do digest fixado sobe e passa nas provas desta fase.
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

A primeira execução real do gabarito roda com `uv run plataforma gabarito run --suite solution_architect-smoke`, sem `--fake`. O `EvalRun` gravado vira a baseline. Hoje as metas do gabarito são as da semente smoke: `max_false_fail_rate`, `max_false_pass_rate` e `max_inconclusive_rate` valem 0.25, `max_invalid_evidence_rate` vale 0.0 e `min_cases` vale 10.

### Gate de saída da fase 1B

- A baseline está registrada: um `EvalRun` real do gabarito `solution_architect-smoke`, com o id anotado no `decisions.tsv`.
- A baseline não tem evidência inválida. A taxa de `invalid_evidence` é 0.
- As metas do gabarito foram revisadas a partir da baseline, e as metas novas estão versionadas.

## Fase 2: API, worker, OAuth Jira e web

Estado: concluída, com pendências, na branch `fase-2/api-worker-web`. A branch entrou no `main` pelo PR #3. O último commit de código é `34616ee`. Nesse commit, o backend passa 376 testes contra o Postgres 17 de `TEST_DATABASE_URL`, e a web passa 35 testes. Para contar de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida. Para contar os testes da web, rode `npm test` em `web/`.

O gate escrito passou inteiro. Em 2026-11-27, o OAuth da Atlassian rodou contra o site de teste `jbravobr.atlassian.net`, com uma conta só. A autenticação OIDC nunca falou com um provedor real. As lacunas estão em [Pendências conhecidas](#pendências-conhecidas).

Objetivo: as pessoas usam a avaliação read-only e a curadoria de gabaritos pelo navegador. As execuções sobrevivem a reinício. Cada pessoa lê o Jira com a própria permissão. Discordar de um achado cria um caso proposto no gabarito. A fase não escreve no Jira.

Dependências: a fase 1. A API e a web embrulham a camada de serviço da fase 1 e não reimplementam regra de domínio.

### Unidades da fase 2

| Unidade | Escopo | Depende de | Estado |
| --- | --- | --- | --- |
| 2A | Backend: Alembic, usuários, autenticação OIDC e modo dev, fila de execuções, worker, checkpointer Postgres, rotas da API, logs JSON, rotas `/jira/*` como stub que responde 501, e exportação do OpenAPI para `web/openapi.json` com `plataforma openapi`. | Fase 1 | Concluída |
| 2B | `UserOAuthAccess` real: OAuth 2.0 3LO da Atlassian com os escopos `read:jira-work` e `offline_access`, refresh token cifrado com Fernet, rotação atômica do token e estado `needs_reconnect`. Os testes usam `httpx.MockTransport`. | 2A | Concluída |
| 2C | A web em `web/`, com React, TypeScript e Vite: execução, feedback por achado e curadoria de gabaritos. Os testes usam Vitest e Testing Library contra uma API mockada com MSW. | 2A. Roda em paralelo com 2B. | Concluída |

A unidade 2A tem, entre outros, estes commits:

- `7f11928`: Alembic, com a migração `0001` criando todas as tabelas, inclusive as de gabarito.
- `ebe68dd`: autenticação OIDC, modo dev só com `PLATAFORMA_ENV=local`, e usuário criado no primeiro acesso.
- `efe196b`: fila durável na tabela `runs`, com claim por `SELECT ... FOR UPDATE SKIP LOCKED`, lease e heartbeat, além do worker e do checkpointer Postgres.
- `42ce236`: testes de Postgres contra o servidor de `TEST_DATABASE_URL`, no lugar do `pgserver` do commit `0fe1374`.
- `38486e6`: rotas de execuções, feedback, gabaritos, regras e health, com o ator vindo do token.
- `8208558`: rotas `/jira/*` como stub 501, logs JSON e os comandos `plataforma api`, `plataforma worker` e `plataforma openapi`.

O ator de cada ação é o `subject` do token, não o nome exibido, porque o nome pode colidir ou ser editado pela própria pessoa.

No fim da unidade 2B, o backend passava 371 testes. A unidade tem estes commits:

- `72e0829`: configuração do app OAuth e da chave da plataforma, lida no boot.
- `f936775`: `UserOAuthAccess` real, com OAuth 3LO por pessoa.
- `fe25f17`: recusa do `state` reusado no callback.
- `d681da8`: rotas `/jira` ligadas ao OAuth e conexão com o Jira exigida antes da execução.

No fim da unidade 2C, a web passava 23 testes. A unidade tem estes commits:

- `5b98703`: projeto Vite e tipos gerados do `openapi.json`.
- `7bdd34b`: execução, feedback por achado e curadoria de gabaritos.
- `b5a04b6`: testes com MSW.
- `ce279ea`: correções de layout achadas na demo.

O merge `f478183` junta as duas unidades na branch da fase.

### Rodada de integração

Depois do merge `f478183`, a rodada de integração fez estes commits:

- `9cf5fbb`: a web adota o contrato da 2B. A página `/jira` lê `?status=connected` ou `?error=<código>` e mostra a mensagem da tabela `JIRA_RETURN`, em `web/src/domain/vocab.ts`. Depois, a página limpa a query string. O 503 `jira_oauth_not_configured` vira aviso. A web passa 30 testes.
- `84b49cc`: `POST /agents/{id}/runs` repetido com a mesma `idempotency_key` e o mesmo corpo devolve a execução existente (200). A API devolve a execução mesmo depois de a pessoa desconectar o Jira. A checagem de conexão só vale para criar execução nova. O backend passa 372 testes.
- `de912c1`: o schema `Critique` da API ganha `case_id`. O servidor deriva o `case_id` a cada leitura e não o grava. A rota `GET /critiques/{id}` entra na API. A tela da crítica liga o rótulo criticado ao caso dele. O backend passa 373 testes.
- `34616ee`: correção de segurança de um achado MEDIUM. Antes, `GET /jira/callback` não tinha autenticação e confiava só no `state` assinado. Quem gerasse um link de conexão e o mandasse para outra pessoa recebia os tokens do Jira dela. Agora `GET /api/v1/jira/callback` não grava nada. A rota só redireciona para a página `/jira/retorno` da web, com `code` e `state` ou com `error` e `state`. A página tira `code` e `state` da URL com `history.replaceState` e chama `POST /api/v1/jira/callback`, que exige autenticação. Essa rota recusa com 403 `invalid_state` o `state` de outra pessoa, antes de gastar o nonce e antes de trocar o code. O backend passa 376 testes, e a web passa 35.

O schema `JiraCallbackErrorBody` lista em enum os códigos de recusa do callback:

| Status | Código |
| --- | --- |
| 403 | `invalid_state`, `access_denied` ou `jira_site_not_allowed` |
| 502 | `jira_oauth_failed` |

O 503 `jira_oauth_not_configured` continua igual, fora desse enum.

Em dev, o callback cadastrado no app OAuth é `http://localhost:5173/api/v1/jira/callback`, na porta do Vite, e não na porta 8000 da API. A API redireciona o callback para a página `/jira/retorno` da web. Essa página precisa do usuário dev, que fica no `sessionStorage` da origem 5173. O Vite repassa `/api` para a API.

Para listar os commits atuais da fase, rode `git log --oneline 2bef868..150baae`. Os dois SHAs são os de `f1be8df` e `34616ee` no mapa da reescrita.

### Gate de saída da fase 2

O gate foi cumprido no commit `34616ee`:

| Item | Resultado | Evidência |
| --- | --- | --- |
| `uv run pytest` e `uv run ruff check` passam, com os testes de Postgres rodando contra `TEST_DATABASE_URL`. | **Passou** | `TEST_DATABASE_URL=postgresql://plataforma:<senha>@127.0.0.1:5432/plataforma uv run pytest` deu `376 passed`, sem teste pulado. `uv run ruff check` deu `All checks passed!`. |
| Um teste enfileira uma execução, mata o worker no meio, sobe outro worker e vê a execução terminar `succeeded` uma única vez. | **Passou** | `tests/test_worker.py::test_run_survives_a_killed_worker_and_succeeds_once` |
| Um teste prova que a aplicação recusa subir em modo dev fora de `PLATAFORMA_ENV=local`. | **Passou** | `tests/test_settings.py::test_dev_auth_is_refused_outside_local` e `tests/test_cli_server.py::test_api_refuses_to_start_in_dev_mode_outside_local` |
| Outro teste prova que o autor nos gabaritos vem do token, nunca do corpo da requisição. | **Passou** | `tests/test_api_gabarito.py::test_actor_comes_from_the_token_never_from_the_body` |
| Um terceiro teste prova que a execução de um usuário responde 404 para outro usuário. | **Passou** | `tests/test_api_runs.py::test_runs_are_visible_only_to_who_asked` |
| Na web, `npm run build`, `npm run lint`, `npm run typecheck` e `npm test` passam. | **Passou** | Os quatro comandos passam em `web/`. `npm test` roda 35 testes em 7 arquivos. `npm run check:api` também passa: `web/src/api/schema.d.ts` está em dia com `web/openapi.json`. |
| Uma demo local roda API, worker e web em modo dev com o avaliador fake. Na demo, uma pessoa executa uma avaliação de snapshot e discorda de um achado. Depois, ela vê o caso proposto no gabarito, aceita o caso como responsável, executa o gabarito e lê o relatório. | **Passou** | Em 2026-11-27, com o roteiro de [Demo local da fase 2](#demo-local-da-fase-2). |

Depois do gate, a prova contra a Atlassian real cobriu mais um ponto do objetivo da fase:

| Item | Resultado | Evidência |
| --- | --- | --- |
| Uma pessoa conecta o Jira pelo OAuth 3LO real e lê as issues com a própria permissão. | **Verificado** | Em 2026-11-27, `ana` conectou o site `jbravobr.atlassian.net` pelo consentimento real. A conexão ficou `connected`, os escopos foram gravados, e o refresh com rotação rodou várias vezes. A avaliação de PSR-2 leu o Jira com o token dela. Veja `docs/evidencias/atlassian-real/README.md`. |

Dois pontos do objetivo da fase ficam **Não verificados**:

- O login OIDC nunca rodou contra um provedor de identidade real. Os testes assinam JWT próprios, e as demos usaram o modo dev.
- Uma segunda pessoa nunca leu o Jira real com a própria permissão. O site de teste tem uma conta só. Leitores com permissões diferentes só rodaram contra `httpx.MockTransport`, em `tests/atlassian.py`.

#### Demo local da fase 2

A demo rodou API, worker e web (Vite) em modo dev, com o avaliador fake e `JIRA_ACCESS=snapshot`. O banco foi um Postgres criado só para a demo, `plataforma_demo_fase2`, e apagado no fim. O Chrome instalado, dirigido por Playwright, fez estes passos:

1. `ana` executou PSR-431.
2. `ana` discordou do achado ARQ-014.
3. O caso proposto apareceu em **Início**, para o responsável `arquitetura`.
4. `arquitetura` aceitou o caso.
5. A execução do gabarito `solution_architect-smoke` terminou com o gate Passou e 13 casos pontuados.
6. O relatório abriu.

A linha `demo` de `.audit/fase-2-integracao.tsv` registra o roteiro e os screenshots.

## Fase 3: proposta, aprovação humana e escrita no Jira

Estado: concluída, com pendências, na branch `fase-3/proposta-aprovacao`. A branch entrou no `main` pelo PR #3. O último commit de código é `6aebc9b`. Nesse commit, o backend passa 596 testes contra o Postgres 17 de `TEST_DATABASE_URL`, e a web passa 63 testes em 9 arquivos. Para contar de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida. Para contar os testes da web, rode `npm test` em `web/`.

O gate escrito passou inteiro. Em 2026-11-27, o fluxo da fase rodou contra o site Jira Cloud de teste `jbravobr.atlassian.net`, com uma conta só. A aprovação por uma segunda pessoa não rodou no Jira real, e o `LlmProposer` nunca chamou o modelo real. As lacunas estão em [Pendências conhecidas](#pendências-conhecidas).

Objetivo: a partir de um achado `fail`, o agente propõe um texto novo para um campo da issue. Uma pessoa vê as diferenças e aprova. A plataforma escreve no Jira com o token de quem aprovou, e só escreve se o payload aprovado e o valor-base continuam os mesmos. Nada chega ao Jira sem aprovação.

Dependências: a fase 2. A fase usa a fila `runs`, o worker com lease e o checkpointer Postgres da unidade 2A, o OAuth por usuário da unidade 2B e a web da unidade 2C. Nenhuma regra da avaliação muda.

### Como a escrita se protege

Proposta e aprovação são uma entidade só, a tabela `proposals`, com status. O banco guarda o payload e o status. O estado do grafo guarda só o `proposal_id`. Três mecanismos protegem a escrita:

- O `payload_hash` prende a aprovação ao conteúdo que a tela mostrou. A escrita recalcula o código do conteúdo e não chama o Jira se ele mudou.
- O `base_hash` é o código do conteúdo do valor do campo no Jira quando a proposta abre. Se o campo mudou desde então, a proposta termina `stale`, sem PUT.
- Antes de cada PUT, a escrita relê o campo. Se o valor já é o proposto, ela marca a proposta `applied` sem PUT. Essa reconciliação faz o papel da idempotency key, que o Jira não tem.

A aprovação vence 24 horas depois de a proposta abrir. O prazo vem de `[approvals] ttl_hours`, em `config/platform.toml`.

### Unidades da fase 3

| Unidade | Escopo | Depende de | Estado | Commits |
| --- | --- | --- | --- | --- |
| 3A | Backend: tipos e máquina de estados da proposta, migração `0003`, portas `Proposer` e `FieldWriter`, overlay local do modo snapshot, grafo e `ProposalRunner`, varredura de expiração, rotas e OpenAPI. O `FieldWriter` do Jira fica como stub, que a 3B troca. | Fase 2 | Concluída | `9367a16`, `12b8aa1`, `3b42817`, `f18d7d1` e `16df749` |
| 3B | `JiraFieldWriter` real, com editmeta, ADF e PUT. `text_to_adf`. Escopo `write:jira-work` no OAuth, coluna `scopes` e `can_write`. Migração `0004`, com a coluna `runs.resumed_at_attempt`, que devolve à escrita as tentativas que a espera gastou. A varredura do worker encerra a proposta presa em `writing`. | 3A | Concluída | `bbbfdd3`, `e880fac`, `bf3c737`, `5e6ccec`, `99142db` e `ffc32f8`, com o merge `b56991e` |
| 3C | A web: diferenças linha a linha pela maior subsequência comum (LCS), tela da proposta, botão **Propor correção**, lista de propostas, propostas pendentes em **Início** e aviso de escrita na página do Jira. Os testes usam Vitest, Testing Library e MSW. | 3A. Roda em paralelo com 3B. | Concluída | `9c1a63e`, `bcda97e`, `e469c08`, `2ca50ae` e `27f6f20`, com o merge `68bb5fe` |

No fim da unidade 3A, o backend passava 533 testes. No fim da unidade 3B, passava 584. No fim da unidade 3C, a web passava 58 testes em 9 arquivos.

### Rodada de integração da fase 3

Depois do merge `68bb5fe`, com 584 testes no backend e 58 na web, a rodada de integração fez estes commits:

- `a8d2a95`: um achado tem no máximo uma proposta em andamento. Um pedido de proposta para uma execução de origem e uma regra que já têm execução não terminada devolve essa execução, com 200. A rodada escolheu o 200 no lugar do 409 por ser o mais simples: o contrato 200 do pedido repetido já existia, e a web já navega para a execução devolvida. A checagem trava a execução de origem com `FOR NO KEY UPDATE`, então dois pedidos simultâneos entram um de cada vez. `RunDetail.proposals` lista os pedidos de proposta da avaliação, com `run_id`, `mandate_id`, `run_status`, `proposal_id` e `status`. A web mostra o último pedido no achado e só oferece **Propor correção** quando ele terminou. Os testes são `tests/test_run_queue.py::test_a_finding_has_at_most_one_live_proposal_run`, `tests/test_run_queue.py::test_a_request_waits_for_another_one_on_the_same_finding` e `tests/test_api_proposals.py::test_a_finding_keeps_one_live_proposal_and_the_evaluation_points_to_it`. Na web, são os testes "depois de recarregar, o achado aponta para a proposta em andamento e não pede outra" e "proposta já decidida volta a oferecer Propor correção, ao lado do link para a anterior", em `web/src/test/proposta.test.tsx`. O backend passa 587 testes, e a web passa 60.
- `e690d70`: `RunSummary` e `RunDetail` ganham `kind`, com os valores `agent_run`, `suite_eval` e `proposal`, além de `source_run_id` e `mandate_id`. `GET /runs` lista avaliações e propostas. A lista de execuções da web ganha a coluna **Tipo**, e a execução de uma proposta liga para a execução de origem. Os testes são `tests/test_api_proposals.py::test_runs_say_their_kind_and_a_proposal_says_where_it_came_from` e, na web, "a lista distingue avaliação de proposta, e a execução da proposta aponta para a de origem". O backend passa 588 testes, e a web passa 61.
- `ebe80a3`: na resposta da API, `requested_by`, `decided_by` e o `actor` dos eventos viram `Person`, com `id` e `display_name`. O schema do evento passa a ser `ProposalEventView`. O nome vem da tabela `users` a cada leitura. A web mostra o nome, ou "você". Os testes são `tests/test_api_proposals.py::test_people_on_the_proposal_come_with_the_name_in_the_users_table` e, na web, "mostra quem pediu, quem decidiu e quem agiu pelo nome, não pelo identificador". O backend passa 589 testes, e a web passa 62.
- `0d2f2c8`: correção de dois estados presos. Antes, uma proposta `pending` cuja execução morria antes de `waiting` ficava `pending` para sempre. Uma proposta `approved` cuja execução terminava antes de `begin_write` só saía no TTL. Agora a varredura do worker, `Proposals.fail_abandoned`, leva a `failed` toda proposta viva cuja execução terminou. A varredura roda no mesmo ciclo do reaper. As propostas `pending` e `approved` recebem o código novo `run_ended`, porque nada chegou ao Jira. A proposta em `writing` recebe `write_unconfirmed`. As transições novas são `(pending, fail)` e `(approved, fail)`, e a tabela passa de 9 para 11 transições. O mesmo commit atualiza `docs/desenho/fase-3.md` e dá à web a mensagem do código `run_ended`. Os testes são `tests/test_proposal_runner.py::test_a_pending_proposal_whose_run_gives_up_before_waiting_fails_in_the_sweep` e `tests/test_proposal_runner.py::test_an_approved_proposal_whose_run_ends_before_writing_fails_in_the_sweep`, nos casos `[cancel]` e `[give_up]`. O backend passa 592 testes, e a web passa 63.
- `6aebc9b`: um timeout do httpx numa leitura do Jira virava `internal_error` na execução. Agora vira `jira_error`. A correção vale para `JiraClient` e para `can_read_issue`, que chama `/mypermissions`. O PUT continua deixando o timeout para a releitura. Os testes são `tests/test_jira.py::test_a_read_that_never_answers_becomes_jira_error` e os casos de timeout em `/mypermissions`, `/field` e `/issue/PSR-431` de `tests/test_jira_oauth.py::test_worker_failures_from_oauth_have_stable_codes`. O backend passa 596 testes, e a API não muda.
- `ef4057c`: evidências da [demo local da fase 3](#demo-local-da-fase-3).

Em cada commit que mudou a API, `uv run plataforma openapi` e `npm run gen:api` rodaram, e `npm run check:api` passou.

Para listar os commits atuais da fase, rode `git log --oneline 150baae..6b243af`. Os dois SHAs são os de `34616ee` e `ef4057c` no mapa da reescrita.

### Gate de saída da fase 3

O gate de `docs/desenho/fase-3.md` foi cumprido no commit `6aebc9b`:

| Item | Resultado | Evidência |
| --- | --- | --- |
| `uv run pytest` e `uv run ruff check` passam contra Postgres. Na web, `npm run check:api`, `npm run typecheck`, `npm run lint`, `npm test` e `npm run build` passam. | **Passou** | `uv run pytest`, com `TEST_DATABASE_URL` apontando para o Postgres 17 local, deu `596 passed`. `uv run ruff check` deu `All checks passed!`. Os cinco comandos da web saem com código 0, e `npm test` roda 63 testes em 9 arquivos. |
| Uma transição inválida da proposta falha, com a tabela inteira coberta. | **Passou** | `tests/test_proposal_rules.py::test_every_pair_of_the_table_is_either_a_transition_or_refused` e `tests/test_proposal_rules.py::test_the_table_has_the_eleven_transitions_of_the_design_and_finals_are_dead_ends` |
| Um payload alterado no banco depois da aprovação não chega ao Jira. | **Passou** | `tests/test_proposal_runner.py::test_payload_changed_in_the_database_after_approval_never_reaches_jira` |
| `approve` com um `payload_hash` diferente do exibido recebe 409, e a proposta continua `pending`. | **Passou** | `tests/test_api_proposals.py::test_approve_with_a_hash_other_than_the_shown_one_is_refused` |
| Uma issue alterada no Jira depois da proposta deixa a proposta `stale`, sem PUT. | **Passou** | `tests/test_proposal_runner.py::test_issue_changed_in_jira_after_the_proposal_is_stale`. Pela API, com o overlay do modo snapshot: `tests/test_api_proposals.py::test_a_base_changed_by_hand_in_the_overlay_makes_the_proposal_stale`. |
| Uma aprovação vencida não escreve, tanto vencida antes de aprovar quanto vencida entre aprovar e escrever. | **Passou** | `tests/test_proposal_runner.py::test_approval_expired_before_approving_never_writes` e `tests/test_proposal_runner.py::test_approval_expired_between_approving_and_writing_never_writes`, este com e sem a varredura. Pela API: `tests/test_api_proposals.py::test_approval_after_expiry_is_refused_and_the_proposal_expires`. |
| A escrita usa o acesso de `approved_by`, inclusive quando o solicitante aprova a própria proposta. Quando outra pessoa aprova, o PUT sai com o token dela. | **Passou** | `tests/test_proposal_runner.py::test_the_write_uses_the_access_of_who_approved`, nos casos `[ana]` e `[bia]`, e `tests/test_jira_writing.py::test_the_put_goes_out_with_the_token_of_whoever_approved`, nos casos `[bia]` e `[ana]` |
| Um worker morto depois do PUT e antes de gravar `applied` não causa segundo PUT. O worker novo reconcilia, e a contagem de PUT fica em 1. | **Passou** | `tests/test_proposal_durability.py::test_worker_killed_after_the_put_reconciles_and_never_puts_twice`, que mata um processo de verdade, e `tests/test_jira_writing.py::test_a_worker_killed_after_the_put_reconciles_and_never_puts_twice`, contra a Atlassian falsa |
| Um worker morto antes de `open_proposal` gravar o checkpoint não cria duas propostas. | **Passou** | `tests/test_proposal_durability.py::test_worker_killed_before_the_open_checkpoint_keeps_one_proposal` |
| Quem não lê a issue recebe 404 no detalhe e no `approve`. | **Passou** | `tests/test_api_proposals.py::test_who_cannot_read_the_issue_gets_404_on_detail_and_approve` |
| Uma conexão sem `write:jira-work` recebe 409 `jira_write_scope_missing` no `approve`. | **Passou** | `tests/test_api_proposals.py::test_a_connection_without_write_scope_cannot_approve` |
| Um campo fora de `mandate.fields`, sugerido pelo modelo, é recusado. | **Passou** | `tests/test_proposal_runner.py::test_a_field_outside_the_mandate_suggested_by_the_model_is_refused` |
| `adf_to_text(text_to_adf(t))` preserva o texto, com casos de listas, linhas vazias e acentos. | **Passou** | `tests/test_adf.py::test_text_to_adf_round_trips_through_adf_to_text`, com a tabela de casos, e `tests/test_adf.py::test_text_to_adf_round_trips_random_texts`, com 2000 textos sorteados por semente fixa |
| Na web, a tela de diferenças mostra o valor atual e o valor proposto antes da aprovação. | **Passou** | O teste "mostra cabeçalho, justificativa e o diff legível sem cor, com o texto do Jira como texto", em `web/src/test/proposta.test.tsx` |
| Uma demo local roda API, worker e web em modo dev, com o avaliador e o proponente fake e o Jira em snapshot com overlay. O roteiro propõe a correção de um achado `fail`, mostra as diferenças, aprova e chega a `applied`. A avaliação seguinte lê o campo novo. Uma segunda proposta, com o valor-base mudado à mão no overlay, termina `stale`. | **Passou** | Em 2026-11-27, com o roteiro de [Demo local da fase 3](#demo-local-da-fase-3). |

Depois do gate, a prova contra o Jira Cloud real cobriu estes itens, com a evidência em `docs/evidencias/atlassian-real/README.md`:

| Item | Resultado | Evidência |
| --- | --- | --- |
| A escrita chega ao Jira real só depois da aprovação, e a avaliação seguinte lê o campo novo. | **Verificado** | A proposta de ARQ-014 para PSR-2 ficou `pending` com a execução em `waiting`. Aprovada, ela foi a `applied` em cerca de 3 segundos. O changelog de PSR-2 mostra a alteração de `description` às 15:39:33Z, pela conta de quem aprovou. A reavaliação deu `pass` em ARQ-014. |
| `approve` com um `payload_hash` diferente do exibido recebe 409. | **Verificado** | A aprovação com o código do conteúdo `000…` recebeu 409 `payload_mismatch`. |
| Uma issue alterada no Jira depois da proposta deixa a proposta `stale`, sem PUT. | **Verificado** | O campo **Critérios de aceite** de PSR-2 foi editado à mão no Jira antes da aprovação da proposta de ARQ-021. A proposta terminou `stale`, e o Jira manteve a edição manual. |
| As suposições de `tests/atlassian.py` valem no Jira real: o formato do editmeta, o ADF em `description` e nos textarea, o ADF estável entre leituras, e as respostas 204, 400 e 404 do PUT. | **Verificado** | A tabela de suposições da página de evidência. O 403 do PUT ficou sem teste. |
| A escrita usa o token de quem aprovou. | **Verificado em parte** | No Jira real, só rodou o caso em que a solicitante aprova a própria proposta. |

Dois pontos do objetivo da fase ficam **Não verificados**:

- A aprovação por uma segunda pessoa nunca rodou no Jira real, porque o site de teste tem uma conta só. O PUT com o token de outra pessoa só rodou contra `httpx.MockTransport`, em `tests/atlassian.py`.
- O `LlmProposer` nunca chamou o modelo real, assim como o `LlmEvaluator`. Os testes e as demos usam proponentes fake. Atualização de 2026-12-12: na unidade 8.0M, uma avaliação real do card `PSR-501` e uma chamada real pelo schema do proponente rodaram pelo headless, como mostra [a evidência dos provedores](evidencias/fase-8/provedores.md).

#### Demo local da fase 3

A demo rodou API, worker e web (Vite) em modo dev, com o avaliador e o proponente fake e `JIRA_ACCESS=snapshot`. O overlay de escrita ficou num diretório fora do repositório. O banco foi um Postgres criado só para a demo, `plataforma_demo_fase3`, e apagado no fim. O Chrome instalado, dirigido por Playwright, fez estes passos:

1. `ana` avaliou PSR-431. Os achados ARQ-014 e ARQ-021 deram `fail`.
2. `ana` pediu a correção de ARQ-014, e a execução da proposta parou em `waiting`.
3. A proposta mostrou as diferenças, com 0 linhas removidas e 2 adicionadas.
4. Depois de recarregar a avaliação, o achado ARQ-014 apontou para a proposta e não ofereceu outro pedido. O achado ARQ-021 ainda ofereceu **Propor correção**.
5. `bia` aprovou a proposta, que terminou `applied`. O overlay ganhou a descrição nova, e `ana` viu o nome `bia` na decisão.
6. A reavaliação leu o campo novo, e ARQ-014 passou.
7. A segunda proposta, para ARQ-021, teve o valor-base mudado à mão no overlay antes da aprovação. Ela terminou `stale`, e o overlay não mudou.
8. A lista de execuções distinguiu avaliação de proposta.

O console do navegador não mostrou erro. Os screenshots vão de `docs/evidencias/fase-3/01-avaliacao-concluida.png` a `docs/evidencias/fase-3/10-lista-de-propostas.png`. A saída do roteiro está em `docs/evidencias/fase-3/demo-output.txt`. A linha `demo` de `.audit/fase-3-integracao.tsv` registra o roteiro.

## Fase 4: gestão de regras e migração dos prompts Rovo

Estado: em andamento, na branch `fase-4/mandates`. A branch entrou no `main` pelo PR #3. As unidades 4A e 4B estão concluídas. A unidade 4C está bloqueada pelos prompts Rovo reais e pela baseline da fase 1B. A fase 1B foi descartada em 2026-12-13, e a baseline não rodou.

O gate da parte desbloqueada passou inteiro. O item da execução do gabarito com as regras migradas fica para a unidade 4C. As lacunas estão em [Pendências conhecidas](#pendências-conhecidas).

Objetivo: os arquitetos mantêm as regras na plataforma, e os prompts Rovo em uso viram regras versionadas.

Dependências: a fase 2, os prompts Rovo reais e a baseline da fase 1B. A fase 2 dá a API e a web. Os prompts Rovo reais são uma decisão aberta da fase 0. A baseline serve de comparação para a execução do gabarito. A pendência do rótulo de versão antiga de regra, em [Pendências conhecidas](#pendências-conhecidas), foi corrigida na unidade 4A.

### Entregas da fase 4

A fase entrega estas peças:

- O CRUD de regras, com versão.
- O fluxo de aprovação de regra: rascunho, revisão e aprovado, mais aposentado e descartado. `docs/desenho/fase-4.md` fixa a tabela de transições.
- O importador dos prompts Rovo, com proveniência. Cada regra importada guarda a URL da página do Confluence e o prompt de origem, como pede a página 28 da especificação.
- A execução do gabarito repetida com as regras migradas.

### Unidade 4A

A unidade 4A tem os commits `f6cb21c`, `40c17ff`, `e86d743`, `72710e7`, `108f001`, `8f9d27c`, `79d3433`, `07b9bce`, `6e53ff1`, `46666d9` e `f7bd5a5`. No commit `f7bd5a5`, o backend passa 673 testes contra o Postgres de `TEST_DATABASE_URL`, e `uv run ruff check` não acha problema. Para contar de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida.

A unidade entregou estas peças:

- As tabelas `mandates` e `mandate_events`, na migração `0005`. Cada versão de uma regra é imutável.
- A máquina de estados da regra, numa tabela de transições, com os status `draft`, `review`, `approved`, `retired` e `discarded`. Aprovar a versão N aposenta a versão N-1 na mesma transação.
- As regras de papel. Quem fez a última edição de uma versão não a aprova. Só um responsável aprova, pede mudança ou aposenta.
- A checagem do submit. O submit exige uma regra completa, com cada campo lógico mapeado em `config/jira_fields.toml`.
- A porta `MandateCatalog`, com duas implementações. `DbCatalog` lê o banco a cada chamada. `StaticCatalog` serve os YAML. O worker lê o catálogo a cada execução.
- Os comandos `plataforma mandates load-yaml` e `plataforma mandates import-rovo`.
- As rotas `/api/v1/mandates` de `docs/desenho/fase-4.md`.
- Dois prompts Rovo fictícios, em `tests/fixtures/rovo/prompts.yaml`.

#### Carregue as regras no banco depois do upgrade

Depois de `plataforma db upgrade`, rode `plataforma mandates load-yaml --author <subject>`. Sem esse comando, a API, o worker, a CLI `gabarito` e `plataforma evaluate` sem `--snapshot` não acham nenhuma regra. `plataforma evaluate --snapshot` continua lendo os YAML de `mandates/`.

#### Desvios do desenho na unidade 4A

A unidade se afasta de `docs/desenho/fase-4.md` nestes pontos:

- O corpo de cada versão é sempre um `MandateDraft`. O `Mandate` completo é montado a partir do registro.
- `catalog.get` devolve um `Mandate` ou nada, e só acha versões aprovadas ou aposentadas.
- Um segundo índice parcial único garante uma só versão aprovada por id.
- As cinco decisões usam uma rota só, `POST /mandates/{id}/versions/{v}/{ação}`.
- `GET /mandates` devolve o registro inteiro da última versão.
- Só um responsável troca os `owners` de um rascunho.
- `load-yaml` entrou antes da troca do catálogo, para que cada commit ficasse verde.

### Unidade 4B

A unidade 4B tem os commits `188a57c`, `6ef5704`, `75f65d3`, `a21150f`, `fbfcf62`, `4684460` e `95f18c9`. O commit `95f18c9` só acrescenta as evidências da demo, e o código dele é o de `4684460`. No commit `95f18c9`, o backend passa 675 testes contra o Postgres de `TEST_DATABASE_URL`, e a web passa 83 testes em 10 arquivos. Na base da unidade, o commit `77e1d4d`, o backend passava 673 testes, e a web passava 64. Para listar os commits, rode `git log --oneline c82427d..36cb119`. Os dois SHAs são os de `77e1d4d` e `95f18c9` no mapa da reescrita. Para contar os testes de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida e `npm test` em `web/`.

A unidade entregou estas peças:

- Os tipos da web regerados por `npm run gen:api`, no commit `188a57c`. O commit corrige os 18 erros de tipo da pendência dos tipos desatualizados. As telas leem `body` do registro da versão, e o vocabulário mostra a situação `discarded` como "Descartada". O consenso `stale` aparece como "Rotular de novo" na tela do caso e como "rotular de novo (rótulos da vN)" no relatório da execução do gabarito. Os testes são "caso rotulado só para uma versão antiga da regra pede rotular de novo", em `web/src/test/curadoria.test.tsx`, e "roda o gabarito e mostra o relatório com gate, regressões e pendências", em `web/src/test/gabarito.test.tsx`. Este último agora confere o caso `sa-13`.
- O filtro `GET /mandates?in_force=true`, no commit `6ef5704`. Ele corrige um risco que a unidade 4A apontou. `GET /mandates?status=approved` filtra pela situação da última versão, e uma regra aprovada com um rascunho aberto sumia da escolha de regras do gabarito. Com `in_force=true`, a rota devolve a versão em vigor hoje, aprovada e na vigência, no lugar da última. A regra de vigência é a mesma do catálogo, `active_mandates`. A web pede `in_force` no formulário do gabarito, na tela do caso e na execução. O filtro venceu um campo `approved_version`, porque o campo não diria se a versão aprovada está na vigência, e o gabarito recusa regra fora da vigência. Os testes, que falharam antes da correção, são `tests/test_api_mandates.py::test_in_force_lists_the_approved_version_even_with_a_draft_open` e, na web, "oferecem a versão em vigor de cada regra, mesmo com um rascunho aberto depois dela", em `web/src/test/gabarito.test.tsx`.
- A rota `GET /api/v1/jira/fields`, no commit `75f65d3`. Ela devolve os campos lógicos de `config/jira_fields.toml`, cada um com os projetos que o mapeiam. `projects` nulo quer dizer todos os projetos. O formulário do rascunho oferece esses campos. `known_fields`, em `src/plataforma/mandates/rules.py`, passou a ser a regra única. `unknown_fields`, que gera o 409 `unknown_field` do submit, usa a mesma lista. O teste é `tests/test_api_mandates.py::test_logical_fields_come_from_the_toml_with_the_projects_that_map_them`, que falhou com 404 antes da rota.
- As telas de regras, no commit `a21150f`, descritas em [Telas de regras](#telas-de-regras). Os testes delas entraram no commit `fbfcf62`. O commit `4684460` corrigiu dois textos que a demo achou: o resultado da importação e o rótulo da busca de regras.
- A dependência `yaml` 2.9.1 na web. O navegador lê o YAML da importação, e a API recebe JSON.

#### Telas de regras

A web ganhou estas rotas:

| Rota | O que mostra |
| --- | --- |
| `/regras` | A lista das regras, com a última versão, a situação dela, a versão em vigor e a severidade. A lista filtra pela situação da última versão e busca por id ou por título. Os botões **Nova regra** e **Importar prompts Rovo** levam às duas rotas seguintes. |
| `/regras/nova` | O formulário que cria o rascunho v1. Quem cria a regra é o primeiro responsável. |
| `/regras/importar` | A importação de prompts Rovo, por YAML colado ou por arquivo enviado. O navegador confere o YAML antes de chamar a API. O resultado lista os prompts criados e os ignorados. |
| `/regras/:mandateId` | A regra, com as abas **Conteúdo**, **Versões**, **Histórico** e **Origem**. |

As abas de `/regras/:mandateId` mostram estes dados:

| Aba | O que mostra |
| --- | --- |
| **Conteúdo** | A última versão e a nota da revisão. Num rascunho, o formulário de edição tem título, texto, severidade, projetos, tipos, campos lógicos do TOML, vigência, fonte, área responsável e responsáveis. A aba também tem as ações sobre a última versão. |
| **Versões** | A tabela das versões e as diferenças por campo entre duas versões escolhidas. O texto aparece linha a linha. |
| **Histórico** | As mudanças de situação. |
| **Origem** | A página do Confluence como link e o prompt original como texto. |

As telas seguem estas regras:

- Só um responsável troca os responsáveis de um rascunho. Para quem não é responsável, o campo **responsáveis** fica só leitura, e o PATCH só manda `owners` quando o campo mudou.
- A tabela `MANDATE_ACTIONS`, em `web/src/domain/vocab.ts`, diz quais ações cada situação oferece: **Enviar para revisão**, **Aprovar**, **Pedir mudança**, **Aposentar** e **Descartar rascunho**. **Pedir mudança** exige uma nota. **Aposentar** e **Descartar rascunho** pedem confirmação. Uma versão aprovada também oferece **Criar nova versão**.
- Os botões que só um responsável usa, **Aprovar**, **Pedir mudança** e **Aposentar**, somem para quem não é responsável. No lugar deles, a tela diz quem são os responsáveis.
- Cada 409 da API de regras tem uma explicação no título do aviso, na tabela `MANDATE_CONFLICT`. Os códigos são `invalid_transition`, `incomplete_mandate`, `unknown_field`, `open_draft_exists`, `same_editor_cannot_approve` e `not_owner`. Depois da recusa, a tela lê a regra de novo.
- As diferenças da aba **Versões** usam `web/src/ui/DiffLines.tsx`, o componente que saiu da tela da proposta. As duas telas usam o mesmo componente.
- A aba **Origem** só faz link de URL http ou https, pela função `safeHttpUrl`, em `web/src/domain/mandates.ts`.
- Na execução, cada achado mostra "Regra X vN", com link para a regra. No relatório da execução do gabarito, cada linha do resultado por regra mostra "X vN".

#### Testes da web da unidade 4B

O commit `fbfcf62` acrescentou 17 testes da web. Dezesseis estão em `web/src/test/regras.test.tsx`:

- "cola o YAML, cria os rascunhos e, importado de novo, ignora os dois"
- "lê o arquivo enviado e recusa YAML fora do formato antes de chamar a API"
- "enviar incompleto é recusado; ana estrutura, põe bia como owner e envia para revisão", que cobre o 409 `incomplete_mandate` e o PATCH
- "quem não é responsável edita o rascunho sem mandar responsáveis e não vê aprovar"
- "ana, que fez a última edição, recebe a recusa; bia, responsável, aprova e a regra entra em vigor", que cobre o 409 `same_editor_cannot_approve`
- "pedir mudança, só com o teclado, exige uma nota, volta para rascunho e mostra a nota"
- "quem não é owner não vê aprovar nem pedir mudança, e lê quem pode"
- "409 $code explica a recusa e a tela relê a regra", nos casos `not_owner`, `invalid_transition`, `open_draft_exists` e `unknown_field`. Em cada caso, outra pessoa muda a regra depois que a tela abriu.
- "caio cria a v4 de ARQ-014, o owner aprova, a v3 fica aposentada e o diff mostra o texto"
- "o diff por campo mostra escopo, campos lógicos e owners como texto"
- "mostra a última versão, a versão em vigor e filtra por status"
- "Nova regra cria o rascunho v1 com quem cria como primeiro owner e abre a regra"
- "o achado diz regra vN e leva à regra"

O décimo sétimo teste é "só deixa virar link a URL http ou https de um prompt importado", no bloco `safeHttpUrl` de `web/src/domain/domain.test.ts`.

#### Desvios do desenho na unidade 4B

A unidade se afasta de `docs/desenho/fase-4.md` nestes pontos:

- `GET /mandates` ganhou o filtro `in_force=true`. O desenho só lista os filtros `status` e `q`.
- `GET /jira/fields` é uma rota nova, fora do desenho. Ela existe para o formulário do rascunho oferecer os campos lógicos do TOML.
- A aba **Conteúdo** mostra a última versão e decide só sobre ela. Para aposentar a versão aprovada enquanto há um rascunho aberto depois dela, só a API serve.
- Os botões de responsável somem para quem não é responsável. O 409 `not_owner` só aparece na tela quando os responsáveis mudam depois que a tela abriu.

### Gate de saída da fase 4

O gate da parte desbloqueada foi cumprido no commit `95f18c9`. Os itens são os critérios de sucesso de `docs/desenho/fase-4.md` e os itens que este plano já listava. O último item fica bloqueado até a unidade 4C.

| Item | Resultado | Evidência |
| --- | --- | --- |
| `uv run pytest` e `uv run ruff check` passam contra Postgres. Na web, `npm run check:api`, `npm run typecheck`, `npm run lint`, `npm test` e `npm run build` passam. | **Passou** | `uv run pytest`, com `TEST_DATABASE_URL` apontando para o Postgres 17 local, deu `675 passed`. `uv run ruff check` deu `All checks passed!`. Os cinco comandos da web saem com código 0, e `npm test` roda 83 testes em 10 arquivos. |
| Só a regra aprovada e vigente entra na avaliação. Rascunho, revisão, aposentada, descartada e fora da vigência ficam de fora, e só a maior versão aprovada entra. | **Passou** | `tests/test_mandate_repository.py::TestCatalog::test_only_approved_and_in_force_enter_and_only_the_highest_version` |
| A tabela de transições inteira, com as transições válidas e as inválidas. | **Passou** | `tests/test_mandate_lifecycle.py::test_the_table_covers_every_status_and_transition`, `tests/test_mandate_lifecycle.py::test_every_pair_of_the_table` e `tests/test_mandate_lifecycle.py::test_final_statuses_accept_nothing` |
| Aprovar a versão N aposenta a versão N-1 na mesma transação. | **Passou** | `tests/test_mandate_repository.py::TestApproval::test_approving_version_n_retires_n_minus_1` e `tests/test_mandate_repository.py::TestApproval::test_retiring_n_minus_1_rolls_back_with_a_failed_approval` |
| Quem editou por último não aprova, e quem não é responsável não aprova. | **Passou** | `tests/test_mandate_lifecycle.py::test_last_editor_does_not_approve_even_as_owner`, `tests/test_mandate_lifecycle.py::test_non_owner_does_not_decide`, `tests/test_mandate_repository.py::TestApproval::test_last_editor_does_not_approve` e `tests/test_mandate_repository.py::TestApproval::test_non_owner_does_not_approve_ask_changes_or_retire`. Pela API: `tests/test_api_mandates.py::test_imported_prompt_is_structured_reviewed_by_another_person_and_evaluates`. Na web: "ana, que fez a última edição, recebe a recusa; bia, responsável, aprova e a regra entra em vigor", "quem não é owner não vê aprovar nem pedir mudança, e lê quem pode" e o caso `not_owner` de "409 $code explica a recusa e a tela relê a regra", em `web/src/test/regras.test.tsx`. |
| Uma versão aprovada é imutável: o PATCH recebe 409. | **Passou** | `tests/test_api_mandates.py::test_approved_version_is_immutable` e `tests/test_mandate_repository.py::TestDrafts::test_approved_version_is_immutable` |
| O submit de um rascunho incompleto ou com campo lógico desconhecido recebe 409. | **Passou** | `tests/test_api_mandates.py::test_submit_refuses_incomplete_or_unknown_field`, `tests/test_mandate_repository.py::TestDrafts::test_draft_accepts_missing_fields_and_submit_refuses_them` e `tests/test_mandate_repository.py::TestDrafts::test_submit_refuses_a_logical_field_outside_the_toml` |
| Nenhuma regra importada do Rovo nasce aprovada. Cada um guarda a URL e o prompt de origem, e reimportar o mesmo prompt não duplica. | **Passou** | `tests/test_api_mandates.py::test_rovo_import_creates_drafts_only_and_is_idempotent` e os testes de `tests/test_mandate_repository.py::TestRovoImport`. Na web: "cola o YAML, cria os rascunhos e, importado de novo, ignora os dois", em `web/src/test/regras.test.tsx`. Na demo: os passos 1 e 2. |
| Uma aprovação vale no worker sem reinício. | **Passou** | `tests/test_worker.py::test_an_approval_after_the_worker_started_enters_the_next_evaluation`. Na demo, ROVO-1 v1 e ARQ-014 v4 entraram nas avaliações seguintes sem reiniciar o worker. |
| Um rótulo de versão antiga não conta como esperado para a versão nova. | **Passou** | `tests/test_gabarito_metrics.py::test_label_for_an_old_version_is_not_expected_for_the_new_one` |
| Uma demo no navegador importa dois prompts Rovo de exemplo, estrutura um, envia para revisão e aprova com outra pessoa. A regra nova entra numa avaliação. Depois, a demo cria uma versão nova de uma regra e vê a anterior aposentada. | **Passou** | Em 2026-11-27, com o roteiro de [Demo local da fase 4](#demo-local-da-fase-4). A versão nova foi a v4 de ARQ-014, e a v3 ficou aposentada. |
| A execução do gabarito roda com as regras migradas, e o relatório compara o resultado com a baseline da fase 1B. | **Bloqueado** | Unidade 4C. Faltam os prompts Rovo reais, uma decisão aberta da fase 0, e a baseline da fase 1B, que foi descartada em 2026-12-13. |

#### Demo local da fase 4

A demo rodou API, worker e web (Vite) em modo dev, com o avaliador fake e `JIRA_ACCESS=snapshot`. A API ficou na porta 8000, e o Vite na porta 5173. O banco foi um Postgres criado só para a demo, `plataforma_demo_fase4`, e apagado no fim. Antes da demo, o banco recebeu `plataforma db upgrade` e `plataforma mandates load-yaml --author arquitetura`. O Chrome instalado, dirigido por Playwright, fez estes passos:

1. `ana` importou `tests/fixtures/rovo/prompts.yaml` enviando o arquivo. ROVO-1 e ROVO-2 nasceram como rascunho v1. A segunda importação do mesmo arquivo deu "0 criados e 2 ignorados".
2. A aba **Origem** de ROVO-1 mostrou o link da página do Confluence e o prompt original.
3. `ana` enviou ROVO-1 para revisão sem estruturar a regra e recebeu 409 `incomplete_mandate`. Ela estruturou a regra e a enviou para revisão. A regra ficou com severidade Obrigatória, projeto PSR, tipo Story, campo lógico Descrição, vigência desde 2026-01-01, a URL da página do Confluence como fonte, área arquitetura e responsáveis `ana` e `bia`.
4. `ana` tentou aprovar e recebeu 409 `same_editor_cannot_approve`.
5. `bia` aprovou, e ROVO-1 v1 entrou em vigor. O histórico mostrou o rascunho criado por `ana` com a nota "importado do Rovo", o envio para revisão por `ana` e a aprovação por `bia`.
6. `bia` avaliou PSR-431. A avaliação usou ARQ-014 v3, ARQ-021 v2 e ROVO-1 v1.
7. `ana` criou a v4 de ARQ-014, mudou o texto e enviou para revisão. `arquitetura`, responsável da regra, aprovou. A v3 ficou `retired`, com `superseded_by` igual a 4. As diferenças da v3 para a v4 mostraram 1 campo mudado, o texto, com uma linha adicionada.
8. `arquitetura` avaliou PSR-431. A avaliação usou ARQ-014 v4.
9. A lista de regras mostrou ARQ-014 v4, ARQ-021 v2 e ROVO-1 v1 aprovadas e em vigor. ROVO-2 v1 ficou em rascunho, sem versão em vigor.

O console do navegador mostrou 2 erros, os dois `Failed to load resource ... 409`. Os dois são as recusas provocadas de propósito nos passos 3 e 4. A primeira rodada da demo achou o texto "2 criados e 0 ignorados, porque já estavam importados" no resultado da importação. O commit `4684460` corrigiu o texto, e a demo rodou de novo no código final. No fim, as portas 8000 e 5173 ficaram livres.

Os screenshots vão de `docs/evidencias/fase-4/01-importacao-rovo.png` a `docs/evidencias/fase-4/10-lista-de-regras.png`. A saída do roteiro está em `docs/evidencias/fase-4/demo-output.txt`. A linha `demo` de `.audit/fase-4b.tsv` registra o roteiro. Os scripts da demo ficaram fora do repositório, porque levam a senha de dev.

## Fase 5: segundo agente

Estado: concluída, com pendências, na branch `fase-5/segundo-agente`. A branch entrou no `main` pelo PR #3. O último commit de código é `13a3dae`. No commit `8fb14fa`, o backend passa 710 testes contra o Postgres 17 de `TEST_DATABASE_URL`. Depois desse commit, o backend não mudou. No commit `13a3dae`, a web passa 91 testes em 11 arquivos. Para contar de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida e `npm test` em `web/`. Para listar os commits da fase, rode `git log --oneline bd1fd56^..428a26d`. Os dois SHAs são os de `9cf10f6` e `13a3dae` no mapa da reescrita.

O gate de `docs/desenho/fase-5.md` passou, menos um item: o fluxo de trabalho do GitHub Actions nunca rodou, porque o repositório não tinha remoto. Esse item fechou em 2026-11-28: o fluxo rodou no GitHub e passou (execução 46136906219, sobre `ed328db`). As regras e o gabarito do Definition of Ready são de exemplo, e o time ainda não os validou. As lacunas estão em [Pendências conhecidas](#pendências-conhecidas).

Objetivo: a plataforma roda mais de um agente. Um TOML define cada agente, um registry carrega os TOML, e uma factory monta o grafo de cada agente. O segundo agente, `definition_of_ready`, avalia se uma Story está pronta para entrar na sprint, com regras e gabarito próprios.

Dependências: as fases 3 e 4. A fase partiu da branch `fase-4/mandates`, com as unidades 4A e 4B concluídas e a unidade 4C bloqueada.

### Entregas da fase 5

A fase entregou estas peças:

- O TOML de agente, em `agents/<id>.toml`. O modelo Pydantic `AgentDefinition`, em `src/plataforma/agents.py`, valida o TOML. O formato é fechado: `flow` só aceita `evaluation`, e `input` só aceita `issue`. Os dois agentes são `agents/solution_architect.toml` e `agents/definition_of_ready.toml`.
- O registry, `AgentRegistry`, que `GET /agents` e o worker leem.
- A factory, `build_agent_graph`, em `src/plataforma/factory.py`. Ela escolhe o template pela tabela `FLOWS` e monta o avaliador com o papel, o alias e o effort do TOML.
- A CLI `plataforma agents check`, que valida os TOML. O fluxo de trabalho `.github/workflows/ci.yml`, do GitHub Actions, roda a CLI. Ele nunca rodou no GitHub até 2026-11-28.
- A ligação entre regra e agente. Cada regra lista em `agents` os agentes em que vale. A avaliação de um agente só usa as regras que o listam.
- O segundo agente, `definition_of_ready`, com as regras de exemplo DOR-001 a DOR-004 e o gabarito de exemplo `definition_of_ready-smoke`.
- A web com mais de um agente. A execução, as regras e os gabaritos mostram o agente. As regras e os gabaritos também escolhem o agente.

### Unidade 5A

A unidade 5A tem os commits `e5e8964`, `9905a30`, `e21c3ba`, `f67caee`, `9956947`, `851ed53`, `13793db` e `464c13b`. O commit `e5019c8` só registra o fechamento da unidade no log. No commit `464c13b`, o backend passa 710 testes contra o Postgres de `TEST_DATABASE_URL`, `uv run ruff check` não acha problema, e `uv run plataforma agents check` sai com código 0. A web passa 83 testes, como na base. A base da fase, o commit `9cf10f6`, tem o código de `95f18c9`: o backend passava 675 testes, e a web passava 83. Para listar os commits, rode `git log --oneline bd1fd56..7a0328a`. Os dois SHAs são os de `9cf10f6` e `e5019c8` no mapa da reescrita.

A unidade entregou estas peças:

- `e5e8964`: `AgentDefinition`, `AgentRegistry` e `plataforma agents check [dir]`. O registry recusa id duplicado e id diferente do nome do arquivo. O `check` valida o schema, os ids, os templates e o alias, e sai com código diferente de 0 e uma mensagem por arquivo e campo. Uma `suite` que não está em `eval/seed/` só gera aviso, porque o `check` roda no CI sem banco. O `solution_architect` sai do dicionário fixo de `src/plataforma/agents.py` e vira `agents/solution_architect.toml`, com o nome e a descrição de antes.
- `9905a30`: a factory. O `role` do TOML abre o system prompt. O papel do `solution_architect` é a primeira frase do prompt antigo, então o system prompt dele não muda, byte a byte. `prompt_version` passa a ser `<agente>@avaliacao-v1`. A execução de um agente fora do registry falha com `domain_rule`, como prova `tests/test_worker.py::test_run_of_an_agent_missing_from_the_registry_fails_as_domain_rule`.
- `e21c3ba`: o campo `Mandate.agents` e a migração `0006`, que dá `["solution_architect"]` a toda regra existente. O catálogo devolve as regras em vigor de um agente, e a factory, o gabarito e `plataforma evaluate` usam esse filtro. `plataforma mandates load-yaml` lê o campo `agents`, e `plataforma mandates import-rovo` ganha `--agent`. Um gabarito só cobre regras do agente dele, como prova `tests/test_gabarito_service.py::TestConfigure::test_suite_covers_only_rules_of_its_agent`.
- `f67caee`: o mapa `HEURISTICS_BY_MANDATE`, em `src/plataforma/evaluation/heuristic.py`. O avaliador fake passa a ter pistas por regra, com o mapa por campo como padrão. Só DOR-002, DOR-003 e DOR-004 têm pista própria. Antes da mudança, DOR-002 e DOR-003 na mesma descrição davam `pass` e `pass`. Depois, dão `pass` e `fail`.
- `9956947`: `agents/definition_of_ready.toml`, as regras de `mandates/DOR-001.yaml` a `mandates/DOR-004.yaml` e a semente `eval/seed/definition_of_ready.yaml`. As regras levam `example: true`. A semente cria o gabarito `definition_of_ready-smoke`, com 12 casos escritos à mão, de PSR-601 a PSR-612. Com o fake, o gate passa com 46 de 48 pares corretos. Os 2 erros são `false_pass` em casos limítrofes.
- `851ed53`: o teste de ponta a ponta do `definition_of_ready`, em `tests/test_dor_end_to_end.py`. O teste vai da API ao worker, à avaliação, à proposta aprovada e à escrita. Outro teste do mesmo arquivo falha se algum arquivo de `src/plataforma` citar o id do agente.
- `13793db`: o fluxo de trabalho `.github/workflows/ci.yml`, do GitHub Actions, com `uv run plataforma agents check`, `uv run ruff check`, `uv run pytest` e os gates da web. O pytest usa um serviço `postgres:17` com autenticação `trust`, para que nenhuma senha fique no arquivo. O fluxo de trabalho só foi validado como YAML e por teste.
- `464c13b`: o agente padrão da CLI e da importação passa a vir de `FIRST_AGENT`.

A verificação final da unidade usou um banco Postgres temporário. O código da base carregou o banco na migração `0005`, e o código novo subiu o banco para `0006`. `load-yaml` rodou de novo sem duplicar as regras ARQ e gravou as DOR. O gabarito `solution_architect-smoke` teve 23 de 24 pares corretos na base e no head.

#### Desvios do desenho na unidade 5A

A unidade se afasta de `docs/desenho/fase-5.md` nestes pontos:

- `agents` fica no corpo JSON da versão, em `mandates.body`, e não numa coluna nova. A migração `0006` só preenche o corpo. O corpo já é o que a pessoa edita, aprova e vê nas diferenças. Numa coluna, a edição, as diferenças, a cópia do rascunho e a importação precisariam de código à parte.
- O submit recusa com 409 `unknown_agent` a regra que lista um agente fora de `agents/`. `plataforma mandates load-yaml` recusa o mesmo caso. A checagem segue o precedente do 409 `unknown_field` e evita uma regra que nunca vale por causa de um erro de digitação.
- Um agente com `proposals = false` recusa o pedido de proposta. O desenho só dizia que o campo decide se o agente oferece **Propor correção**.
- `prompt_version` é `<agente>@avaliacao-v1`. O exemplo do desenho era `definition_of_ready@v1`.
- O agente padrão vem de uma constante só, `FIRST_AGENT`, em `src/plataforma/evaluation/mandates.py`, que vale `solution_architect`. A constante vale para `plataforma evaluate`, para `plataforma mandates import-rovo`, para `POST /mandates/import` e para o YAML sem `agents` em `load-yaml`.
- `GET /mandates?agent=` deixa só as regras que listam o agente. `POST /mandates/import?agent=` escolhe o agente das regras novas. O desenho não lista esses parâmetros.
- `AgentView`, a resposta de `GET /agents`, ganha `proposals` e `suite`.

### Unidade 5B

A unidade 5B tem os commits `d914dd9`, `4f6882d`, `8fb14fa` e `13a3dae`. O commit `2022721` só acrescenta as evidências da demo. A unidade só mudou `web/`, porque a API da unidade 5A já tinha o que as telas usam: o agente na execução e no gabarito, `agents` na regra, `?agent=` na lista e na importação, e `proposals` e `suite` em `AgentView`. No commit `8fb14fa`, o backend passa 710 testes contra o Postgres 17 de `TEST_DATABASE_URL`, `uv run ruff check` não acha problema, e `uv run plataforma agents check` sai com código 0, com os dois agentes ok. No commit `13a3dae`, a web passa 91 testes em 11 arquivos. Na base da unidade, o commit `e5019c8`, a web passava 83 testes. Para listar os commits, rode `git log --oneline 7a0328a..428a26d`. Os dois SHAs são os de `e5019c8` e `13a3dae` no mapa da reescrita.

A unidade entregou estas peças:

- `d914dd9`: a coluna **Agente** na lista de execuções e em **Início**, e o agente no subtítulo da execução. O componente `AgentNames` lê `GET /agents` e troca o id do agente pelo nome. **Propor correção** só aparece quando o agente da execução tem `proposals = true`. A escolha do agente em **Executar agente** já existia, em `web/src/pages/RunAgentPage.tsx`.
- `4f6882d`: o componente `AgentChoice`, com uma caixa por agente de `GET /agents`, na nova regra e no rascunho. A lista de regras ganha a coluna **Agentes** e o filtro `?agent=`, e o detalhe da regra mostra **Agentes**. A importação Rovo ganha a escolha do agente. A tabela `MANDATE_CONFLICT` ganha o texto do 409 `unknown_agent`. No rascunho, um agente que saiu do registry continua visível e pode ser desmarcado. O commit fecha uma pendência da unidade 5A: a regra criada pela web nascia sem agentes e só passava no submit depois de ganhar agentes pela API.
- `8fb14fa`: a lista e a página do gabarito mostram o agente pelo nome. O formulário do gabarito, `SuiteForm`, só oferece as regras em vigor do agente escolhido. Trocar o agente tira as regras do agente anterior.
- `13a3dae`: a importação Rovo começa sem agente escolhido, e **Importar** só habilita depois da escolha. Antes, a tela escolhia o primeiro agente da lista. A API lista os agentes em ordem de arquivo, e `definition_of_ready` vem antes de `solution_architect`. Um prompt Rovo importado sem a pessoa mexer no campo viraria regra do Definition of Ready, enquanto a CLI usa `solution_architect`. A demo mostrou essa ordem no passo 1.

#### Testes da web da unidade 5B

A unidade acrescentou 8 testes, em `web/src/test/agentes.test.tsx`:

- "escolhe o Definition of Ready pela lista do registry; a execução e a lista mostram o agente"
- "Propor correção só aparece quando o agente da execução propõe"
- "Nova regra marca os agentes pela lista do registry, manda agents e o detalhe mostra o agente"
- "a lista mostra os agentes de cada regra e filtra por agente com ?agent="
- "409 unknown_agent explica a recusa; o rascunho troca o agente que saiu do registry e vai para revisão"
- "a importação Rovo pede a escolha do agente das regras novas, sem pré-escolher um"
- "a lista e a página do gabarito mostram o agente pelo nome"
- "o formulário só oferece as regras do agente escolhido e trocar o agente tira as de outro"

Cada teste falha numa asserção com as telas de `e5019c8`, a base da unidade.

#### Desvios do desenho na unidade 5B

A unidade se afasta de `docs/desenho/fase-5.md` nestes pontos:

- A nova regra exige pelo menos um agente, e nenhum agente vem marcado. A API aceita rascunho sem agente, como o desenho pede, e só recusa no submit.
- A importação Rovo exige a escolha do agente, desde o commit `13a3dae`. A API e a CLI continuam com o padrão `FIRST_AGENT`.
- O formulário do gabarito filtra as regras no cliente, por `body.agents`, sobre a mesma consulta `in_force` que a tela já fazia. A tela não faz pedido novo à API. `POST /suites` continua recusando a regra que não vale para o agente do gabarito.

### Gate de saída da fase 5

O gate de `docs/desenho/fase-5.md` passou, menos o item do CI. Os itens são os critérios de sucesso do desenho e os itens que este plano já listava. Os gates do backend foram medidos no commit `8fb14fa`, e os da web no commit `13a3dae`.

| Item | Resultado | Evidência |
| --- | --- | --- |
| `uv run pytest`, `uv run ruff check` e `uv run plataforma agents check` passam. Na web, `npm run check:api`, `npm run typecheck`, `npm run lint`, `npm test` e `npm run build` passam. | **Passou** | No commit `8fb14fa`, `uv run pytest`, com `TEST_DATABASE_URL` apontando para o Postgres 17 local, deu `710 passed`. `uv run ruff check` deu `All checks passed!`. `uv run plataforma agents check` saiu com código 0, com os dois agentes ok. No commit `13a3dae`, os cinco comandos da web saem com código 0, e `npm test` roda 91 testes em 11 arquivos. |
| O `definition_of_ready` roda de ponta a ponta, da API ao worker, à avaliação e à proposta, definido só pelo TOML dele e pelas regras ligadas a ele. | **Passou** | `tests/test_dor_end_to_end.py::test_definition_of_ready_evaluates_proposes_and_writes_with_its_own_rules` e `tests/test_dor_end_to_end.py::test_no_platform_code_names_the_second_agent`. Na demo: os passos 1 a 3. |
| O `solution_architect` carrega pelo registry, e o gate do gabarito `solution_architect-smoke` passa como antes. | **Passou** | `tests/test_agents.py::test_registry_loads_solution_architect_with_the_same_name_and_description_as_before`, `tests/test_llm_evaluator.py::test_solution_architect_system_prompt_is_byte_for_byte_the_one_before_the_toml`, `tests/test_seed.py::test_seed_runs_end_to_end_with_the_fake_evaluator` e `tests/test_gabarito_cli.py::test_import_new_suite_requires_owner_and_existing_accepts_proposals`. A verificação final da unidade 5A mediu 23 de 24 pares corretos na base e no head, como registra `.audit/fase-5a.tsv`. Na demo: o passo 4. |
| Uma regra só entra na avaliação dos agentes listados em `agents`. Uma regra sem agente não passa no submit. | **Passou** | `tests/test_mandate_agents.py::test_a_rule_enters_only_the_evaluation_of_the_agents_it_lists`, `tests/test_mandate_agents.py::TestRepository::test_submit_refuses_a_rule_without_agents_or_with_an_unknown_one`, `tests/test_api_mandates.py::test_submit_refuses_incomplete_unknown_field_or_agent` e `tests/test_dor_end_to_end.py::test_a_new_rule_for_the_dor_enters_only_the_dor_evaluation`. Na demo: os passos 5 a 8. |
| `plataforma agents check` recusa um TOML inválido com uma mensagem que aponta o arquivo e o campo. | **Passou** | `tests/test_agents.py::test_check_refuses_invalid_toml_naming_file_and_field`, nos casos `[campo-desconhecido]`, `[flow-desconhecido]`, `[id-diferente]`, `[id-duplicado]` e `[alias]` |
| O gate do gabarito `definition_of_ready-smoke` passa com o avaliador fake. | **Passou** | `tests/test_seed.py::test_dor_seed_gate_passes_with_the_fake_evaluator` e `tests/test_gabarito_cli.py::test_dor_seed_gate_passes_from_the_cli_with_the_fake`. Na demo: o passo 4. |
| O avaliador fake distingue duas regras no mesmo campo. | **Passou** | `tests/test_heuristic_and_cli.py::test_fake_gives_two_rules_on_the_same_field_their_own_verdict` |
| A CLI de validação roda no CI. | **Pendente no gate. Resolvido em 2026-11-28.** | `.github/workflows/ci.yml` está escrito, e `tests/test_agents.py::test_ci_runs_the_agents_check_before_lint_and_tests` confere os passos dele. O repositório não tinha remoto, e o fluxo de trabalho nunca rodou no GitHub. Em 2026-11-28, a execução 46136906219 do fluxo, sobre `ed328db`, passou nos jobs `backend` e `web`. A fase segue com pendências, que estão em [Pendências conhecidas](#pendências-conhecidas). |
| Na web, a execução, as regras e os gabaritos escolhem e mostram o agente. | **Passou** | Os 8 testes de [Testes da web da unidade 5B](#testes-da-web-da-unidade-5b). Cada um falha com as telas da base da unidade. |
| Uma demo no navegador executa o `definition_of_ready` numa Story, mostra os achados DOR-*, propõe a correção de um e a aprova. Depois, ela executa os dois gabaritos e mostra os dois relatórios. Por fim, cria uma regra nova para o Definition of Ready e a vê entrar só na avaliação dele. | **Passou** | Em 2026-11-27, com o roteiro de [Demo local da fase 5](#demo-local-da-fase-5). |

#### Demo local da fase 5

A demo rodou API, worker e web (Vite) em modo dev, com o avaliador e o proponente fake e `JIRA_ACCESS=snapshot`. A API ficou na porta 8000, e o Vite na porta 5173. O overlay de escrita ficou num diretório fora do repositório. O banco foi um Postgres criado só para a demo, `plataforma_demo_fase5`, e apagado no fim. Antes da demo, o banco recebeu `plataforma db upgrade`, `plataforma mandates load-yaml --author arquitetura` e `plataforma gabarito import` das duas sementes. O Chrome instalado, dirigido por playwright-core, fez estes passos:

1. `ana` executou o Definition of Ready em PSR-603. A escolha de agente ofereceu o Definition of Ready e o Arquiteto de Soluções. DOR-001 e DOR-002 deram "Não atende", e DOR-003 e DOR-004 deram "Atende".
2. `ana` pediu a correção de DOR-002. As diferenças da proposta tiveram 0 linhas removidas e 2 adicionadas.
3. `bia` aprovou a proposta, que chegou a "Aplicada no Jira". O overlay ganhou a descrição nova de PSR-603, e a avaliação de origem apontou para a proposta.
4. `arquitetura` executou os dois gabaritos. As duas passaram no gate, cada uma com 12 casos pontuados. A `solution_architect-smoke` teve 4,2% de reprovação indevida, e a `definition_of_ready-smoke` teve 4,2% de aprovação indevida.
5. `ana` criou pela web a DOR-005, "A descrição diz como a entrega será demonstrada". Ela marcou só o Definition of Ready, estruturou a regra e a enviou para revisão.
6. `bia` aprovou a DOR-005.
7. A lista de regras filtrada pelo Definition of Ready mostrou DOR-001 a DOR-005.
8. `bia` avaliou PSR-603 com os dois agentes. A avaliação do Definition of Ready usou DOR-001 a DOR-005, e DOR-002 deu "Atende", porque a correção do passo 3 já estava aplicada. A avaliação do Arquiteto de Soluções usou só ARQ-014 v3 e ARQ-021 v2, sem a DOR-005.
9. A lista de execuções mostrou o agente de cada execução.

O console do navegador não mostrou erro. No fim, as portas 8000 e 5173 ficaram livres, e o banco foi apagado.

A demo rodou no código de `8fb14fa`. Depois da demo, o commit `13a3dae` corrigiu a tela de importação Rovo, que a demo não usa. A demo não rodou de novo.

Os screenshots vão de `docs/evidencias/fase-5/01-dor-avaliacao-psr-603.png` a `docs/evidencias/fase-5/12-execucoes-com-agente.png`. A saída do roteiro está em `docs/evidencias/fase-5/demo-output.txt`. A linha `demo` de `.audit/fase-5b.tsv` registra o roteiro. Os scripts da demo ficaram fora do repositório, porque levam a senha de dev.

## Fase 5.5: agentes geradores

Estado: concluída, com pendências, na branch `fase-5_5/agentes-geradores`. A branch entrou no `main` pelo PR #3. O último commit de código do backend é `254c5ec`, e o da web é `c33744e`. O commit `ac714ea` só acrescenta as evidências da demo. No HEAD da unidade G4, o backend passa 1019 testes contra o Postgres de `TEST_DATABASE_URL`, e a web passa 111 testes em 13 arquivos. Para contar de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida e `npm test` em `web/`. Para listar os commits da fase, rode `git log --oneline 9936b5b^..324b2ea`. Os dois SHAs são os de `0cb2d98` e `ac714ea` no mapa da reescrita.

O gate de `docs/desenho/fase-5_5.md` passou inteiro, inclusive a prova no Confluence real da unidade G5. A aprovação por uma segunda pessoa não rodou no Confluence real, e os geradores por LLM nunca chamaram o modelo. As lacunas estão em [Pendências conhecidas](#pendências-conhecidas).

Objetivo: além de avaliar, a plataforma gera artefatos de arquitetura a partir de uma issue e das páginas do Confluence ligadas a ela. Os artefatos são seis tipos de diagrama, o ADR (registro de decisão de arquitetura) e o plano de desastre e recuperação (DR). Uma pessoa revisa e aprova. Depois, a plataforma publica a página no Confluence e comenta o link na issue do Jira. Nada chega ao Confluence sem aprovação.

Dependências: a fase 5. A fase partiu do commit `fe6996e`, com o registry de agentes, a factory com a tabela `FLOWS`, as regras por agente e as propostas com aprovação presa ao código do conteúdo. O usuário pediu a fase em 2026-11-27 e a priorizou antes da fase 6, como registra a linha `2026-11-27T19:08:30Z` do `decisions.tsv`.

### Como a publicação se protege

A proposta da fase 3 ganhou o campo `kind`, com os valores `field_update` e `page_publish`. A proposta de página tem o mesmo ciclo de vida, a mesma aprovação presa ao `payload_hash`, o mesmo prazo e a mesma varredura da proposta de campo. A publicação, em `src/plataforma/generation/publishing.py`, tem estas proteções:

- A plataforma acha a página do artefato pela propriedade de conteúdo `plataforma.artifact`, e não pelo título.
- A versão da página quando a proposta abre é a base. Se a página mudou desde então, a proposta termina `stale`, sem escrita.
- A escrita grava a página, depois os anexos e por último a propriedade `plataforma.payload_hash`. Na retomada, a página que já tem o código do conteúdo desta proposta não recebe nova escrita.
- O comentário na issue leva o marcador `plataforma:<artifact_id>:<nonce>`. O nonce é aleatório e fica gravado na proposta antes de o comentário sair. A proposta aplicada grava o id do comentário que a plataforma criou. Na republicação do artefato, a plataforma edita só esse comentário. Se ele não existe mais, ou se o worker morreu antes de gravar o id, a plataforma procura o comentário com o marcador completo. Se não acha, ela cria outro.
- A publicação sai com o token de quem aprovou. A aprovação exige `can_publish`, ou seja, os escopos `write:jira-work`, `write:confluence-file`, `read:page:confluence` e `write:page:confluence`. Sem eles, a aprovação recebe 409 `confluence_scope_missing`.

No modo local, com `JIRA_ACCESS=snapshot`, o `ConfluenceLocal` grava as páginas como arquivos em `var/confluence-local/`, com versão.

### Unidades da fase 5.5

| Unidade | Escopo | Depende de | Estado | Commits |
| --- | --- | --- | --- | --- |
| G1 | Backend, núcleo: o flow `generation` no registry e na factory. `Proposal.kind = page_publish`, com a migração `0007g1`. O cliente do Confluence e o `ConfluenceLocal`. O carregador de contexto, que lê os remote links e as URLs do Confluence no texto da issue. A publicação com reconciliação e o comentário no Jira. Os escopos e `can_publish`. O gerador fake genérico. | Fase 5 | Concluída | `fd1855f`, `267ce42`, `b5dd0c2`, `da6851d`, `a305f20`, `909ef73` e `7bef4ba`, com o merge `4c75384` |
| G2 | Backend puro: `DiagramModel` com validação, `to_mermaid`, `to_drawio` e o SVG pelo mermaid-cli. | Fase 5. Roda em paralelo com G1. | Concluída | `6ff35e2`, `426596c`, `d8b0200`, `f67d71b` e `bcea262`, com o merge `5ecd0d2` |
| G3 | Os três agentes: `architecture_diagrams`, `adr_writer` e `dr_planner`. `AdrDocument` e `DrPlan`. Os geradores fake e por LLM. As regras de exemplo e os gabaritos, com a migração `0008g3`. O ponta a ponta no modo local. Os escopos granulares de página entram no pedido do OAuth. | G1 e G2 | Concluída | `055c48d`, `71708bf`, `66c7fb3`, `e38a53d`, `3eac0ce`, `d1c0c00`, `da9c2a0` e `8ed7e51` |
| G4 | A web: pedir geração com as opções do agente e ver o contexto lido. Revisar e aprovar a publicação, com as diferenças, os diagramas e os achados. A tela do Jira mostra `can_publish` e oferece **Reconectar**. As listas mostram o tipo. A regra de agente gerador cita as seções do artefato dele, o que fecha uma pendência da G3. A demo. | G3 | Concluída | `b4bf0e5`, `4b8b656`, `f52d303`, `eef0761`, `254c5ec` e `c33744e`. O commit `ac714ea` só acrescenta as evidências da demo. |
| G5 | Prova no Confluence real do site de teste. | G3 e o usuário | Concluída, menos a aprovação por uma segunda pessoa | `133e318` registra a prova no `decisions.tsv`. A evidência está em `docs/evidencias/fase-5_5/confluence-real.md`. |

A base da fase, o commit `0cb2d98`, passava 710 testes no backend. No fim da unidade G1, o backend passava 786 testes. Depois do merge de G1 e G2, passava 904. No fim da G3, o backend passava 1009 testes, e a web passava 91 testes em 11 arquivos. Os logs de cada unidade estão em `.audit/fase-5_5-g1.tsv`, `.audit/fase-5_5-g2.tsv`, `.audit/fase-5_5-g3.tsv` e `.audit/fase-5_5-g4.tsv`.

A prova da G5 rodou antes da G4. A G4 partiu do commit `133e318`.

### Desvios do desenho na fase 5.5

A fase se afasta de `docs/desenho/fase-5_5.md` nestes pontos:

- `DrPlan` recusa a cópia com intervalo maior que o RPO. O texto do desenho diz "RPO ≤ intervalo de backup", o que recusaria o plano bem feito: com cópia a cada N minutos, a perda pode chegar a N. O commit é `e38a53d`, e o teste é `tests/test_generator_dr.py::test_a_backup_less_frequent_than_the_rpo_is_a_problem`.
- Uma filha da página-pai sem a propriedade `plataforma.artifact` e com o título exato conta como a página do artefato. A v2 não grava a propriedade na criação da página. Por isso, um worker que morre entre criar e marcar deixa uma página órfã. O commit é `da6851d`, e o teste é `tests/test_confluence_client.py::test_an_unmarked_page_with_the_exact_title_is_the_orphan_of_a_dead_worker`.
- O SVG entra na página só até 500 KB por figura, pelo limite `MAX_SVG_BYTES`, em `src/plataforma/generation/figures.py`. Acima disso, a página mostra o código Mermaid da figura. O `mmdc` usa uma fonte de sistema e uma semente fixa. Assim, o SVG não embute fonte em base64 e sai igual a cada render. O commit é `71708bf`, e o teste é `tests/test_diagram_svg.py::test_svg_uses_a_system_font_and_renders_the_same_every_time`.

### Gate de saída da fase 5.5

O gate de `docs/desenho/fase-5_5.md` passou inteiro. Os itens são os critérios de sucesso do desenho. Os gates de código foram medidos no HEAD da G4.

| Item | Resultado | Evidência |
| --- | --- | --- |
| `uv run pytest`, `uv run ruff check` e `uv run plataforma agents check` passam. Na web, `npm run check:api`, `npm run typecheck`, `npm run lint`, `npm test` e `npm run build` passam. | **Passou** | `uv run pytest`, com `TEST_DATABASE_URL` definida, deu `1019 passed`. `uv run ruff check` deu `All checks passed!`. `uv run plataforma agents check` deu os 5 agentes ok. Os cinco comandos da web saem com código 0, e `npm test` roda 111 testes em 13 arquivos. No build, o bundle principal tem 613 kB, e o Mermaid fica num chunk próprio de 672 kB, que só carrega na tela da proposta. |
| Cada validação de `DiagramModel`, `AdrDocument` e `DrPlan` recusa o caso inválido. | **Passou** | `tests/test_diagram_model.py`, `tests/test_generator_adr.py` e `tests/test_generator_dr.py` |
| O Mermaid e o draw.io contêm todos os elementos do modelo e são determinísticos. O XML do draw.io é válido. | **Passou** | `tests/test_diagram_mermaid.py` e `tests/test_diagram_drawio.py` |
| Nenhum artefato chega ao Confluence sem aprovação. | **Passou** | `tests/test_generation_oauth.py::test_nothing_reaches_confluence_or_the_issue_without_approval` |
| Um payload alterado depois da aprovação não publica. | **Passou** | `tests/test_publishing.py::test_payload_changed_after_approval_publishes_nothing` e `tests/test_generation_oauth.py::test_a_payload_changed_after_approval_publishes_nothing` |
| Uma página alterada no Confluence depois da proposta deixa a proposta `stale`, sem escrita. | **Passou** | `tests/test_publishing.py::test_a_page_edited_after_the_proposal_is_stale_and_nothing_is_written` |
| Um worker morto depois de publicar não publica de novo nem duplica o comentário no Jira. | **Passou** | `tests/test_publishing.py::test_worker_killed_after_publishing_resumes_without_a_second_page_or_comment` e `tests/test_generation_oauth.py::test_a_worker_killed_after_publishing_neither_republishes_nor_comments_twice` |
| A publicação usa o token de quem aprovou. | **Passou** | `tests/test_generation_oauth.py::test_the_page_and_the_comment_go_out_with_the_token_of_whoever_approved` |
| Uma página ligada que a pessoa não lê não entra no contexto. | **Passou** | `tests/test_generation_context.py::test_a_linked_page_the_person_cannot_read_stays_out_and_is_recorded` e `tests/test_generation_oauth.py::test_the_context_is_read_with_the_requester_token_and_skips_what_she_cannot_read` |
| Uma demo local no navegador gera os seis tipos de diagrama para uma issue, mostra o Mermaid desenhado e baixa o `.drawio`. Ela gera um ADR e um plano de DR. Depois, aprova e mostra a página publicada no Confluence local e o comentário na issue. | **Passou** | Em 2026-11-27, com o roteiro de [Demo local da fase 5.5](#demo-local-da-fase-55). |
| G5: o mesmo fluxo publica no Confluence do site de teste. | **Passou** | Em 2026-11-27, no site `jbravobr.atlassian.net`, com os três agentes. Veja `docs/evidencias/fase-5_5/confluence-real.md`. |

A prova no Confluence real cobriu estes critérios, com a evidência em `docs/evidencias/fase-5_5/confluence-real.md`:

| Item | Resultado | Evidência |
| --- | --- | --- |
| Os três agentes publicam depois da aprovação, com página, anexos, propriedades e comentário na issue. | **Verificado** | As páginas 360450, 655361 e 524292 nasceram sob a página 426096 do espaço `ARQ`, cada uma com `plataforma.artifact` e `plataforma.payload_hash`. A página de diagramas tem 18 anexos, e a do plano de DR tem 3. PSR-2 ganhou 3 comentários. |
| Republicar atualiza a mesma página e o mesmo comentário. | **Verificado** | A página do ADR foi à versão 2. A plataforma editou o mesmo comentário, e PSR-2 continuou com 3 comentários. |
| Uma página alterada no Confluence depois da proposta deixa a proposta `stale`, sem escrita. | **Verificado** | A página do ADR foi editada à mão e foi à versão 3 antes da aprovação da terceira proposta. A proposta terminou `stale`, e a edição manual ficou. |
| Um achado `fail` das regras não bloqueia a publicação. | **Verificado** | DIA-004, DRP-001 e DRP-003 deram `fail`, e as páginas foram publicadas. |
| A publicação usa o token de quem aprovou. | **Verificado em parte** | No Confluence real, só rodou o caso em que a solicitante aprova a própria proposta. |

Três pontos do objetivo da fase ficam **Não verificados**:

- A aprovação por uma segunda pessoa nunca rodou no Confluence real, porque o site de teste tem uma conta só. A publicação com o token de outra pessoa só rodou contra `httpx.MockTransport`.
- Os geradores por LLM dos três agentes nunca chamaram o modelo real. A demo e a prova real usaram o gerador fake.
- A página ligada que a pessoa não lê só ficou fora do contexto contra `httpx.MockTransport`. A prova real não registrou o contexto lido.

#### Demo local da fase 5.5

A demo rodou API, worker e web (Vite) em modo dev, com o avaliador e o gerador fake, `JIRA_ACCESS=snapshot` e o Confluence local. O banco foi um Postgres criado só para a demo e apagado no fim. Antes da demo, o banco recebeu `plataforma db upgrade` e `plataforma mandates load-yaml --author arquitetura`. A issue PSR-970 tinha uma página ligada no Confluence local, a 100001. O Chrome instalado, dirigido por playwright-core, fez estes passos:

1. `ana` pediu os seis tipos de diagrama para PSR-970. A execução mostrou o contexto lido: 1 página do Confluence usada e 0 ignoradas. A biblioteca `mermaid` só carregou na tela da proposta.
2. A proposta desenhou as seis figuras e listou os três anexos de cada uma: `.mmd`, `.drawio` e `.svg`. Os achados ficaram acima dos botões, com DIA-004 "Não atende" em primeiro.
3. `ana` baixou `PSR-970-c4_container.drawio`, com 8595 bytes e 19 `mxCell`.
4. `ana` gerou o ADR e o plano de DR. No plano, DRP-001 deu "Não atende".
5. `bia` aprovou as três propostas, que chegaram a "Publicada no Confluence".
6. O Confluence local ficou com três páginas na versão 1, com 3, 18 e 3 anexos. Cada página tem as propriedades `plataforma.artifact` e `plataforma.payload_hash`. PSR-970 ganhou 3 comentários, cada um com o link da página e o marcador do artefato.
7. A página ligada mudou, e `ana` gerou o ADR de novo. A proposta apontou para a página existente, na versão 1, e as diferenças mostraram 1 linha removida e 1 adicionada.
8. Um Mermaid com `<script>` e `onerror` nos rótulos, desenhado pelo mesmo código da tela, não executou no Chrome.

O console do navegador não mostrou erro, e o log do worker não teve linha de erro. No fim, as portas 8000 e 5173 ficaram livres, e o banco foi apagado.

A primeira rodada da demo mostrou o C4 nível 2 cortado no quadro. O commit `c33744e` fez o diagrama caber na coluna e acrescentou **Ver em tamanho real**. A rodada final usou os scripts como ficaram versionados.

Os screenshots vão de `docs/evidencias/fase-5_5/g4/telas/01-diagramas-execucao-contexto.png` a `docs/evidencias/fase-5_5/g4/telas/10-adr-de-novo-diff.png`. A saída do roteiro está em `docs/evidencias/fase-5_5/g4/demo-output.txt`, e o `.drawio` baixado está em `docs/evidencias/fase-5_5/g4/PSR-970-c4_container.drawio`. A linha `tarefa-7` de `.audit/fase-5_5-g4.tsv` registra o roteiro. Para rodar a demo de novo, defina `TEST_DATABASE_URL`, instale `playwright-core` em `docs/evidencias/fase-5_5/g4/` e rode `uv run python docs/evidencias/fase-5_5/g4/demo_g4.py <pasta de trabalho> <pasta de saída>` na raiz do repositório.

Antes da G4, a G3 rodou o ponta a ponta com processos reais e sem navegador. Os gates das três sementes passaram com o fake, as três propostas chegaram a `applied`, e o Confluence local recebeu 24 anexos. A saída está em `docs/evidencias/fase-5_5/g3/demo-local.log`.

## Fase 5.6: fluxos de agentes, habilidades e Construtor

Estado: concluída, com pendências, na branch `fase-5_6/workflows`. A branch entrou no `main` pelo PR #3. O desenho está em `docs/desenho/fase-5_6.md` desde o commit `bdfe1d8`. As pendências que seguem abertas estão em [Pendências conhecidas](#pendências-conhecidas).

Objetivo: as pessoas constroem, sem escrever código, fluxos que encadeiam agentes a partir de um input inicial e agentes compostos por habilidades aprovadas. Elas também pedem essas mudanças ao Construtor, que prepara a mudança e abre um Pull Request. Nada entra em produção sem revisão humana e merge.

Dependências: a fase 5.5. O usuário decidiu que as definições vivem no Git e entram por PR e que um fluxo é uma sequência de passos com condições, como registra a linha `2026-11-27T20:43:06Z` do `decisions.tsv`. A mesma linha deixa em aberto o remoto Git e a credencial.

### Unidades da fase 5.6

| Unidade | Escopo | Estado | Log |
| --- | --- | --- | --- |
| W1 | As habilidades, com registry e contratos, e o agente declarativo com `nodes` e `edges`. Os 5 agentes atuais são reescritos sem mudar o comportamento. | Concluída | `.audit/fase-5_6-w1.tsv` |
| W2 | Os fluxos de agentes: o TOML, `workflows check`, a execução com uma execução pai e execuções filhas, a pausa na proposta, e a web para disparar e acompanhar. | Concluída | `.audit/fase-5_6-w2.tsv` |
| W3 | O Construtor: conversa, geração de TOML, diferenças, aprovação, branch e PR. | Concluída. O PR #1, que o Construtor abriu, foi fechado sem merge em 2026-12-13. | `.audit/fase-5_6-w3.tsv` |
| W4 | A web do catálogo, com habilidades, agentes, fluxos e Construtor, e a demo. | Concluída sem o Construtor. A tela do Construtor, `web/src/pages/BuilderPage.tsx`, entrou com a W3. | `.audit/fase-5_6-w4.tsv` |

O gate de saída está em `docs/desenho/fase-5_6.md`.

## Fase 6: endurecimento

Estado: concluída, com pendências, na branch `fase-6/endurecimento-v2`. A branch entrou no `main` pelo PR #3, no merge commit `ed328db`. A fase tem as unidades 6A, 6B e 6C do desenho em `docs/desenho/fase-6.md`. O último commit de código é `175c563`. Nesse commit, o backend passa 1390 testes contra o Postgres de `TEST_DATABASE_URL`, e a web passa 158 testes. Para contar de novo, rode `uv run pytest` com `TEST_DATABASE_URL` definida e `npm test` em `web/`.

A fase foi retomada sobre a fase 5.6. A migração `0012`, do commit `8304305`, sobe depois da `0011w3`, e a 6C acrescenta a `0013`.

As evidências estão em `docs/evidencias/fase-6/carga.md` e `docs/evidencias/fase-6/seguranca.md`. Os logs de decisão são `.audit/fase-6a.tsv`, `.audit/fase-6b.tsv` e `.audit/fase-6c.tsv`.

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

O gate que vale é o de **Critérios de sucesso (gate)**, em `docs/desenho/fase-6.md`. A evidência de cada item está neste lugar:

- Os gates de código passam no commit `175c563`. `uv run pytest` dá 1390 passed. `uv run ruff check`, `uv run plataforma agents check` e `uv run plataforma workflows check` passam. Na web, o typecheck, o lint, o `check:api`, o vitest, com 158 passed, e o build passam.
- Os testes de retenção, auditoria, `/metrics`, orçamento, migrações, retry do 429, cache de `/mypermissions` e chave trocada entraram na unidade 6A, junto das issues adversariais do gabarito. As decisões da 6A estão em `.audit/fase-6a.tsv`.
- A revisão de segurança termina sem HIGH aberto. Os 4 MEDIUM estão corrigidos. O relatório está em `docs/evidencias/fase-6/seguranca.md`.
- O teste de carga atingiu a meta de 200 execuções, zero erro e zero duplicado. Os números estão em `docs/evidencias/fase-6/carga.md`.

Dois itens dependem da fase 1B, descartada em 2026-12-13:

- Os valores do orçamento e dos preços são provisórios, com `[budget] provisional = true`.
- As issues adversariais do gabarito ainda não foram medidas com o modelo real.

## Fase 6D: pendências menores

Estado: concluída. A 6D entrou no `main` em 2026-11-28, pelo PR #4, no merge commit `bad8ff9`. A branch `fase-6d/pendencias` partiu do `main` em `ed328db`. No commit `18ad20d`, o backend passa os 1443 testes que `uv run pytest` coleta, contra o Postgres de `TEST_DATABASE_URL`, como registra a linha `2026-11-28T12:41:52Z` do `decisions.tsv`. A web passa 178 testes em 17 arquivos, e `npm audit` em `web/` dá 0 vulnerabilidades. Para listar os commits, rode `git log --oneline ed328db..bad8ff9^2`.

Objetivo: fechar pendências pequenas das fases 5.5, 5.6 e 6 sem pedir escopo OAuth novo.

Os logs de decisão são `.audit/fase-6d-telas.tsv`, `.audit/diagramas-pendencias.tsv` e `.audit/builder-retry.tsv`, além das linhas `fase-6d` do `decisions.tsv`.

### O que a 6D fechou

| Item | O que mudou | Evidência |
| --- | --- | --- |
| Aviso da proposta no fluxo | O aviso da proposta só aparece com o fluxo em `waiting`. O fluxo terminado não mostra mais o aviso. | `40d7b6f` |
| Passo pulado na linha do tempo | A linha do tempo diz "Passo pulado" para o passo que a condição pulou, e não "Etapa concluída". | `d74f3e5` |
| Motivo do passo pulado | O motivo sai em frase, e não na sintaxe do `when`. Um `when` fora da gramática de `src/plataforma/workflows/definition.py` continua cru. | `5db340c` |
| Fluxo em espera | A tela consulta o fluxo em `waiting` a cada 15 s. A execução de proposta e a de geração em `waiting` continuam sem consultar. | `a76a5b9` |
| Linha do tempo de uma espera para outra | A linha do tempo anda quando o fluxo passa de uma espera para outra entre duas consultas. A chave dos eventos inclui `attempts`. | `4af1af6` |
| Avaliação expirada | A tela da avaliação apagada pela retenção lista as propostas na seção **Propostas pedidas**. | `db0343b` |
| Fixtures YAML com CRLF | A regra `tests/fixtures/**/*.yaml text eol=lf`, no `.gitattributes`, faz o Git gravar esses arquivos com LF em qualquer checkout. Com CRLF, o teste de importar prompts Rovo, em `web/src/test/regras.test.tsx`, falhava no Windows. | `4c10b38` |
| Fonte embutida no SVG | Só medição, sem mudar código. Os SVG dos seis tipos de diagrama têm de 33847 a 151760 bytes, sem `@font-face`, sem `base64` e sem `data:`. | `e604d8e` e `docs/evidencias/fase-5_5/diagramas/svg-render.txt` |
| Anexos antigos na página de diagramas | A proposta lista em `payload.orphan_attachments` os anexos antigos que ficam na página, e a tela mostra a lista. A plataforma continua sem apagar anexo e sem pedir escopo novo. | `69d5d31`, `f8069fb`, `f04dd5d` e `aa0b2cb` |
| Tamanho do corpo | A API recusa com 413 `payload_too_large` o corpo acima do teto, antes do roteamento. O teto padrão é 1 MiB, e `PLATAFORMA_MAX_BODY_BYTES` o muda. `POST /api/v1/mandates/import` tem o teto próprio `IMPORT_MAX_BYTES`, de cerca de 18,6 MB. | `68d5d15` e `src/plataforma/api/body_limit.py` |
| Imagem e Actions por tag | `infra/docker-compose.yml` fixa a imagem do LiteLLM pelo digest. Os 4 `uses:` de `.github/workflows/ci.yml` fixam as Actions pelo SHA, com a versão num comentário. | `e62417e` |
| `npm audit` da web | O vitest foi de 3.2.7 para 5.1.0, e `npm audit` em `web/` dá 0 vulnerabilidades. O commit `fa7cd66` subiu para 5.1.2, e o `6f53dac` desceu para 5.1.0, porque a 5.1.2 tinha 3 dias. | `fa7cd66` e `6f53dac` |
| Erro passageiro do GitHub no Construtor | Na abertura do PR ou da issue, um erro de rede, um 502, 503 ou 504, ou um limite de taxa faz o Construtor esperar e tentar o pedido de novo. Cada tentativa relê a branch, o PR e a issue antes de criar, e por isso não duplica. `[builder.retry]`, em `config/platform.toml`, define `attempts`, `first_wait_seconds` e `max_wait_seconds`. Uma branch base que responde 404 deixa o pedido `failed` com `github_error`, e não `stale`. | `ed4b346`, `cd9962d` e `17df1ff` |

As pendências que a 6D deixou abertas estão em [Pendências conhecidas](#pendências-conhecidas).

## Fase 7: itens por demanda

Estado: planejada, sem ordem entre os itens.

Objetivo: atender pedidos concretos que as fases anteriores não cobrem.

Dependências: um pedido concreto. Nenhum item entra antes de alguém pedir.

### Itens da fase 7

A fase reúne estes itens:

- Busca vetorial na seleção de regras. Hoje a seleção usa só filtro estruturado.
- Preferências pessoais.
- Um backend de tracing de LLM.

Os perfis de modelo saíram desta lista e entraram na fase 8. A revisão da unidade 8.0M os retirou do desenho: o agente continua com o `alias` e o `effort`, como na seção `[model]` dos TOML de `agents/`. A linha `2026-12-10T02:55:40Z` da fase `fase-8-provedores-painel` sobre o `alias` e o `effort` registra a retirada. O Construtor de agentes até o PR e o catálogo de habilidades na UI saíram desta lista e entraram na fase 5.6, como registra a linha `2026-11-27T20:43:06Z` do `decisions.tsv`.

### Gate de saída da fase 7

- Cada item ganha desenho e gate próprios quando entra.

## Fase 8: autoria pelo usuário e nova interface

Estado: em andamento. O desenho foi aprovado em 2026-12-09, e a unidade 8.0M entrou nele no mesmo dia. As unidades 8.0 e 8.0M e o redesenho da web estão no `main`. As unidades 8.1, 8.2 e 8A a 8H não têm entrega fechada. O redesenho da web adiantou parte da 8F (a navegação por áreas, o Início e o trilho dos passos), e ainda faltam, entre outros, o progresso da execução por SSE, o menu **Configurações > Modelo**, a CSP e a faixa **modelo fake**.

A 8.0 mediu a linha de base e entrou no `main` pelo PR #6, com o `llm check` pendente, porque não há gateway nem chave de API. A 8.0M entrou pelo PR #7, rebaseada no `main` depois do merge da 8.0. Ela fechou a pendência: em 2026-12-12, o `llm check` ficou verde pelo Claude Code em modo headless, no host e num contêiner do Podman. O `executar_agente`, o servidor MCP do passo e os testes dele existem, e o `executar_agente` rodou com o modelo real em 2026-12-12. Em 2026-12-13, ele rodou também pela ponte a partir de um contêiner do Podman, sem o worker. O worker no compose fica para o gate da 8B.

Depois da 8.0M, em 2026-12-13, estes PRs entraram no `main`:

- #8 a #11: o redesenho da web. O #8 corrige o layout e põe a interface em português. O #9 agrupa a navegação por áreas e traz o Início e o trilho dos passos. O #10 traz a identidade visual. O #11 traz as correções da revisão do design. O dono do projeto aprovou o tema visual antes do merge.
- #12: a correção de um defeito de durabilidade. Quando o worker morria no meio de um passo de fluxo, a linha do tempo podia perder o evento de um nó. Agora o worker grava o evento de cada nó antes de o nó seguinte começar.
- #13 e #15: o vocabulário da interface no README, no desenho, no manual, na própria interface e nas capturas do manual.
- #14: o registro do fim anormal do `claude`, descrito em [O fim anormal do `claude` fica registrado](desenho/fase-8.md#o-fim-anormal-do-claude-fica-registrado).

Objetivo: o arquiteto de soluções cria agentes, habilidades, fontes e fluxos por controles na web, sem Python, sem TOML e sem PR, e roda um pedido que passa pelos agentes na ordem que ele montou. A interface é refeita. A versão é standalone: um usuário só, instalado na máquina dele por compose.

Dependências: um provedor de modelo que responda ao `llm check` com o modelo real, porque o modelo real só usou ferramentas de teste da plataforma. Pelo headless, ele já avaliou 1 card. Ele também devolveu o objeto de cada schema de consumidor, mas com um pedido fictício, e usou duas ferramentas de teste no `executar_agente` (`docs/evidencias/fase-8/provedores.md`). O provedor é um gateway no estilo do LiteLLM ou o Claude Code em modo headless. A 8.0M entrega os dois.

### Unidades da fase 8

O desenho em `docs/desenho/fase-8.md` define as unidades 8.0, 8.0M, 8.1, 8.2 e 8A a 8H, cada uma com entrega, gate e branch própria `fase-8/<unidade>`.

A 8.0M, Provedores de modelo, põe toda chamada ao modelo atrás da interface `ProvedorDeModelo`. A interface tem duas implementações: o gateway e o Claude Code em modo headless. O headless usa o login do Claude Code do host e tem dois transportes. No transporte `local`, a API e o worker rodam no host e executam o `claude` direto. No transporte `ponte`, a plataforma roda em contêiner e chama a ponte, um script Python no host que executa o `claude` e responde por SSE. A 8.0M vem depois da 8.0 e antes da 8B, que depende dela. Ela pode rodar em paralelo com a 8.2 e a 8A.

### Gate de saída da fase 8

O gate está na seção "Critérios de sucesso" do desenho. Ele inclui o teste com 3 a 5 arquitetos reais, uma execução real de 4 passos mais o consolidador, as metas de desempenho, a instalação a partir do repositório e o gabarito de injeção em cadeia.

## Antes de subir o ambiente real

Faça estes passos antes de subir a API e o worker deste HEAD num ambiente real:

1. Rode `uv run plataforma db upgrade`. O banco precisa chegar à migração `0015`, em `src/plataforma/migrations/versions/0015_custo_informado_pelo_provedor.py`.
2. Se o teto de 1 MiB para o corpo das requisições não servir, defina `PLATAFORMA_MAX_BODY_BYTES` com o teto em bytes. A variável é opcional e está em `.env.example`.

## Pendências conhecidas

Estes itens ficaram sem verificação ou sem correção:

| Item | O que ficou de fora | Motivo | Fecha em |
| --- | --- | --- | --- |
| LLM real | Resolvido em parte em 2026-12-12. Uma avaliação real do card `PSR-501` e uma chamada real por schema de consumidor (11) rodaram pelo headless `local` (`docs/evidencias/fase-8/provedores.md`). O schema do proponente e os dos geradores rodaram com um pedido fictício, e por isso nenhuma proposta e nenhuma geração rodou como fluxo com o modelo real. O `LlmProposer`, os geradores por LLM dos três agentes geradores, o reparo de JSON, a recusa e o `output_config` só rodaram com fakes. O papel (`role`) de `agents/definition_of_ready.toml` nunca chegou ao modelo. A prova no Confluence real usou o gerador fake. | Não há `ANTHROPIC_API_KEY`. | Fase 1B, descartada em 2026-12-13. Em 2026-12-09, a pendência passou para a unidade 8.0M da fase 8, que fecha pelo provedor headless, com o modelo real, a parte das avaliações, das propostas e das gerações. As partes `responder_json` e `executar_agente` do gate da 8.0M rodaram em 2026-12-12. Elas cobriram a avaliação de 1 card, os schemas e um passo com duas ferramentas de teste. Continuam pendentes o fluxo de proposta e o de geração com o modelo real, os itens de "O que ficou fora" da página de evidência (o reparo e a recusa, os gateways `openai` e `anthropic`, a qualidade do conteúdo e a captura do pedido), o `output_config` (só existe no gateway de formato `anthropic`) e a prova no Confluence real com gerador real. Os gateways saíram do escopo em 2026-12-13. O `executar_agente` pela ponte a partir de um contêiner rodou em 2026-12-13, sem o worker (`docs/evidencias/fase-8/ponte-conteiner/`), e o worker no compose fica para o gate da 8B. A página de evidência é de 2026-12-12 e ainda lista esse item como pendente. O headless usa o login do Claude Code do host e não precisa de `ANTHROPIC_API_KEY`. |
| Jira real | Resolvido em parte em 2026-11-27, no site de teste `jbravobr.atlassian.net`. `ApiTokenAccess`, `plataforma jira-fields scan` e `plataforma jira-fields check` rodaram contra o Jira real, e a resposta do createmeta foi lida por `fields_of_type`. Os 36 campos lidos de 12 issues batem com os snapshots do gabarito. Falta rodar o `check` no Jira da organização. | O site de teste não é o Jira da organização. A prova está em `docs/evidencias/atlassian-real/README.md`. | Primeiro acesso ao Jira da organização |
| Escrita no Jira Cloud real | Resolvido em parte em 2026-11-27. As suposições de `tests/atlassian.py` valem no site de teste: o formato do editmeta, o ADF em `description` e nos textarea, o ADF idêntico entre leituras com e sem escrita no meio, e as respostas 204, 400 e 404 do PUT. Uma proposta chegou a `applied` e outra a `stale`. Faltam o 403 do PUT e a aprovação por uma segunda pessoa, porque o site tem uma conta só. | Testar o 403 e a segunda pessoa precisa de outro usuário no site, sem permissão de edição para o 403. A prova está em `docs/evidencias/atlassian-real/README.md`. | Segundo usuário no site de teste |
| Compose | `infra/docker-compose.yml` nunca subiu. | A máquina não tem Docker, e o `wslc` não suporta compose. | Fase 1B, descartada em 2026-12-13 |
| Imagem do LiteLLM | Resolvido em parte em 2026-11-28. `infra/docker-compose.yml` fixa `ghcr.io/berriai/litellm:main-stable` pelo digest, e `.github/workflows/ci.yml` fixa as Actions pelo SHA. Falta testar a versão do digest. | O LiteLLM nunca subiu. O commit `e62417e` fixou o digest e os SHAs. | Fase 1B, descartada em 2026-12-13 |
| `postgres:17` da CI por tag | O serviço de Postgres de `.github/workflows/ci.yml` usa `postgres:17`, uma tag que muda a cada versão menor. | O commit `e62417e` fixou só a imagem do LiteLLM e as Actions. | Sem fase definida |
| Acento no stderr | Resolvido em 2026-11-28. A CLI reconfigura `sys.stderr` para UTF-8, junto do `sys.stdout`. | Antes, `src/plataforma/cli/__init__.py` reconfigurava só `sys.stdout`, e os erros saem por `sys.stderr`, em `src/plataforma/cli/common.py`. O commit `d37a00c` corrigiu. | Unidade 6A |
| Rótulo de versão antiga de regra | Resolvido em 2026-11-27. Um rótulo agora só conta para a versão da regra que ele rotulou. Quando todos os rótulos vigentes de um caso são de outra versão, o caso vira a pendência "rotular de novo", com consenso `stale`, e fica fora da métrica. O teste é `tests/test_gabarito_metrics.py::test_label_for_an_old_version_is_not_expected_for_the_new_one`. | Antes, `case_results`, em `src/plataforma/gabarito/metrics.py`, filtrava os rótulos só por `mandate_id` e ignorava `mandate_version`. O commit `f6cb21c` corrigiu a métrica e a tela do caso. O commit `f7bd5a5` corrigiu a concordância entre autores. | Unidade 4A |
| OIDC real | A autenticação OIDC nunca validou um token de um provedor real. Os testes assinam JWT próprios, e a demo usou o modo dev. | Não há provedor de identidade configurado. | Primeiro ambiente com provedor de identidade |
| Atlassian real | Resolvido em parte em 2026-11-27. O connect, o callback, a gravação dos escopos e o refresh com rotação rodaram contra a Atlassian real, com uma conta só. Os escopos gravados foram `offline_access`, `read:jira-work` e `write:jira-work`. O estado `needs_reconnect` não rodou, porque a Atlassian não recusou nenhum refresh. | Provocar a recusa exige revogar o app na conta, e ninguém fez isso. | Revogação manual do app, sem fase definida |
| `account_id` nulo | A conexão grava `account_id` nulo, e a tela do Jira mostra `—`. | O `account_id` vem de `/me`, que exige o escopo `read:me`. Esse escopo fica fora dos escopos fixos, `read:jira-work` e `offline_access`. | Decisão de pedir `read:me`, sem fase definida |
| 429 sem retry | Resolvido em 2026-11-28. Uma leitura recusada com 429 repete depois da espera que o `Retry-After` pede, com teto de 30 s por espera e até 3 tentativas. Sem `Retry-After` em segundos, ela não repete. A escrita, por PUT ou POST, não repete, porque a releitura do campo já decide. | Antes, um 429 numa leitura virava `JiraError`, e a execução falhava sem nova tentativa e sem espera. O commit `2601861` corrigiu. | Unidade 6A |
| Troca de `PLATAFORMA_SECRET_KEY` | Resolvido em 2026-11-28. Uma falha ao decifrar o refresh token marca a conexão como `needs_reconnect`, e a execução falha com `jira_reconnect_required`. | Antes, `ConnectionKeys.decrypt`, em `src/plataforma/jira/oauth.py`, levantava `ConfigError`. A conexão seguia `connected`, e cada execução da pessoa falhava com `config_error`, sem o aviso de reconectar. O commit `257bdef` corrigiu. | Unidade 6A |
| Paginação com **Carregar mais** | As listas de execuções, em `web/src/pages/RunsPage.tsx`, e de casos do gabarito, em `web/src/pages/SuitePage.tsx`, paginam por cursor com o botão **Carregar mais**. Só os testes com MSW cobrem a segunda página. | A demo não teve itens bastantes para passar da primeira página. | Teste contra a API real com mais de uma página |
| `/mypermissions` a cada leitura da proposta | Resolvido em 2026-11-28. `OAuthGate`, em `src/plataforma/runtime.py`, guarda o "sim" do `/mypermissions` por 60 s por pessoa e issue, no processo da API. O acerto só vale enquanto a conexão da pessoa segue `connected`, e o "não" sempre pergunta de novo. | Antes, cada `GET /proposals/{id}` chamava o `/mypermissions` no Jira, e a tela da proposta repete esse GET enquanto a escrita não termina. O commit `ef0f4e1` pôs o cache. O commit `6905092` corrigiu o achado MEDIUM da revisão: o "sim" guardado valia até depois de a pessoa desconectar. | Unidade 6A |
| Modo de acesso fora de `GET /jira/connection` | A resposta de `GET /jira/connection` não diz se o acesso ao Jira é `snapshot` ou `oauth`. A web esconde **Aprovar** só quando a conexão existe e `can_write` é false. | No modo snapshot, o status da conexão é `not_connected`, mas a aprovação funciona. Sem o modo na resposta, a web não distingue os dois casos. A unidade 3C não mudou o backend. | Sem fase definida |
| Janela de uma proposta por achado | A regra de uma proposta em andamento por achado olha a situação da execução. Entre o fim da execução e a varredura seguinte do worker, a proposta antiga pode seguir `pending` ou `approved`, e um pedido novo para o mesmo achado já é aceito. A proposta antiga não pode mais ser escrita, e a varredura a leva a `failed` com `run_ended`. | Comportamento conhecido. A janela dura até a varredura seguinte, que roda no intervalo de poll do worker. | Sem fase definida |
| `jira-fields check` com ID fixado | O `check` confere só se o ID fixado existe no Jira. Ele não confere o nome nem o tipo do campo. O exemplo antigo fixava o Epic em `customfield_10042`, que no site de teste é **Status pages**, um array do Service Management, e o `check` passava. | `_resolve_ref`, em `src/plataforma/jira/fields.py`, compara só o ID. O commit `096e01b` corrigiu a config, mas não a checagem. | Sem fase definida |
| Tipos da web desatualizados | Resolvido em 2026-11-27. `web/src/api/schema.d.ts` está em dia com `web/openapi.json`, e `npm run check:api` passa. Os 18 erros de tipo foram corrigidos. As telas leem `body` do registro da versão, e o vocabulário ganhou a situação `discarded`. | Antes, `web/openapi.json` foi reexportado na unidade 4A, mas `web/src/api/schema.d.ts` não, porque a unidade 4A não mudava `web/`. O teste "estão em dia com openapi.json", em `web/src/api/schema.test.ts`, falhava desde o commit `f6cb21c`. Os tipos regerados davam 18 erros, porque `GET /mandates` passou a devolver o registro da versão. O commit `188a57c` regerou os tipos com `npm run gen:api` e corrigiu os erros. | Unidade 4B |
| Edição de rascunho sem evento | Resolvido em 2026-11-28. Cada PATCH de um rascunho grava o evento `edited` em `mandate_events`, com quem editou, na mesma transação. A aba **Histórico** mostra o evento como "Rascunho editado". | Antes, `mandate_events` gravava só as mudanças de situação, como pedia o desenho da fase 4. O commit `6adf956` corrigiu a API e a aba. O commit `4ee005c` fez a API falsa dos testes da web gravar o evento. | Unidades 6A e 6B |
| Aposentar com rascunho aberto | A tela não oferece aposentar a versão aprovada enquanto há um rascunho aberto depois dela. Só a API faz essa transição. | A aba **Conteúdo** age só sobre a última versão. | Sem fase definida |
| Detalhe do 409 `incomplete_mandate` em inglês | Resolvido em 2026-11-28. O detalhe traz uma mensagem em português por campo que falta ou veio vazio, com os nomes que a tela da regra usa. Um campo fora da lista sai como `<campo>: valor inválido`. | Antes, `complete`, em `src/plataforma/mandates/rules.py`, montava o detalhe com as mensagens de erro do Pydantic, em inglês. O commit `4cf0f49` corrigiu. | Unidade 6A |
| Busca de regras sem espera | Resolvido em 2026-11-28. A busca espera a pessoa parar de digitar por 300 ms e só então consulta a API, com o texto final. | Antes, `useMandateList`, em `web/src/api/queries.ts`, pedia a lista a cada mudança do texto da busca. O commit `9057fcc` corrigiu. | Unidade 6B |
| CI no GitHub | Resolvido em 2026-11-28. A primeira execução de `.github/workflows/ci.yml` no GitHub, a execução 46136906219 sobre `ed328db`, passou nos jobs `backend` e `web`. | Antes, o repositório não tinha remoto. O remoto `jbravobr/plataforma-de-agentes` existe desde a reescrita do histórico. | Merge da fase 6 no `main` |
| Regras e gabarito do Definition of Ready | As regras DOR-001 a DOR-004 são de exemplo, escritas à mão, e levam `example: true`. O gabarito `definition_of_ready-smoke` também foi escrito à mão: são 12 casos com rótulos do autor `seed`. O time ainda não validou as regras nem os rótulos. | O desenho da fase 5 criou as regras e a semente para provar o encanamento do segundo agente. O cabeçalho de `eval/seed/definition_of_ready.yaml` diz que a semente não mede qualidade real. | Validação pelo time, sem fase definida |
| Campo `example` fora da web | A lista de regras e a aba **Conteúdo** não mostram o campo `example`. As regras de exemplo, ARQ-014, ARQ-021 e DOR-001 a DOR-004, aparecem como as outras. O campo só aparece nas diferenças da aba **Versões**, quando muda entre duas versões. | As telas de regras da unidade 4B não mostram o campo, e a unidade 5B não mudou isso. | Sem fase definida |
| Stories do Definition of Ready no Jira de teste | Os snapshots PSR-601 a PSR-612 não viraram issues no site `jbravobr.atlassian.net`. A demo da fase 5 usou snapshot. | O desenho da fase 5 só pede as issues se o ambiente OAuth estiver disponível. | Sem fase definida |
| Publicação no Confluence real | Resolvido em parte em 2026-11-27, no site de teste. Os três agentes geradores publicaram com o OAuth real, a republicação levou a página à versão 2, e a página editada à mão deu `stale`. Faltam a aprovação por uma segunda pessoa e a página ligada que a pessoa não lê, no contexto real. Das suposições da Atlassian falsa que a G1 marcou INCONCLUSIVO, oito continuam sem prova, e uma ficou provada em parte. | O site de teste tem uma conta só. A prova e a tabela das suposições estão em `docs/evidencias/fase-5_5/confluence-real.md`. | Segundo usuário no site de teste |
| SVG pelo mermaid-cli no worker | Resolvido em parte em 2026-11-28. Fora de `PLATAFORMA_ENV=local`, `render_svg`, em `src/plataforma/diagrams/svg.py`, usa só o `mmdc` instalado, e o `npx` roda só no local. O mermaid-cli não recebe segredo do ambiente, e o Chrome sobe sem rede. Continua a dependência do Chrome. No Windows, o timeout mata o `npx.cmd`, mas pode deixar vivo o Chrome filho. | O commit `6ecf600` corrigiu o achado M-d de `docs/evidencias/fase-6/seguranca.md`. O resto só foi medido na máquina de desenvolvimento, e o worker de produção não foi testado. A linha da pendência está em `.audit/fase-5_5-g2.tsv`. | Sem fase definida |
| C4 nível 2 no Mermaid | O C4 do Mermaid arruma as formas em linhas pela ordem de declaração e cruza relações no nível 2. O draw.io do mesmo modelo sai sem cruzar nós. | Limitação do renderizador C4 do mermaid 12.4.0. O código gerado renderiza sem erro. Compare `docs/evidencias/fase-5_5/diagramas/c4_container.svg` com `docs/evidencias/fase-5_5/diagramas/drawio-viewer/c4_container.png`. | Sem fase definida |
| Rótulos de aresta no draw.io | No draw.io, um rótulo de aresta pode ficar sobre um nó ou sobre outra aresta. | Defeito visual pequeno, aceito na G2. A linha `2026-11-27T19:51:03Z` do `decisions.tsv` registra a pendência. | Sem fase definida |
| Anexos antigos na página de diagramas | Resolvido em parte em 2026-11-28. A plataforma continua sem apagar anexo. Republicar a página com menos tipos deixa na página os anexos dos tipos antigos, e o corpo novo não os cita. A proposta agora lista esses anexos em `payload.orphan_attachments`, e a tela da proposta mostra a lista na seção **Anexos antigos que ficam na página**. A lista só tem anexos que a plataforma subiu. O grafo lê a propriedade `plataforma.payload_hash` da página e busca no banco o payload publicado com esse código do conteúdo, por `Proposals.published_page`, em `src/plataforma/proposals/repository.py`. A lista junta os anexos desse payload e os órfãos que ele já listava, menos os anexos que a versão nova sobe. Um anexo que uma pessoa subiu à mão nunca entra na lista. | A publicação só cria ou versiona anexo, em `_write`, de `src/plataforma/generation/publishing.py`. Apagar pede `DELETE /wiki/api/v2/attachments/{id}`, com o escopo granular `delete:attachment:confluence`, que está como Current na [spec oficial da API v2 do Confluence](https://dac-static.atlassian.com/cloud/confluence/openapi-v2.v3.json). Sem `purge`, o anexo vai para a lixeira. Com `purge=true` sobre um anexo já na lixeira, o anexo sai de vez. O DELETE pede o id do anexo. Listar os anexos pela v2, em `GET /wiki/api/v2/pages/{id}/attachments`, pede outro escopo novo, `read:attachment:confluence`. A resposta do PUT v1 em `/wiki/rest/api/content/{id}/child/attachment`, que a plataforma já usa, traz os anexos em `results`, cada um com `id`. Se a plataforma gravar esse id na subida, ela não precisa do escopo de leitura. Cada escopo novo entra em `PUBLISH_SCOPES`, em `src/plataforma/jira/oauth.py`, e obriga cada pessoa a reconectar. O commit `69d5d31` trouxe o teste `tests/test_generators_local.py::test_a_version_with_fewer_kinds_lists_the_old_attachments_it_leaves_and_deletes_none`, e o commit `f8069fb` trouxe a correção. A linha da pendência está em `.audit/fase-5_5-g3.tsv`. | Decisão de pedir `delete:attachment:confluence`, sem fase definida |
| Versões do Mermaid | A web usa `mermaid` 12.3.0. O `mmdc` 12.2.0, que gera o SVG da página, resolve `mermaid` 12.4.0. O desenho na tela da proposta pode sair diferente do SVG da página. | A 12.4.0 saiu no npm no mesmo dia da G4, e a web fixou a 12.3.0 para não pôr no bundle uma versão de horas. A página não muda, porque o SVG vem sempre do `mmdc`. | Sem fase definida |
| `npm audit` da web | Resolvido em 2026-11-28. A web usa o vitest 5.1.0, e `npm audit` em `web/` dá 0 vulnerabilidades. | Antes, `npm audit` apontava 2 vulnerabilidades críticas e 1 moderada em dependências de desenvolvimento do vitest 3: `tinypool` e `@vitest/mocker`. Os commits `fa7cd66` e `6f53dac` trocaram o vitest. | Fase 6D |
| Bundle principal da web | O bundle principal tem 613 kB e passa do limite de aviso de 500 kB do Vite. Com a primeira tarefa da G4, ainda sem o Mermaid, ele já tinha 601,84 kB e o aviso já aparecia; a base `133e318` não foi medida. O Mermaid fica num chunk próprio de 672 kB, que só carrega na tela da proposta. | A G4 separou o Mermaid num chunk próprio, mas não dividiu o bundle principal. | Sem fase definida |
| Migração da fase 6 | Resolvido em 2026-11-28. A fase 6 foi retomada sobre a fase 5.6 com a migração `0012`, que sobe depois da `0011w3`. A 6C acrescenta a `0013`. | Antes, a fase 6 tinha parado com a migração `0007` escrita sobre a `0006`, e a fase 5.5 criou as próprias migrações sobre a `0006`. O commit `8304305` trouxe a migração da fase 6 como `0012`. | Unidade 6A |
| Comentário com a marca de outro autor | Resolvido em 2026-11-28. A proposta grava o id do comentário que a plataforma criou, e a republicação edita só esse comentário. O marcador leva um nonce aleatório, e quem comenta na issue não consegue plantar o marcador antes da publicação. O comentário com o marcador antigo, de antes da migração `0014`, nunca é editado, e a primeira republicação cria um comentário novo. | Os commits `b85d289` e `86c14b5` corrigiram o achado L3 de `docs/evidencias/fase-6/seguranca.md`, sem escopo OAuth novo. A migração `0014` cria `proposals.comment_nonce` e `proposals.comment_id`. A branch `fase-6c/w1-comentario-autor`, que pedia o escopo `read:jira-user`, ficou fora da `fase-6/endurecimento-v2`. | Unidade 6C |
| Resíduo do L3 | A primeira republicação de um artefato publicado antes da migração `0014` cria um comentário novo, e o comentário antigo fica na issue. A republicação aprovada por outra pessoa edita o comentário que a primeira publicação criou. Sem a permissão do Jira para editar comentário alheio, o PUT leva 403, e a proposta termina em `jira_forbidden`. A página fica publicada. | Saber o autor do comentário pede o escopo `read:jira-user`, e a correção do L3 não pediu escopo novo. Os dois resíduos estão em `docs/evidencias/fase-6/seguranca.md`. | Sem fase definida |
| `pass` sem evidência | `check_evidence`, em `src/plataforma/evaluation/rules.py`, aceita um achado `pass` sem evidência. | Mudar a regra afeta os gates do gabarito, e a medição real com o modelo é da fase 1B. | Fase 1B, descartada em 2026-12-13 |
| Resíduos das correções da 6C | A escrita no worker não confere o site do Jira de novo. O sinal de menor homóglifo, U+FF1C e U+FE64, passa cru no bloco de dados do prompt. O bloqueio de rede do mermaid-cli não foi testado com IPv6. | A revisão de segurança da 6C deixou os três de fora. A lista inteira dos resíduos está em `docs/evidencias/fase-6/seguranca.md`. | Sem fase definida |
| Pendências abertas da 6A e da 6B | O uso da revisão das regras sobre o artefato do gerador não entra no orçamento. Uma execução que falha não grava uso, exceto o gabarito parado pelo teto. Um alias sem preço em `[prices]` custa zero, com aviso no log. O teste do 429 da API confere um valor em dólar na mensagem, e não o gasto e o limite em separado. Com o avaliador LLM e os valores provisórios, uma rajada de 200 pedidos de `solution_architect` receberia 429 a partir do 41º pendente. | As linhas `open` de `.audit/fase-6a.tsv` e de `.audit/fase-6b.tsv` registram cada item com o motivo. A maioria depende da medição da 1B ou ficou fora do pedido das unidades. | Fase 1B, descartada em 2026-12-13, para o orçamento e a carga com LLM. Sem fase definida, para o resto |
| Carga com o fluxo `issue_completa` | O teste de carga da 6B rodou 200 execuções `agent_run` do agente `solution_architect`. Nenhuma rodada usou o fluxo `issue_completa`. | A rodada pede um critério de duplicado por `node_finished` e a aprovação de 3 propostas por execução. Ela era opcional na 6B. Os motivos estão na seção **O que ficou fora** de `docs/evidencias/fase-6/carga.md`. | Sem fase definida |
| Conversa do Construtor na requisição HTTP | A conversa com o Construtor chama o modelo dentro da requisição HTTP, em `_answer`, de `src/plataforma/builder/service.py`. O assistente LLM do Construtor só falou com o cliente falso dos testes. | Sem `ANTHROPIC_API_KEY`, a W3 usou o fake. Com o modelo real, a requisição pode levar dezenas de segundos. | Fase 1B, descartada em 2026-12-13, para medir. Sem fase definida, para levar a conversa ao worker |
| Status do PR do Construtor | A plataforma só lê o status do PR quando alguém abre o pedido na web. Nada acompanha o PR em segundo plano. | A W3 evitou varrer o GitHub a cada ciclo do worker. O item está em `.audit/fase-5_6-w3.tsv`. | Sem fase definida |
| Worker do Construtor parado na espera | Entre duas tentativas de abrir o PR ou a issue, o worker espera parado, com o lease renovado. Com os valores padrão de `[builder.retry]`, a espera chega a cerca de 180 s, ou seja, 3 esperas de até 60 s. | Esperar no worker evitou migração e agendamento na fila. O trade-off está em `.audit/builder-retry.tsv`. | Sem fase definida |
| 422 "already exists" no Construtor | Se a resposta do `POST /pulls` se perde e a lista de PR do GitHub atrasa, a nova tentativa tenta criar o PR de novo. O GitHub responde 422 "already exists", e o pedido termina `failed` com `github_error`. O PR não duplica. | Tratar o 422 com uma nova leitura seria um ramo para um cenário que ninguém observou. O item está em `.audit/builder-retry.tsv`. | Sem fase definida |
| Anexo apagado à mão na lista de órfãos | Um anexo que alguém apagou à mão na página continua em `payload.orphan_attachments` nas versões seguintes. | A plataforma monta a lista a partir dos payloads publicados e não lista os anexos da página. Listar pede o escopo `read:attachment:confluence`. | Decisão de pedir `delete:attachment:confluence`, sem fase definida |
| `python -m plataforma.diagrams` sem `mmdc` | Sem o `mmdc` instalado, `uv run python -m plataforma.diagrams <pasta>` grava o `.mmd` e o `.drawio`, mas não gera o SVG. | O comando chama `render_svg` sem `local=True`, e só o modo local cai no `npx`. Veja `src/plataforma/diagrams/__main__.py` e `mermaid_cli`, em `src/plataforma/diagrams/svg.py`. | Sem fase definida |
| `when` cru no catálogo e no formulário | O catálogo, em `web/src/pages/CatalogPage.tsx`, e o formulário de disparo do fluxo, em `web/src/pages/RunWorkflowPage.tsx`, mostram o `when` do passo na sintaxe do TOML. | O commit `5db340c` traduziu o `when` só no motivo do passo pulado. | Sem fase definida |
| Arquivos fora do `ruff format` | `uv run ruff format --check` acha 23 arquivos que o formatador mudaria: 22 em `src/` e `tests/`, e 1 em `docs/evidencias/`. A CI roda `ruff check`, mas não `ruff format --check`. | A base `ed328db` já tinha os mesmos arquivos fora do formato. | Sem fase definida |
