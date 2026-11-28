# Evidência: teste de carga da fase 6 (unidade 6B)

Esta página registra o teste de carga de 2026-11-28. As rodadas usaram o `scripts/carga.py` do commit `4184a92`, que acrescenta o script à base `3043ed6`. A página atende o gate "Carga: 200 runs, zero erro, zero execução duplicada, números registrados" de [`docs/desenho/fase-6.md`](../../desenho/fase-6.md). As linhas da fase `6B carga` de `.audit/fase-6b.tsv` registram as decisões e as rodadas.

Nenhuma senha aparece aqui. A URL do banco aparece só como placeholder.

## A meta passou nas três rodadas

O item "Teste de carga" do desenho pede 200 runs, 20 concorrentes e 2 workers com o avaliador fake. A meta é zero erro e zero duplicado, e a latência é só registrada. Cada uma das três rodadas atingiu a meta:

- **200 runs.** Os 200 pedidos receberam 202, e os 200 runs terminaram `succeeded`.
- **20 concorrentes e 2 workers.** O comando usou `--concurrency 20` e `--workers 2`. Os dois workers terminaram runs.
- **Zero erro.** O script não achou nenhum problema. Ele procura pedido fora de 202, run que não terminou `succeeded`, run fora de status final no prazo de 600 s, run no banco além dos aceitos, linha de erro nos logs e processo que saiu antes do fim.
- **Zero duplicado.** Nenhum run executou duas vezes, pelo critério de [como o duplicado é medido](#como-o-duplicado-é-medido).
- **Latência registrada.** A tabela abaixo traz a fila e a execução. O desenho não fixa meta para elas.

### Números das três rodadas

Os números estão como o script imprimiu, com ponto decimal. Os runs por worker vêm das linhas `execução terminada` do log de cada worker. A última linha vem do driver que rodou o script.

| Medida | R1 | R2 | R3 |
| --- | --- | --- | --- |
| Pedidos aceitos com 202 | 200 | 200 | 200 |
| Tempo para enviar os pedidos | 1.828 s | 2.016 s | 1.859 s |
| Pedidos por segundo | 109.41 | 99.21 | 107.58 |
| POST p50 | 0.131 s | 0.144 s | 0.130 s |
| POST p95 | 0.243 s | 0.272 s | 0.260 s |
| Runs `succeeded` | 200 | 200 | 200 |
| Janela, do primeiro `created_at` ao último `finished_at` | 5.797 s | 6.099 s | 6.118 s |
| Vazão, em runs por segundo | 34.50 | 32.79 | 32.69 |
| Fila p50 (`started_at - created_at`) | 2.655 s | 2.578 s | 2.670 s |
| Fila p95 | 4.315 s | 4.393 s | 4.609 s |
| Execução p50 (`finished_at - started_at`) | 0.040 s | 0.043 s | 0.043 s |
| Execução p95 | 0.045 s | 0.055 s | 0.047 s |
| Runs terminados pelo `worker-1` | 99 | 98 | 99 |
| Runs terminados pelo `worker-2` | 101 | 102 | 101 |
| Erros HTTP | nenhum | nenhum | nenhum |
| Runs `failed` | nenhum | nenhum | nenhum |
| Runs fora de status final no prazo de 600 s | 0 | 0 | 0 |
| Linhas de erro nos logs | 0 | 0 | 0 |
| Processos que saíram antes do fim | nenhum | nenhum | nenhum |
| Runs duplicados | 0 | 0 | 0 |
| Respostas 429 | 0 | 0 | 0 |
| Linhas em `llm_usage` | 0 | 0 | 0 |
| Runs no banco | 200 | 200 | 200 |
| Resultado do script | `OK` | `OK` | `OK` |
| Código de saída e duração total | 0 em 20.5 s | 0 em 21.7 s | 0 em 21.9 s |

## Como o duplicado é medido

O script conta, por run, os eventos `started` e `succeeded` em `run_events` e compara a contagem com `runs.attempts`. Um run conta como duplicado quando vale qualquer uma destas condições:

- `started` maior que 1.
- `attempts` maior que 1.
- `started` diferente de `attempts`.
- `succeeded` diferente de 1 num run `succeeded`, ou diferente de 0 num run em outro status.

O critério pega uma segunda execução porque a fila emite `started` a cada claim. `RunQueue.claim`, em `src/plataforma/runs/queue.py`, soma 1 a `attempts` e aplica a transição `claim`. `EVENT_OF`, em `src/plataforma/runs/lifecycle.py`, liga `claim` ao evento `started`. O worker só executa run que reivindicou, então executar o mesmo run de novo exige outro claim. O run fica com `attempts` 2 e dois eventos `started`.

Nas três rodadas, o script imprimiu a mesma distribuição: `started` 1 em 200 runs, `attempts` 1 em 200 runs e `succeeded` 1 em 200 runs.

Uma sonda fora do repo prova que o critério dispara. Ela monta fatos de run à mão e passa cada um por `RunFacts.duplicated`, de `scripts/carga.py`. Os 9 casos deram o esperado:

- Contam como duplicado: `started` duas vezes, `attempts` 2 depois de requeue, `started` diferente de `attempts`, `succeeded` duas vezes, `succeeded` sem evento e `failed` com evento `succeeded`.
- Não contam: run limpo, `failed` limpo e `queued` dentro do prazo.

A mesma sonda monta um relatório com todos os problemas de uma vez. `Report.problems` listou os 8 tipos de problema.

## Orçamento: o fake não reserva nem grava uso

### Medido

O script liga a plataforma com `PLATAFORMA_EVALUATOR=fake`. Com o fake, a função `budget`, em `src/plataforma/runtime.py`, monta o `Budget` com reserva vazia. A reserva de cada run pendente vale zero. O fake não informa uso, e nada vai para `llm_usage`.

As três rodadas confirmam o efeito: 0 respostas 429 e 0 linhas em `llm_usage`. Nenhuma config mudou para a carga. O script só define variáveis de ambiente dos processos que lança, e `config/platform.toml` ficou como está na base `3043ed6`.

### Inferido do código e da config, não medido

Com o avaliador `llm`, a reserva sai de `config/platform.toml`. Os valores provisórios de `solution_architect` são `daily_usd` 20.0 e `reserve_usd` 0.5.

`Budget._refuse_over`, em `src/plataforma/budget.py`, recusa o pedido quando o gasto do dia mais `reserve_usd` × runs pendentes passa de `daily_usd`. Pendente quer dizer `queued`, `running` ou `waiting`. A contagem já inclui o pedido novo, porque `Budget.admit` roda na transação que acabou de pôr o run na fila.

Com gasto zero no dia, 40 pendentes reservam 20.0 e entram. O 41º pendente reservaria 20.5 e recebe 429 `budget_exceeded`. Com o avaliador `llm`, esta mesma rajada receberia 429 `budget_exceeded` depois do 40º run pendente. Com gasto do dia acima de zero, a recusa chega antes.

## Leitura dos números

Os números mostram por que a fila cresce:

- A execução com o fake leva cerca de 40 ms. O p50 ficou entre 0.040 s e 0.043 s.
- Os 200 pedidos entram em cerca de 2 s, entre 99.21 e 109.41 pedidos por segundo.
- Os 2 workers terminam entre 32.69 e 34.50 runs por segundo.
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

O driver das rodadas também passou `--work` com uma pasta de logs. A flag só muda onde ficam os logs da API e dos workers.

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
- Ele derruba a API e os workers no fim. Depois de cada rodada, `Get-CimInstance Win32_Process` não achou nenhum processo vivo com `from plataforma.cli import app`.

Nas rodadas desta página, um driver fora do repo, no scratchpad da sessão, criou e apagou o banco. Ele criou um banco novo por rodada com `CREATE DATABASE` e passou a URL em `CARGA_DATABASE_URL`. No fim, apagou o banco com `DROP DATABASE <banco> WITH (FORCE)`.

## O que ficou fora

A rodada com o workflow `issue_completa` não rodou, por três motivos:

- O critério de `started` contra `attempts` não vale para workflow. Cada aprovação devolve o pai à fila, e o novo claim soma 1 a `attempts`. O filho do passo nasce `running` com `attempts` 0, por `RunQueue.start_step`, e ganha um segundo `started` no `proceed`.
- Um passo executado duas vezes não cria filho novo, porque `start_step` é idempotente por pai e passo. O duplicado só apareceria nos eventos `node_finished` por nó e por tentativa. Esse critério ainda não existe.
- O driver precisaria aprovar 3 propostas de página por run, uma de cada passo gerador (`adr`, `diagramas` e `dr`). Cada aprovação é um `POST /api/v1/proposals/{id}/approve` com o `payload_hash` da proposta.

A rodada de workflow fica como pendência.
