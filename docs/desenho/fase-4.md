# Desenho — Fase 4: gestão de regras e migração dos prompts Rovo

Este desenho usa os nomes que a interface mostra. O código chama a regra de `Mandate`, a execução de `run`, o gabarito de `suite`, o fluxo de `workflow` e o responsável de `owner`. A tabela completa está em [Nomes no código](../manual/referencia.md#nomes-no-código).

Objetivo: os arquitetos mantêm as regras na plataforma, com versão e aprovação, e os prompts Rovo em uso viram regras em rascunho com proveniência. A avaliação só usa regra aprovada e vigente.

Base: fase 3 na branch `fase-3/proposta-aprovacao`. Hoje o catálogo é uma lista lida dos YAML de `mandates/` uma vez, no boot da API, do worker e da CLI, e injetada como `list[Mandate]`.

Fora do alcance agora (bloqueado por insumo externo): migrar os prompts Rovo REAIS e comparar a execução do gabarito com a baseline da fase 1B. O importador e o fluxo ficam prontos e provados com prompts de exemplo.

## Decisões fixas

- O banco passa a ser a fonte de verdade das regras. Os YAML de `mandates/` viram semente: `plataforma mandates load-yaml` grava cada arquivo como versão, preservando o status do arquivo (eles já passaram por revisão no git). Isto é carga de catálogo curado, não importação de prompt Rovo.
- Versões imutáveis. Uma versão aprovada nunca muda. Editar uma regra aprovada cria um rascunho com `version = última + 1`. No máximo UM rascunho/revisão aberto por `mandate_id`.
- Máquina de estados (tabela, como `PROPOSAL_TRANSITIONS`):
  ```
  (draft,submit)->review   (review,request_changes)->draft   (review,approve)->approved
  (approved,retire)->retired   (draft,discard)->discarded
  ```
  Ao aprovar a versão N, a versão aprovada anterior do mesmo id vira `retired` com `superseded_by = N`, na mesma transação. `retired` e `discarded` são finais.
- Separação de funções: quem aprova não pode ser quem fez a última edição do rascunho (`edited_by`). Diferente da proposta da fase 3, aqui o erro afeta toda avaliação futura, então duas pessoas.
- Permissão: qualquer pessoa autenticada cria e edita rascunho; aprovar, pedir mudança e aposentar exigem estar em `owners` da regra (lista de subjects; o primeiro responsável é quem criou). Sem papel global de admin nesta fase.
- Validação em duas camadas: rascunho aceita campos incompletos (`MandateDraft`, com `fields`, `scope`, `severity` opcionais); `submit` exige o `Mandate` completo e válido (os mesmos validadores de hoje) e que cada campo lógico em `fields` exista em `config/jira_fields.toml` para algum projeto do escopo (`unknown_field` senão).
- Catálogo vivo: porta `MandateCatalog` com `active(today) -> list[Mandate]` (aprovado, vigente; uma versão por id, a maior aprovada) e `get(id, version) -> Mandate`. API, worker e CLI recebem o catálogo, não a lista; o worker lê o catálogo a cada execução, para uma aprovação valer sem reinício. `select_applicable` continua igual sobre a lista que `active` devolve. A CLI `evaluate --snapshot` e os testes podem usar um catálogo em memória sobre os YAML.
- Rótulo de versão antiga (pendência que vem de antes): em `gabarito/metrics.py`, um rótulo só conta como esperado se `label.mandate_version == versão avaliada`. Caso com rótulo só de versão antiga entra como pendência de curadoria "rotular de novo" (mesmo lugar das pendências de hoje), não como erro do avaliador. Teste que falha antes.
- Importador Rovo: `plataforma mandates import-rovo <arquivo.yaml>` e `POST /mandates/import` com uma lista `[{confluence_url, page_title, prompt, captured_at}]`. Cada item vira rascunho `draft` com `title = page_title`, `text = prompt` e `provenance = {kind: "rovo", confluence_url, page_title, prompt, captured_at, imported_by, imported_at}`. O `id` é gerado (`ROVO-<n>`) ou informado. NUNCA cria aprovado. Reimportar a mesma `confluence_url` com o mesmo prompt não cria nada (idempotente pelo hash do prompt); prompt diferente para uma URL já importada cria nova versão rascunho do mesmo id. A proveniência é imutável e aparece no detalhe. Sem LLM para estruturar o prompt agora (fica para a fase 7); quem estrutura é a pessoa, no rascunho.
- A execução do gabarito grava as versões usadas (já grava `mandates_used`); o relatório mostra a versão de cada regra.

## Formatos

```
MandateStatus = Literal["draft","review","approved","retired","discarded"]   # amplia o atual
MandateTransition = Literal["submit","request_changes","approve","retire","discard"]
Provenance(Frozen): kind: Literal["rovo","yaml","manual"], confluence_url | None, page_title | None,
                    prompt | None, prompt_hash | None, captured_at | None, imported_by, imported_at
MandateDraft(Frozen): id, version, title, text, severity | None, scope | None, fields: list | None,
                      valid_from | None, valid_to | None, owner(s)
MandateRecord(Frozen): id, version, status, body (MandateDraft ou Mandate), owners: list[str],
                       created_by, edited_by, approved_by | None, approved_at | None,
                       superseded_by | None, review_note | None, provenance, created_at, updated_at
MandateEvent: id, mandate_id, version, at, kind (status novo), actor, note
```
Tabelas: `mandates` (PK `(id, version)`; índice parcial único de rascunho/revisão aberto por `id`), `mandate_events`. Migração Alembic `0005`.

## API (`/api/v1`)

```
GET  /mandates?status=&q=                      (última versão de cada id; filtro por status)
GET  /mandates/{id}                            (versões, eventos, proveniência)
GET  /mandates/{id}/versions/{v}
GET  /mandates/{id}/diff?from=&to=             (diff por campo entre duas versões)
POST /mandates                                 (novo rascunho, version 1)
POST /mandates/{id}/draft                      (novo rascunho a partir da aprovada; 409 se já há aberto)
PATCH /mandates/{id}/versions/{v}              (só draft)
POST /mandates/{id}/versions/{v}/submit|approve|request-changes|retire|discard   {note?}
POST /mandates/import                          (lista Rovo; devolve criados/ignorados)
```
Erros 409 com código: `invalid_transition`, `incomplete_mandate`, `unknown_field`, `open_draft_exists`, `same_editor_cannot_approve`, `not_owner`.

## Telas (web/)

- Regras: lista com situação e versão; filtro; botão **Nova regra** e **Importar prompts Rovo** (colar YAML ou enviar arquivo).
- Regra: versão atual e histórico; abas Conteúdo / Versões / Histórico / Origem (proveniência com link para o Confluence e o prompt original); diferenças entre versões; editar rascunho (formulário com projetos, tipos, campos lógicos do TOML, severidade, vigência); ações por estado e papel.
- Execução e relatório da execução do gabarito mostram `regra vN`.

## Unidades e ordem

- 4A (backend, bloqueante): correção do rótulo de versão antiga (primeiro, teste que falha antes); tipos e máquina de estados; migração 0005; repositório; `MandateCatalog` e troca da lista injetada em API, worker, CLI, gabarito e propostas; `load-yaml`; importador Rovo (CLI + API); rotas; OpenAPI.
- 4B (web, depois da 4A): telas acima.
- 4C (bloqueada): importar os prompts Rovo reais, estruturar, aprovar e executar o gabarito contra a baseline da 1B.

## Critérios de sucesso (gate da parte desbloqueada)

- `uv run pytest`, `uv run ruff check` e os gates da web verdes.
- Testes que provam:
  - só regra aprovada e vigente entra na avaliação (rascunho, revisão, aposentada, descartada e fora da vigência ficam de fora; só a maior versão aprovada entra);
  - a tabela de transições inteira (válidas e inválidas);
  - aprovar a versão N aposenta a N-1 na mesma transação;
  - quem editou por último não aprova; quem não é responsável não aprova;
  - versão aprovada é imutável (PATCH → 409);
  - submit de rascunho incompleto ou com campo lógico desconhecido → 409;
  - nenhuma regra importada do Rovo nasce aprovada; cada um guarda URL e prompt de origem; reimportar o mesmo prompt não duplica;
  - uma aprovação vale no worker sem reinício;
  - rótulo de versão antiga não conta como esperado para a versão nova.
- Demo no navegador: importar dois prompts Rovo de exemplo, estruturar um, enviar para revisão, aprovar com outra pessoa, ver a regra nova entrar numa avaliação, criar a v2 de uma regra e ver a v1 aposentada.
