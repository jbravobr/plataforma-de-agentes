# Evidência: teste de carga da fase 6 (unidade 6B)

Esta página registra o teste de carga de 2026-11-28. A página atende o gate "Carga: 200 runs, zero erro, zero execução duplicada, números registrados" de [`docs/desenho/fase-6.md`](../../desenho/fase-6.md). As linhas das fases `6B carga` e `6B carga revisão` de `.audit/fase-6b.tsv` registram as decisões e as rodadas.

As rodadas R1 a R3 rodaram num worktree da branch `fase-6b/carga`, antes do commit `4184a92`. Elas usaram o `scripts/carga.py` que `4184a92` gravou sobre a base `3043ed6`. O script entrou na `fase-6/endurecimento-v2` por cherry-pick, como `5e05e60`, e `git diff 4184a92 5e05e60 -- scripts/carga.py` sai vazio. O script desta branch é o de `5e05e60`.

A rodada R4 e a [conferência SQL](#a-conferência-sql-bate-com-o-script) rodaram no checkout principal, no commit `d7f6796`, cada uma contra um banco novo. Entre `3043ed6` e `d7f6796`, `src/` só mudou na descrição OpenAPI das respostas 409 de duas rotas, e `config/platform.toml` não mudou. O comando `git diff --stat 3043ed6 d7f6796 -- src/ config/` mostra as duas rotas.

Nenhuma senha aparece aqui. A URL do banco aparece só como placeholder.

## A meta passou nas quatro rodadas

O item "Teste de carga" do desenho pede 200 runs, 20 concorrentes e 2 workers com o avaliador fake. A meta é zero erro e zero duplicado, e a latência é só registrada. Cada uma das quatro rodadas atingiu a meta:

- **200 runs.** Os 200 pedidos receberam 202, e os 200 runs terminaram `succeeded`.
- **20 concorrentes e 2 workers.** O comando usou `--concurrency 20` e `--workers 2`. Os dois workers terminaram runs.
- **Zero erro.** O script não achou nenhum problema. Ele procura pedido fora de 202, run que não terminou `succeeded`, run fora de status final no prazo de 600 s, run no banco além dos aceitos, linha de erro nos logs e processo que saiu antes do fim.
- **Zero duplicado.** Nenhum run executou duas vezes, pelo critério de [como o duplicado é medido](#como-o-duplicado-é-medido).
- **Latência registrada.** A tabela abaixo traz a fila e a execução. O desenho não fixa meta para elas.

### Números das quatro rodadas

Os números estão como o script imprimiu, com ponto decimal. Os runs por worker vêm das linhas `execução terminada` do log de cada worker. A última linha vem do driver de cada rodada.

| Medida | R1 | R2 | R3 | R4 |
| --- | --- | --- | --- | --- |
| Pedidos aceitos com 202 | 200 | 200 | 200 | 200 |
| Tempo para enviar os pedidos | 1.828 s | 2.016 s | 1.859 s | 1.719 s |
| Pedidos por segundo | 109.41 | 99.21 | 107.58 | 116.35 |
| POST p50 | 0.131 s | 0.144 s | 0.130 s | 0.127 s |
| POST p95 | 0.243 s | 0.272 s | 0.260 s | 0.241 s |
| Runs `succeeded` | 200 | 200 | 200 | 200 |
| Janela, do primeiro `created_at` ao último `finished_at` | 5.797 s | 6.099 s | 6.118 s | 5.389 s |
| Vazão, em runs por segundo | 34.50 | 32.79 | 32.69 | 37.11 |
| Fila p50 (`started_at - created_at`) | 2.655 s | 2.578 s | 2.670 s | 2.346 s |
| Fila p95 | 4.315 s | 4.393 s | 4.609 s | 3.947 s |
| Execução p50 (`finished_at - started_at`) | 0.040 s | 0.043 s | 0.043 s | 0.038 s |
| Execução p95 | 0.045 s | 0.055 s | 0.047 s | 0.042 s |
| Runs terminados pelo `worker-1` | 99 | 98 | 99 | 98 |
| Runs terminados pelo `worker-2` | 101 | 102 | 101 | 102 |
| Erros HTTP | nenhum | nenhum | nenhum | nenhum |
| Runs `failed` | nenhum | nenhum | nenhum | nenhum |
| Runs fora de status final no prazo de 600 s | 0 | 0 | 0 | 0 |
| Linhas de erro nos logs | 0 | 0 | 0 | 0 |
| Processos que saíram antes do fim | nenhum | nenhum | nenhum | nenhum |
| Runs duplicados | 0 | 0 | 0 | 0 |
| Respostas 429 | 0 | 0 | 0 | 0 |
| Linhas em `llm_usage` | 0 | 0 | 0 | 0 |
| Runs no banco | 200 | 200 | 200 | 200 |
| Resultado do script | `OK` | `OK` | `OK` | `OK` |
| Código de saída e duração total | 0 em 20.5 s | 0 em 21.7 s | 0 em 21.9 s | 0 em 19.2 s |

### A conferência SQL bate com o script

Uma rodada à parte conferiu os números sem o código de contagem de `scripts/carga.py`. Ela rodou o script em `d7f6796` com os valores padrão, que são os mesmos 200 runs, 20 concorrentes e 2 workers. O script terminou com código 0 e `resultado: OK`. Antes de apagar o banco, o driver consultou `runs`, `run_events` e `llm_usage` com consultas próprias:

- **Runs por kind e status.** 200 runs `agent_run`, todos `succeeded`.
- **Eventos por tipo.** 200 `queued`, 200 `started`, 200 `succeeded` e 800 `node_finished`.
- **Contagem por run.** 0 runs com `started` diferente de 1, 0 com `attempts` diferente de 1 e 0 com `succeeded` diferente de 1.
- **Requeue.** 0 eventos `requeued`.
- **Uso.** 0 linhas em `llm_usage`.

## Como o duplicado é medido

O script conta, por run, os eventos `started` e `succeeded` em `run_events` e compara a contagem com `runs.attempts`. Um run conta como duplicado quando vale qualquer uma destas condições:

- `started` maior que 1.
- `attempts` maior que 1.
- `started` diferente de `attempts`.
- `succeeded` diferente de 1 num run `succeeded`, ou diferente de 0 num run em outro status.

O critério pega uma segunda execução porque a fila emite `started` a cada claim. `RunQueue.claim`, em `src/plataforma/runs/queue.py`, soma 1 a `attempts` e aplica a transição `claim`. `EVENT_OF`, em `src/plataforma/runs/lifecycle.py`, liga `claim` ao evento `started`. O worker só executa run que reivindicou, então executar o mesmo run de novo exige outro claim. O run fica com `attempts` 2 e dois eventos `started`.

Nas quatro rodadas, o script imprimiu a mesma distribuição: `started` 1 em 200 runs, `attempts` 1 em 200 runs e `succeeded` 1 em 200 runs.

Uma sonda fora do repo prova que o critério dispara. Ela monta fatos de run à mão e passa cada um por `RunFacts.duplicated`, de `scripts/carga.py`. Os 9 casos deram o esperado:

- Contam como duplicado: `started` duas vezes, `attempts` 2 depois de requeue, `started` diferente de `attempts`, `succeeded` duas vezes, `succeeded` sem evento e `failed` com evento `succeeded`.
- Não contam: run limpo, `failed` limpo e `queued` dentro do prazo.

A mesma sonda monta um relatório com todos os problemas de uma vez. `Report.problems` listou os 8 tipos de problema.

## A carga exercita a disputa pelo claim, não o requeue

A carga põe dois workers para disputar a mesma fila. `RunQueue.claim`, em `src/plataforma/runs/queue.py`, trava o run `queued` mais antigo com `with_for_update(skip_locked=True)`. O outro worker pula a linha travada e trava o run seguinte. O zero duplicado das quatro rodadas mede essa disputa.

A carga não exercita lease vencida, worker que cai nem requeue. Com o fake, cada run executa em cerca de 40 ms, contra uma lease de 60 s. Nenhum worker saiu antes do fim, e nenhuma lease chegou a vencer. A conferência SQL achou 0 eventos `requeued`. Nas quatro rodadas, `attempts` vale 1 nos 200 runs, e um run devolvido à fila e reivindicado de novo teria `attempts` 2.

Dois testes do repo cobrem esses caminhos:

- `tests/test_run_queue.py::test_expired_lease_requeues_then_gives_up_as_worker_lost` roda no Postgres. Depois do claim, ele avança um relógio falso além da lease, como acontece quando o worker cai e para de renovar a lease. O reaper devolve o run à fila, e o segundo claim tem `attempt` 2. A segunda lease vencida termina o run `failed` com `worker_lost`.
- `tests/test_run_lifecycle.py::test_expired_lease_requeues_until_the_last_attempt` testa `on_lease_expired`. A função devolve `requeue` até a última tentativa e `give_up` nela.

A sonda dos 9 casos de [como o duplicado é medido](#como-o-duplicado-é-medido) ficou fora do repo, no scratchpad da sessão. Nenhum teste do repo cobre `RunFacts.duplicated` nem `Report.problems`.

## Orçamento: o fake não reserva nem grava uso

### Medido

O script liga a plataforma com `PLATAFORMA_EVALUATOR=fake`. Com o fake, a função `budget`, em `src/plataforma/runtime.py`, monta o `Budget` com reserva vazia. A reserva de cada run pendente vale zero. O fake não informa uso, e nada vai para `llm_usage`.

As quatro rodadas confirmam o efeito: 0 respostas 429 e 0 linhas em `llm_usage`. Nenhuma config mudou para a carga. O script só define variáveis de ambiente dos processos que lança, e `config/platform.toml` ficou como está na base `3043ed6`.

### Inferido do código e da config, não medido

Com o avaliador `llm`, a reserva sai de `config/platform.toml`. Os valores provisórios de `solution_architect` são `daily_usd` 20.0 e `reserve_usd` 0.5.

`Budget._refuse_over`, em `src/plataforma/budget.py`, recusa o pedido quando o gasto do dia mais `reserve_usd` × runs pendentes passa de `daily_usd`. Pendente quer dizer `queued`, `running` ou `waiting`. A contagem já inclui o pedido novo, porque `Budget.admit` roda na transação que acabou de pôr o run na fila.

Com gasto zero no dia, 40 pendentes reservam 20.0 e entram. O 41º pendente reservaria 20.5 e recebe 429 `budget_exceeded`. Com o avaliador `llm`, esta mesma rajada receberia 429 `budget_exceeded` depois do 40º run pendente. Com gasto do dia acima de zero, a recusa chega antes.

## Leitura dos números

Os números mostram por que a fila cresce:

- A execução com o fake leva cerca de 40 ms. O p50 ficou entre 0.038 s e 0.043 s.
- Os 200 pedidos entram em cerca de 2 s, entre 99.21 e 116.35 pedidos por segundo.
- Os 2 workers terminam entre 32.69 e 37.11 runs por segundo.
- Os pedidos entram cerca de três vezes mais rápido do que os workers drenam a fila. O claim segue a ordem de `created_at`, e a espera de cada run cresce com a posição dele na rajada.

A espera na fila é latência registrada, não meta.

## Máquina e comando

| Item | Valor |
| --- | --- |
| CPU | AMD Ryzen 9 7900X3D 12-Core Processor, 12 núcleos, 24 threads lógicas, 4401 MHz máx. |
| RAM | 31,2 GB |
| SO | Microsoft Windows 11 Pro 10.0.26300 (build 26300) |
| Python | 3.11.9 (tags/v3.11.9:de54cf5, MSC v.1938 64 bit AMD64), no venv do `uv` |
| Postgres | 17.12 (Debian 17.12-1.pgdg13+1), no container `plataforma-pg`, no WSL do mesmo host, porta 5432 |
| Processos | API, 2 workers, script e Postgres na mesma máquina |
| Worker | `PLATAFORMA_WORKER_POLL_SECONDS` padrão (1 s) e `PLATAFORMA_RUN_LEASE_SECONDS` padrão (60 s) |
| Cenário | Agente `solution_architect`, avaliador fake, Jira de snapshot com as issues de `eval/seed`, usuário dev `carga` |

Cada rodada rodou este comando, na raiz do repo, contra um banco novo:

```sh
CARGA_DATABASE_URL=postgresql://<usuário>:<senha>@127.0.0.1:5432/<banco> uv run python scripts/carga.py --runs 200 --concurrency 20 --workers 2
```

O driver de R1 a R3 também passou `--work` com uma pasta de logs. A flag só muda onde ficam os logs da API e dos workers. O driver de R4 não passou `--work`, e o script usou uma pasta temporária.

## Como reproduzir

Use o Postgres de dev e um banco que você pode apagar:

1. Crie um banco vazio e descartável com `CREATE DATABASE <banco>;`.
2. Exporte a URL dele com `export CARGA_DATABASE_URL=postgresql://<usuário>:<senha>@127.0.0.1:5432/<banco>`.
3. Na raiz do repo, rode `uv run python scripts/carga.py --runs 200 --concurrency 20 --workers 2`.
4. Leia o resumo no fim da saída. Com código de saída 0, a última linha é `resultado: OK`. Com código 1, ela é `resultado: FALHOU:` seguida da lista do que falhou.
5. Apague o banco com `DROP DATABASE <banco> WITH (FORCE);`.

A linha `logs:` do resumo mostra a pasta com os logs da API e dos workers.

O script protege o ambiente de três jeitos:

- Ele recusa banco que já tem runs, antes de migrar. Uma sonda rodou o script duas vezes no mesmo banco. A segunda vez saiu com código 1 e a mensagem `o banco de CARGA_DATABASE_URL já tem runs; use um banco vazio e descartável`.
- Os processos da plataforma não herdam as variáveis `ATLASSIAN*`, `JIRA*`, `LLM*`, `ANTHROPIC*`, `PLATAFORMA*` e `DATABASE*` do ambiente.
- Ele derruba a API e os workers no fim. Depois de cada uma das rodadas R1 a R3, `Get-CimInstance Win32_Process` não achou nenhum processo vivo com `from plataforma.cli import app`. Depois de R4, o log registra que nenhum processo ficou vivo.

Nas rodadas R1 a R3, um driver fora do repo, no scratchpad da sessão, criou e apagou o banco. Ele criou um banco novo por rodada com `CREATE DATABASE` e passou a URL em `CARGA_DATABASE_URL`. No fim, apagou o banco com `DROP DATABASE <banco> WITH (FORCE)`. R4 e a conferência SQL usaram drivers próprios, também no scratchpad. Cada um criou um banco novo e o apagou no fim.

## O que ficou fora

A rodada com o workflow `issue_completa` não rodou, por três motivos:

- O critério de `started` contra `attempts` não vale para workflow. Cada aprovação devolve o pai à fila, e o novo claim soma 1 a `attempts`. O filho do passo nasce `running` com `attempts` 0, por `RunQueue.start_step`, e ganha um segundo `started` no `proceed`.
- Um passo executado duas vezes não cria filho novo, porque `start_step` é idempotente por pai e passo. O duplicado só apareceria nos eventos `node_finished` por nó e por tentativa. Esse critério ainda não existe.
- O driver precisaria aprovar 3 propostas de página por run, uma de cada passo gerador (`adr`, `diagramas` e `dr`). Cada aprovação é um `POST /api/v1/proposals/{id}/approve` com o `payload_hash` da proposta.

A rodada de workflow fica como pendência.
