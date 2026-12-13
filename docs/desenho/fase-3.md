# Desenho — Fase 3: proposta, aprovação humana e escrita no Jira

Este desenho usa os nomes que a interface mostra. O código chama a regra de `Mandate` e a execução de `run`. A tabela completa está em [Nomes no código](../manual/referencia.md#nomes-no-código).

Objetivo: a partir de um achado `fail`, o agente propõe um novo texto para um campo da issue. Uma pessoa vê as diferenças e aprova. A plataforma escreve no Jira com o token de quem aprovou, e só se o payload aprovado e o valor-base continuam os mesmos. Nada chega ao Jira sem aprovação.

Base: fase 2 na branch `fase-2/api-worker-web` (desenho em `docs/desenho/fase-2.md`). A fase 3 reusa a fila `runs`, o worker com lease, o checkpointer Postgres, o OAuth por usuário e a web. Nenhuma regra da avaliação muda.

## Decisões fixas

- Proposta e aprovação são UMA entidade: `proposals`, com status. O "approval_id" do plano é o `proposal.id`. Sem tabela separada de aprovação.
- O banco é a fonte de verdade do payload e do status. O estado do grafo guarda só o `proposal_id`. O nó de escrita lê a proposta do banco.
- Uma proposta altera UM campo lógico de UMA issue, e o campo tem de estar em `mandate.fields` do achado e mapeado para a issue. O servidor recusa outro campo, mesmo que o modelo o sugira. Isto limita o estrago de injeção de prompt vinda do texto da issue; a outra barreira é a pessoa ver as diferenças.
- O texto proposto é o valor INTEIRO novo do campo, em texto plano. Limite: 32 000 caracteres. Proposta igual ao valor atual (comparação com espaços normalizados) é recusada.
- Códigos do conteúdo (hash sha256 de JSON canônico, `sort_keys`, `ensure_ascii=False`, como `request_hash`):
  - `payload_hash` = código do conteúdo de `{issue_key, field_id, logical_field, value}`.
  - `base_hash` = código do conteúdo do valor BRUTO do campo no Jira no momento da proposta (ADF ou string, como veio).
  - `base_text` = texto plano do valor-base (`jira_value_to_text`), para as diferenças.
- Aprovação presa ao código do conteúdo: o corpo de `approve` traz o `payload_hash` que a tela mostrou. Diferente do código recalculado das colunas gravadas → 409 `payload_mismatch`. Na escrita, o código é recalculado de novo e comparado com `approved_payload_hash`; diferente → `failed`/`payload_mismatch`, sem chamada ao Jira.
- Escrita com reconciliação (o Jira não tem idempotency key). No nó `write`, antes de qualquer PUT:
  1. Lê o valor bruto atual do campo, com o token de quem aprovou.
  2. Se `normalize(texto(atual)) == normalize(proposto)` → `applied` sem PUT (a escrita anterior já aconteceu).
  3. Senão, se `hash(atual) == base_hash` → PUT; depois do PUT `2xx` → `applied`.
  4. Senão → `stale` (a issue mudou desde a proposta), sem PUT.
  `normalize` aqui = colapsar espaços em branco, sem casefold. Se o PUT falhar (exceção, timeout, 5xx, 429), relê uma vez: se o valor já é o proposto → `applied`; senão → `failed` com `jira_error`; se a releitura também falhar → `failed` com `write_unconfirmed`. 4xx do PUT (400 valor inválido, 403 sem permissão) → `failed` com `jira_rejected`/`jira_forbidden`.
- Expiração: `expires_at = created_at + approval_ttl`. Config `[approvals] ttl_hours = 24` em `config/platform.toml`. `approve` depois de `expires_at` → 409 `proposal_expired` e a proposta vira `expired`. O nó `write` depois de `expires_at` → `expired`, sem PUT. O worker varre propostas `pending`/`approved` vencidas no mesmo ciclo do reaper. Na mesma varredura, proposta viva cujo execução já terminou (worker_lost, falha ou cancelamento na fila) vira `failed`: `pending` e `approved` com `run_ended` (nada chegou ao Jira), `writing` com `write_unconfirmed` (um PUT pode ter chegado).
- Cancelamento: `POST /runs/{id}/cancel` recusa com 409 `domain_rule` a execução que já tem `proposal_id` (em `waiting` ou aprovado e de volta à fila). Decisão do usuário em 2026-11-27: depois da aprovação, a escrita não se cancela.
- Quem aprova: qualquer pessoa autenticada que (a) consegue ler a issue no Jira com o próprio acesso (`can_read`) e (b) tem conexão com escopo de escrita. Inclui o solicitante (decisão da fase 0). Quem não lê a issue recebe 404 no detalhe e na aprovação. A escrita usa o acesso de `approved_by`, nunca o de `requested_by`.
- Lista de propostas: `GET /proposals` mostra as que a pessoa pediu ou decidiu. Outras pessoas chegam pelo link do detalhe. (Fila de aprovação por grupo fica para depois.)
- OAuth: `SCOPES` passa a `read:jira-work write:jira-work offline_access`. A conexão grava os escopos concedidos do site (vêm em `accessible-resources`), coluna nova `scopes`. Conexão antiga sem `write:jira-work` → `approve` devolve 409 `jira_write_scope_missing`, e a tela do Jira mostra "reconecte para permitir escrita". O site exige só `read:jira-work` para conectar (ler continua funcionando sem escrita).
- Formato do valor no PUT: decidido pelo `editmeta` da issue (`GET /rest/api/3/issue/{key}/editmeta`), lido com o acesso de quem aprovou. Campo ausente do editmeta → `failed`/`jira_forbidden` (a pessoa não pode editar). `schema.type == "string"` e `schema.custom` de textarea ou o campo `description` → ADF; `string` simples → string. Outro tipo → recusado já na proposta (`field_not_writable`). Conversão texto → ADF: parágrafos separados por linha em branco, `hardBreak` entre linhas, linhas iniciadas por `- ` viram `bulletList`. Propriedade testada: `normalize(adf_to_text(text_to_adf(t))) == normalize(t)`.
- PUT: `PUT /rest/api/3/issue/{key}?notifyUsers=true` com `{"fields": {field_id: valor}}`.
- Modo local (`jira_access = "snapshot"`, só com `PLATAFORMA_ENV=local`): escrita num diretório local (`PLATAFORMA_SNAPSHOT_WRITE_DIR`, padrão `var/jira-local`), um YAML por issue com os campos sobrescritos. `SnapshotIssueSource` lê esse overlay por cima dos snapshots. O "valor bruto" no modo local é a string. Isto existe para a demo e os testes de ponta a ponta; não finge ser o Jira.
- Proponente (LLM): porta `Proposer` como `Evaluator`. `LlmProposer` usa o mesmo cliente `anthropic` apontado ao LiteLLM, alias `[models] proposal` (padrão: o mesmo de `evaluation`), JSON pedido no prompt e validado com Pydantic, uma tentativa de reparo, recusa → falha `llm_refusal`. Saída: `{logical_field, value, rationale}`. O texto da issue vai delimitado como dado, não como instrução. `HeuristicProposer` (modo `fake`, só local): determinístico, acrescenta ao valor atual um bloco que cita a regra. Uso de tokens gravado na execução.

## Formatos novos

```
ProposalStatus = Literal["pending","approved","writing","applied","rejected","expired","stale","failed"]
ProposalEvent  = Literal["approve","reject","expire","start_write","applied","stale","fail"]
PROPOSAL_TRANSITIONS (tabela, como RUN_TRANSITIONS):
  (pending,approve)->approved  (pending,reject)->rejected  (pending,expire)->expired
  (pending,fail)->failed
  (approved,start_write)->writing  (approved,expire)->expired  (approved,fail)->failed
  (writing,applied)->applied  (writing,stale)->stale  (writing,fail)->failed  (writing,expire)->expired
FINAL = {applied, rejected, expired, stale, failed}

ProposalErrorCode = Literal["payload_mismatch","jira_write_scope_missing","jira_forbidden",
                            "jira_rejected","jira_error","write_unconfirmed","run_ended"]

ProposalPayload(Frozen): issue_key, field_id, logical_field, value      # payload_hash() aqui
Proposal(Frozen): id, run_id (UNIQUE), source_run_id, mandate_id, mandate_version,
                  payload: ProposalPayload, payload_hash, base_hash, base_text | None,
                  rationale, status, error_code | None,
                  requested_by, decided_by | None, decided_at | None, decision_note | None,
                  approved_payload_hash | None, created_at, expires_at, applied_at | None
ProposalEventRow: id, proposal_id, at, kind, actor | None, detail (sem texto da issue)

ProposalInput(Frozen): kind="proposal", agent_id, source_run_id, mandate_id     # novo Job
RunStatus ganha "waiting". Transições novas: (running,wait)->waiting, (waiting,resume)->queued,
  (waiting,cancel)->cancelled. Evento de run "waiting". O reaper não toca em `waiting`.
Outcome ganha Waiting(kind="waiting", proposal_id).
Run ganha proposal_id | None (preenchido quando o run de proposta cria a proposta).
JiraConnection ganha scopes: list[str].
```

`approve` faz, na MESMA transação: proposta `pending→approved` (com `decided_by`, `decided_at`, `approved_payload_hash`) e execução `waiting→queued`. `reject`/`expire` fazem proposta → final e execução `waiting→cancelled`.

## Grafo da proposta (LangGraph, checkpointer Postgres, `thread_id` da execução)

```
load_base -> draft -> check_draft -> open_proposal -> await_approval -> write -> END
```

- `load_base`: carrega a execução de origem (precisa estar `succeeded`, do mesmo solicitante, com o achado `fail` para `mandate_id`), lê o snapshot atual e o valor bruto dos campos da regra com o acesso do solicitante.
- `draft`: chama o `Proposer`.
- `check_draft`: regras puras (campo permitido e mapeado, tipo gravável, tamanho, diferente do atual). Violação → execução `failed` com `domain_rule`, sem proposta.
- `open_proposal`: insere a proposta `pending`; idempotente por `UNIQUE(run_id)` (insert on conflict do nothing + select), para que a reexecução depois de worker morto não crie duas.
- `await_approval`: `interrupt({"proposal_id": ...})`. O runner devolve `Waiting` e a execução vai para `waiting` sem lease.
- `write`: no resume (`Command(resume=proposal_id)`), lê a proposta do banco. Se não está `approved` nem `writing`, termina sem escrever. Se `approved`: confere expiração e código do conteúdo, passa a `writing` (transação curta), e faz a escrita com reconciliação acima. Se já está `writing` (worker morreu no meio), pula direto para a reconciliação; nesse caso a ordem é: valor já é o proposto → `applied`; vencida → `expired` sem PUT; senão segue o passo 3. Termina a execução `succeeded` qualquer que seja a situação final da proposta; o resultado está na proposta.

## API (`/api/v1`)

```
POST /runs/{run_id}/findings/{mandate_id}/proposals   {idempotency_key} -> 202 {run_id, status}
     (só quem pediu o run de origem; run succeeded; achado fail; senão 404/409 com código)
GET  /proposals?status=&cursor=                       (pedidas ou decididas por mim)
GET  /proposals/{id}                                  (payload, base_text, payload_hash, status,
                                                       expires_at, campo com nome visível, Mandate,
                                                       rationale, eventos, error_code)
POST /proposals/{id}/approve  {payload_hash}          -> 200 proposta | 409 payload_mismatch,
                                                       proposal_expired, jira_write_scope_missing,
                                                       invalid_transition | 404
POST /proposals/{id}/reject   {note}                  -> 200 | 409
GET  /runs/{id}                                       (ganha proposal_id)
GET  /jira/connection                                 (ganha can_write: bool)
```

## Telas (web/)

- Execução: em achado `fail`, botão **Propor correção** (idempotency_key gerada no cliente); depois, link para a proposta quando a execução de proposta chega a `waiting`.
- Proposta: cabeçalho (issue, regra, campo, situação, vence em), justificativa, **diferenças** linha a linha entre `base_text` e o valor proposto (removido/adicionado, legível por leitor de tela, não só por cor), código do conteúdo curto do payload, botões **Aprovar** e **Rejeitar** (rejeitar pede nota). Aprovar envia o `payload_hash` exibido. Erros 409 com mensagem por código. Depois da aprovação, polling até a situação final.
- Propostas: lista com filtro por situação.
- Jira: mostra se a conexão permite escrita e oferece reconectar.
- Início: propostas pendentes que eu pedi.

## Unidades e ordem

- 3A (bloqueante, backend): tipos e máquina de estados da proposta; migração 0003 (`proposals`, `proposal_events`, `runs.proposal_id`, `runs` status `waiting`, `jira_connections.scopes`); porta `Proposer` + `HeuristicProposer` + `LlmProposer`; porta `FieldWriter` (ler valor bruto, editmeta, escrever) com a implementação local de snapshot; grafo e `ProposalRunner`; varredura de expiração; rotas; OpenAPI exportado em `web/openapi.json`. A implementação Jira real de `FieldWriter` fica como STUB que levanta `JiraError` ("fase 3B").
- 3B (backend, depois de 3A): `FieldWriter` Jira real (editmeta, ADF, PUT, releitura), `text_to_adf`, escopo de escrita no OAuth e coluna `scopes`, `can_write`. Testes com `httpx.MockTransport` imitando Jira e Atlassian.
- 3C (web, depois de 3A, em paralelo com 3B): telas acima. Vitest + Testing Library + MSW.

## Critérios de sucesso (gate)

- `uv run pytest` e `uv run ruff check` verdes contra Postgres; web `check:api`, `typecheck`, `lint`, `test`, `build` verdes.
- Testes que provam:
  - transição inválida da proposta falha (tabela inteira coberta);
  - payload alterado no banco depois da aprovação não chega ao Jira (`payload_mismatch`, zero PUT);
  - `approve` com `payload_hash` diferente do exibido → 409, proposta continua `pending`;
  - issue alterada no Jira depois da proposta → `stale`, zero PUT;
  - aprovação vencida não escreve (vencida antes de aprovar e vencida entre aprovar e escrever);
  - a escrita usa o acesso de `approved_by`, inclusive quando é o próprio solicitante; e quando outra pessoa aprova, o PUT sai com o token dela;
  - worker morto depois do PUT e antes de gravar `applied`: o novo worker reconcilia e não faz segundo PUT (contagem de PUT = 1);
  - worker morto antes de `open_proposal` gravar o checkpoint não cria duas propostas;
  - pessoa que não lê a issue recebe 404 no detalhe e no approve;
  - conexão sem `write:jira-work` → 409 `jira_write_scope_missing`;
  - campo fora de `mandate.fields` sugerido pelo modelo → recusado;
  - `adf_to_text(text_to_adf(t))` preserva o texto (propriedade, com casos de listas, linhas vazias, acentos).
- Demo local real (API + worker + web em modo dev, avaliador e proponente fake, Jira snapshot com overlay): executar o agente, propor correção de um achado `fail`, ver as diferenças, aprovar, ver `applied`, rodar a avaliação de novo e ver o campo novo no snapshot; segunda proposta com o valor-base alterado à mão no overlay → `stale`.
