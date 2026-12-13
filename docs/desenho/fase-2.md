# Desenho — Fase 2: API, worker, OAuth Jira e web (inclui curadoria de gabaritos)

Este desenho usa os nomes que a interface mostra. O código chama a regra de `Mandate`, a execução de `run`, o gabarito de `suite`, o fluxo de `workflow` e o responsável de `owner`. A tabela completa está em [Nomes no código](../manual/referencia.md#nomes-no-código).

Objetivo: pessoas usam a avaliação read-only e a curadoria de gabaritos pelo navegador. Execuções sobrevivem a reinício. Cada pessoa lê o Jira com a própria permissão. Discordar de um achado vira caso proposto no gabarito. Sem escrita no Jira (fase 3).

Base: fase 1 na branch `fase-1/nucleo-avaliacao` (desenho em `desenho-fase-1.md`, mesma pasta). A fase 2 EMBRULHA a camada de serviço da fase 1: nenhuma regra de domínio é reimplementada na API nem na web.

## Decisões fixas

- Uma organização. Sem tenant.
- Backend: FastAPI, Pydantic v2, SQLAlchemy 2.0 + **Alembic** (primeira migração cria TUDO, incluindo as tabelas de gabarito da fase 1; `init_db`/`create_all` sai do caminho de produção e fica só nos testes se necessário).
- Banco: PostgreSQL em produção. Nesta máquina não há Docker nem Postgres: usar o pacote `pgserver` (Postgres embutido via pip) para testes de integração e dev. Se `pgserver` não funcionar no Windows, testes de integração Postgres ficam marcados `@pytest.mark.postgres` e pulam com motivo explícito, e SQLite continua nos testes unitários. Relatar qual caminho funcionou.
- Fila: tabela `runs` é a fila. Worker separado (`plataforma worker`) faz claim com `SELECT ... FOR UPDATE SKIP LOCKED`, lease (`lease_until`) e heartbeat; execuções `running` com lease vencido voltam para `queued` (até `max_attempts`, depois `failed`/`worker_lost`). Nada de `BackgroundTasks`.
- Checkpointer LangGraph: `langgraph-checkpoint-postgres` em Postgres (o grafo da fase 1 recebe `thread_id` = UUID do servidor ligado à execução). Prepara a fase 3 (interrupt).
- Autenticação: OIDC. A API valida JWT (assinatura via JWKS, `iss`, `aud`, `exp`). Config: `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`. Modo dev (`PLATAFORMA_AUTH_MODE=dev`) aceita um usuário fixo por header SÓ se `PLATAFORMA_ENV=local`; a aplicação RECUSA subir com modo dev em outro ambiente (teste disso obrigatório).
- Identidade: tabela `users` (subject OIDC, nome, e-mail) criada no primeiro acesso. O `author`/`actor` dos gabaritos passa a ser o `subject`/nome do usuário autenticado — nunca um campo do corpo da requisição.
- Jira: `JiraAccess` ganha a implementação `UserOAuthAccess` (Atlassian OAuth 2.0 3LO, escopos `read:jira-work offline_access`; `write:jira-work` fica para a fase 3). Fluxo: `GET /api/v1/jira/connect` (redirect com `state` assinado + PKCE se suportado), `GET /api/v1/jira/callback`, `DELETE /api/v1/jira/connection`, `GET /api/v1/jira/connection` (status). Refresh token guardado cifrado (Fernet, chave `PLATAFORMA_SECRET_KEY`), rotação a cada refresh gravada atomicamente; refresh inválido → conexão marcada `needs_reconnect` e a execução falha com código `jira_reconnect_required`. `cloudid` via `accessible-resources`, fixo em config (`JIRA_CLOUD_ID`) quando informado. Seleção da implementação por config (`JIRA_ACCESS=oauth|api_token`); `api_token` continua só para dev/CLI.
  - Mudança na integração (commit `34616ee`): o fluxo do callback acima mudou. `GET /api/v1/jira/callback` só repassa `code` e `state` para a página `/jira/retorno` da web, sem gravar nada. A web conclui a conexão com `POST /api/v1/jira/callback` e o token da pessoa, que precisa ser a dona do `state`.
- LLM: inalterado (alias via LiteLLM). Uso de tokens da resposta gravado na execução.
- Observabilidade: logs JSON estruturados com `request_id`, `run_id`, `thread_id`, nó, duração, resultado, código de erro. Sem conteúdo de issue nem prompt nos logs. Backend de tracing de LLM fica em aberto (não implementar agora).
- Web: React + TypeScript + Vite em `web/`. React Router, TanStack Query, `openapi-typescript` gerando tipos do OpenAPI do backend (script `npm run gen:api`; CI verifica que os tipos estão em dia). OIDC no navegador com `oidc-client-ts` (Authorization Code + PKCE), token em memória (nunca `localStorage`). Modo dev: tela de login dev só quando a API reporta modo dev. Texto de Jira renderizado como texto (nunca `dangerouslySetInnerHTML`). Acessível por teclado, labels, foco visível. Vocabulário da seção 27 do PDF ("execução", "regra", "proposta").

## Formatos novos

```
User: id(uuid), subject, display_name, email, created_at
JiraConnection: user_id, account_id, cloud_id, refresh_token_cipher, access_token_expires_at, status: Literal["connected","needs_reconnect"], updated_at
RunStatus: máquina de estados  queued → running → succeeded | failed ; running → queued (lease vencido, attempts < max) ; queued → cancelled
Run: id(uuid), thread_id(uuid), agent_id, issue_key, requested_by(user_id), idempotency_key, request_hash, status, attempts,
     lease_until, error_code | None, evaluation: Evaluation | None (JSON), snapshot: IssueSnapshot | None (JSON),
     model_alias, prompt_version, usage {input_tokens, output_tokens} | None, created_at, started_at, finished_at
     UNIQUE(requested_by, idempotency_key)
RunEvent: id, run_id, at, kind (queued, started, node_finished, succeeded, failed, requeued), node | None, detail (sem conteúdo sensível)
FindingFeedback: id, run_id, mandate_id, user_id, agree: bool, comment, suite_id | None, case_id | None (preenchido quando discordar gera caso), created_at
```

Regras:
- `POST /runs` com mesmo (usuário, idempotency_key) e mesmo `request_hash` → devolve a execução existente (200); hash diferente → 409.
- Visibilidade: uma execução só é visível para quem pediu (dados vieram do token Jira daquela pessoa). Snapshots em casos de gabarito são visíveis a todo arquiteto autenticado: propor um caso a partir de uma execução é um ato explícito de compartilhamento, e a UI avisa isso antes de enviar.
- Feedback "discordo" com `suite_id` → chama `propose_case_from_run` da fase 1 (snapshot da execução, autor = usuário, veredito proposto, comentário como rationale) e grava `case_id` no feedback. "Concordo" só grava o feedback.
- Erros da API: `{code, message, request_id}` com código estável; nada de stack trace.

## API (`/api/v1`, OpenAPI gerado)

```
GET  /me
GET  /agents                                   (fase 2: só solution_architect, com schema de entrada)
POST /agents/{agent_id}/runs                   {input: {issue_key}, idempotency_key} → 202 {run_id, status}
GET  /runs?status=&cursor=                     (do usuário; paginação por cursor)
GET  /runs/{id}                                (status, evaluation, erro sanitizado)
GET  /runs/{id}/events
POST /runs/{id}/findings/{mandate_id}/feedback {agree, comment, suite_id?}
GET/POST/DELETE /jira/...                      (acima)
POST /jira/callback                            {state, code?, error?} (token da pessoa dona do state; outra pessoa → 403 invalid_state)
Gabaritos (embrulham gabarito/service.py; ator = usuário autenticado; erros de domínio → 4xx com código):
GET/POST /suites ; GET/PATCH /suites/{id} ; POST /suites/{id}/archive
GET  /suites/{id}/cases?status=&tag=&cursor= ; POST /suites/{id}/cases ; GET /cases/{id}
POST /cases/{id}/accept|reject|retire
POST /cases/{id}/labels                        {mandate_id, verdict, rationale}
GET  /cases/{id}/consensus
GET  /suites/{id}/critiques?status= ; POST /critiques ; GET /critiques/{id} ; POST /critiques/{id}/resolve {accept, note}
GET  /suites/{id}/agreement
POST /suites/{id}/eval-runs                    (enfileira; executa no worker; modo fake só com PLATAFORMA_ENV=local)
GET  /suites/{id}/eval-runs ; GET /eval-runs/{id}   (métricas, gate, regressões, pendências, erros)
GET  /mandates                                 (leitura do catálogo YAML, para a UI)
GET  /health/live ; GET /health/ready          (ready checa banco; LiteLLM e Jira aparecem como "configurado/não configurado", sem chamar)
```
As execuções de gabarito também vão pela fila (`kind` no job), não no request HTTP.

## Telas (web/)

Entrar · Início (minhas execuções recentes, críticas abertas nos meus gabaritos, casos propostos aguardando meu aceite) · Conectar Jira (situação, conectar, reconectar) · Executar agente (issue, envia com idempotency_key gerada no cliente) · Execução (situação com polling e backoff, linha do tempo, achados com regra/versão/evidência destacada, botões Concordo/Discordo; Discordo abre diálogo: gabarito, veredito correto, comentário, aviso de compartilhamento) · Gabaritos (lista) · Gabarito (configuração editável só por responsável: nome, descrição, responsáveis, regras, metas, situação; abas Casos / Críticas / Execuções do gabarito / Concordância) · Caso (snapshot campo a campo, rótulos por arquiteto com histórico, consenso, rotular, criticar; ações de responsável: aceitar/rejeitar/aposentar) · Crítica (detalhe, resolver com nota se responsável) · Execução de gabarito (tabela por regra, gate com cada meta, regressões, pendências, erros por caso com link) · Regras (lista somente leitura).

Ações indisponíveis por papel ficam ocultas, mas o backend revalida tudo.

## Unidades e ordem

- 2A (bloqueante, backend): Alembic + modelos novos; users + auth OIDC/dev; execuções + fila + worker + checkpointer; rotas de execuções, feedback, gabaritos, regras, health; logs JSON; rotas `/jira/*` como contrato com `UserOAuthAccess` STUB (501) para a web desenvolver em paralelo; OpenAPI exportado em `web/openapi.json` por comando `plataforma openapi`.
- 2B (backend, depois de 2A): `UserOAuthAccess` real + rotas `/jira/*` reais + cifra + rotação + `needs_reconnect`. Testes com `httpx.MockTransport` imitando o servidor de auth da Atlassian.
- 2C (web, depois de 2A, em paralelo com 2B): todo `web/`. Testes com Vitest + Testing Library das telas de execução e de curadoria contra API mockada (MSW). `npm run build`, `npm run lint`, `npm run typecheck`, `npm test` verdes.

## Critérios de sucesso

- `uv run pytest` e `uv run ruff check` verdes; testes de integração Postgres rodando (ou pulados com motivo relatado).
- Prova de durabilidade: teste que enfileira uma execução, mata o worker no meio (lease vence), sobe outro worker e a execução termina `succeeded` uma vez só.
- Teste: modo dev recusado fora de `PLATAFORMA_ENV=local`.
- Teste: autor dos gabaritos vem do token, nunca do corpo.
- Teste: execução de um usuário não é visível a outro (404).
- Demo local real: API + worker + web em modo dev com avaliador fake, executar uma execução de snapshot, discordar de um achado, ver o caso proposto no gabarito, aceitá-lo como responsável, executar o gabarito e ver o relatório.
