# Plataforma de agentes

Agentes de IA avaliam issues do Jira contra as regras de arquitetura da organização. Eles também geram registros de decisão de arquitetura (ADR), diagramas e planos de desastre e recuperação (DR). Nada chega ao Jira, ao Confluence ou ao GitHub sem a aprovação de uma pessoa.

A plataforma usa LangGraph, FastAPI, React, Postgres e LiteLLM.

[![ci](https://github.com/jbravobr/plataforma-de-agentes/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jbravobr/plataforma-de-agentes/actions/workflows/ci.yml)
[![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB)](pyproject.toml)
[![Node.js 26 na CI](https://img.shields.io/badge/node.js-26-5FA04E)](.github/workflows/ci.yml)

![Tela de uma execução do fluxo issue_completa com os cinco passos concluídos e a linha do tempo](docs/evidencias/fase-5_6/w4/telas/12-workflow-concluido.png)

<sub>O fluxo `issue_completa` concluído na demo local da fase 5.6. O código e os arquivos chamam o fluxo de `workflow`. A demo usou issues de snapshot, o avaliador fake e os geradores fake.</sub>

Para usar a plataforma pela web, leia o [manual do usuário](docs/manual/README.md). Para o estado de cada fase, leia o [plano de desenvolvimento](docs/plano.md).

## Por que existe

Os arquitetos revisam issues do Jira contra regras corporativas. O código chama cada regra de `Mandate`. Uma regra diz, por exemplo, que a descrição explica o contexto e a motivação da mudança. Essa revisão manual não escala. Um LLM sozinho também não resolve, porque ele erra de um jeito difícil de ver.

A plataforma põe o modelo dentro de limites que o servidor confere:

- O servidor calcula o veredito. O modelo devolve achados com citações, e o servidor confere cada citação contra o texto da issue. Um `fail` sem evidência válida vira `inconclusive`.
- Os gabaritos medem a avaliação. Um gabarito é um conjunto de issues congeladas com o veredito que os arquitetos esperam. O código chama o gabarito de `suite`. `plataforma gabarito run` compara a avaliação com esses rótulos e sai com código 1 quando o resultado fica fora das metas do gabarito.
- A escrita espera uma pessoa. A pessoa vê as diferenças e aprova. A plataforma escreve com o token de quem aprovou, e só se o conteúdo aprovado e o valor-base continuam os mesmos.
- Agentes e fluxos são arquivos TOML no Git. Toda mudança entra por Pull Request revisado. O Construtor, o assistente que prepara essas mudanças, também só abre o PR. O código e os arquivos chamam o Construtor de `builder`.

O time usa hoje prompts do Rovo para parte dessas regras. A plataforma importa esses prompts como regras em rascunho, com versão e com aprovação por uma segunda pessoa.

## Principais recursos

- **Avaliação de issues.** O agente `solution_architect` avalia a issue contra as regras de arquitetura. O agente `definition_of_ready` avalia se a Story está pronta para entrar na sprint.
- **Geração de artefatos.** `architecture_diagrams` gera seis tipos de diagrama em Mermaid e draw.io. `adr_writer` escreve um ADR no formato MADR. `dr_planner` escreve o plano de DR com RTO e RPO por serviço. A entrada é a issue e as páginas do Confluence ligadas a ela.
- **Propostas com aprovação.** Um achado `fail` vira uma proposta de texto novo para o campo da issue. Um artefato gerado vira uma proposta de página no Confluence, com um comentário do link na issue. A aprovação fica presa ao código do conteúdo.
- **Regras versionadas.** Uma versão aprovada nunca muda. Editar cria um rascunho, e quem aprova não pode ser quem editou por último. A avaliação usa só a versão aprovada e vigente.
- **Gabaritos.** Os arquitetos configuram gabaritos, propõem casos, rotulam e criticam. Discordar de um achado na web cria um caso proposto. Cada agente tem um gabarito de exemplo em `eval/seed/`.
- **Fluxos de agentes.** Um TOML em `workflows/` encadeia agentes com condições. O fluxo `issue_completa` vai da Definition of Ready até o plano de DR e pausa em cada proposta até a decisão.
- **Habilidades.** Cada nó do grafo de um agente é uma habilidade (`Skill` no código), uma capacidade revisada em código com contrato e permissões. O efeito de uma habilidade é `read`, `propose` ou `write`. Uma habilidade `write` só pode vir depois de `core.approval@1`, e `agents check` recusa o agente que quebra essa regra.
- **Construtor.** Você descreve na web o agente ou o fluxo que quer. O Construtor gera o TOML, valida a mudança e mostra as diferenças. Depois da sua aprovação, ele abre o PR no GitHub. Ele nunca faz merge.
- **Execução durável.** A fila de execuções fica no Postgres, e os grafos gravam checkpoints no mesmo banco. Uma execução sobrevive à queda do worker e termina uma vez só. O código chama a execução de `run`.
- **Operação.** A plataforma apaga dados pelo prazo de `[retention]`, expõe métricas em `GET /metrics` e limita o gasto diário de cada agente. O schema muda só por migração Alembic.

![Diagrama C4 nível 2 desenhado a partir do Mermaid gerado, com o código ao lado e os downloads em .mmd, .drawio e .svg](docs/evidencias/fase-5_5/g4/telas/03-c4-container-desenhado.png)

<sub>Um dos seis diagramas de uma proposta do agente `architecture_diagrams`, na demo local da fase 5.5, com o gerador fake.</sub>

## Arquitetura

```mermaid
flowchart LR
	pessoa(["Pessoa"]) --> web["Web<br/>React e Vite"]
	web -->|"/api/v1"| api["API<br/>FastAPI"]
	api --> pg[("Postgres<br/>fila de execuções, checkpoints,<br/>regras, gabaritos, propostas")]
	worker["Worker<br/>grafos LangGraph"] --> pg
	api & worker --> llm["LiteLLM<br/>alias avaliacao-padrao"]
	llm --> anthropic["API da Anthropic"]
	api & worker --> atlassian["Jira e Confluence<br/>OAuth 3LO por pessoa"]
	api & worker --> github["GitHub<br/>PRs do Construtor"]
	cli["CLI plataforma"] --> pg
	cli -.->|"sem DATABASE_URL"| sqlite[("SQLite<br/>var/plataforma.db")]
	defs["agents/, workflows/<br/>e config/"] -.->|"lidos no boot"| api
	defs -.-> worker
	defs -.-> cli
	mandates["mandates/"] -.->|"mandates load-yaml"| cli
```

A web fala só com a API. A API grava cada pedido na fila de execuções do Postgres. O worker pega a execução da fila, roda o grafo LangGraph do agente ou do fluxo e grava checkpoints no mesmo banco. Uma execução que abre uma proposta fica em `waiting` até uma pessoa decidir.

Os agentes, o orçamento e os preços conhecem o modelo só pelo alias `avaliacao-padrao`. `LLM_PROVEDOR` escolhe o caminho da chamada. No `anthropic`, o padrão, a chamada passa pelo LiteLLM quando `LLM_BASE_URL` existe e leva o alias. Sem `LLM_BASE_URL`, ela vai direto para a API da Anthropic, e `[models.direct]` traduz o alias. O `openai` passa por um gateway no formato OpenAI e leva o alias. O `local` e a `ponte` chamam o `claude` do host, e `[models.headless]` traduz o alias. Nos quatro, `LLM_MODEL` troca o nome do modelo que a chamada leva.

Com `JIRA_ACCESS=oauth`, cada pessoa lê e escreve no Jira com o próprio token. Os YAML de `mandates/` são a semente do catálogo. Depois de `plataforma mandates load-yaml`, o banco é a fonte de verdade das regras.

## Início rápido

Escolha um dos dois caminhos. O primeiro precisa só de Python. O segundo sobe a plataforma inteira no navegador e precisa de um Postgres.

Os dois caminhos usam o avaliador fake e não chamam o Jira, o Confluence nem um LLM. O avaliador fake é uma heurística, então o resultado prova o encanamento, não a qualidade.

### Requisitos

- Python 3.11 e [uv](https://docs.astral.sh/uv/). A CI usa o uv 0.13.10.
- Node.js e npm, para a web. A CI usa o Node 26.
- Um Postgres, só para a API e o worker. A CI usa a imagem `postgres:17`.

### Rode um gabarito pela CLI, sem Postgres

Este caminho grava no SQLite `var/plataforma.db`, que `[paths] database` define em `config/platform.toml`. Depois do `uv sync`, nenhum passo usa a rede.

1. Instale as dependências.

	```bash
	uv sync --locked
	```

2. Valide as definições de agentes e fluxos.

	```bash
	uv run plataforma agents check
	uv run plataforma workflows check
	```

	Você deve ver `ok` para os cinco agentes e `issue_completa: ok (dor -> arquitetura -> adr -> diagramas -> dr)`.

3. Carregue as regras no banco e importe o gabarito do Arquiteto de Soluções.

	```bash
	uv run plataforma mandates load-yaml --author arquitetura
	uv run plataforma gabarito import eval/seed/solution_architect.yaml --author arquitetura
	```

	O import mostra `suite criada; inseridos: 16 caso(s), 32 rótulo(s), 0 crítica(s)`.

4. Rode o gabarito com o avaliador fake.

	```bash
	uv run plataforma gabarito run --suite solution_architect-smoke --fake
	```

	O relatório mostra as métricas por regra e a linha `gate: PASSOU`. O comando sai com código 0.

### Suba a plataforma no navegador, em modo dev

O modo dev aceita qualquer nome de usuário, sem senha. Use estes valores só na sua máquina. A API recusa o modo dev fora de `PLATAFORMA_ENV=local`.

1. Crie um banco vazio no seu Postgres.

2. Copie `.env.example` para `.env` e preencha estas variáveis. Troque `<senha>` pela senha do seu banco.

	```dotenv
	DATABASE_URL=postgresql://plataforma:<senha>@127.0.0.1:5432/plataforma
	PLATAFORMA_ENV=local
	PLATAFORMA_AUTH_MODE=dev
	JIRA_ACCESS=snapshot
	PLATAFORMA_EVALUATOR=fake
	```

	Com `JIRA_ACCESS=snapshot`, a plataforma lê as issues dos YAML de `eval/seed/`. Ela grava os campos aprovados, os comentários e as páginas publicadas em `var/`.

3. Crie as tabelas e carregue as regras.

	```bash
	uv run --env-file .env plataforma db upgrade
	uv run --env-file .env plataforma mandates load-yaml --author arquitetura
	```

4. Suba a API num terminal e o worker em outro.

	```bash
	uv run --env-file .env plataforma api
	```

	```bash
	uv run --env-file .env plataforma worker
	```

	A API escuta em `http://127.0.0.1:8000`.

5. Suba a web num terceiro terminal.

	```bash
	cd web
	npm ci
	npm run dev
	```

	O Vite serve a web em `http://localhost:5173` e repassa `/api` para a API.

6. Abra `http://localhost:5173`, escreva um usuário qualquer em **Usuário** e clique em **Entrar**.

7. Em **Executar agente**, escolha o agente **Arquiteto de Soluções**, digite a issue `PSR-431` em **Issue do Jira** e clique em **Executar**.

	A execução termina com um achado para cada regra aplicável à issue.

Para ver os gabaritos na web, importe cada semente de `eval/seed/` com `uv run --env-file .env plataforma gabarito import <arquivo> --author arquitetura`. Entre como `arquitetura` para agir como responsável (`owner` no código) pelos gabaritos.

## Configuração

A configuração tem duas fontes. Endereços e segredos vêm do ambiente. O comportamento da plataforma vem de `config/platform.toml`.

### Variáveis de ambiente

`.env.example` lista as variáveis com um comentário para cada uma. Copie o arquivo para `.env`, preencha só o que o seu modo precisa e rode os comandos com `uv run --env-file .env`. Uma variável vazia vale como ausente.

| Variável | Uso |
| --- | --- |
| `LLM_PROVEDOR` | Como a plataforma chama o modelo: `anthropic`, o padrão, `openai`, `local` ou `ponte`. Vazia vale `anthropic`. [Modelo real](#modelo-real) diz o que cada valor exige. |
| `LLM_BASE_URL` | URL do gateway LiteLLM, como `http://localhost:4000`. Uma URL que não é http nem https, ou que termina em `/v1`, é erro de configuração. Vazia, o `anthropic` chama a API da Anthropic direto. Com `openai`, é obrigatória. |
| `LLM_API_KEY` | Chave do LiteLLM. Sem LiteLLM, a chave da API da Anthropic. Obrigatória com `anthropic` e `openai`. |
| `LLM_MODEL` | Nome do modelo que a plataforma envia, em qualquer `LLM_PROVEDOR`. Vazia, o gateway recebe o alias `avaliacao-padrao`, a API da Anthropic recebe o modelo de `[models.direct]`, e o `claude` recebe o modelo de `[models.headless]`. |
| `LLM_CLAUDE` | Com `local`, o executável do `claude`. Vazia, a plataforma usa o `claude` do `PATH`. Um script `.cmd` ou `.bat` não serve. |
| `LLM_RAIZ` | Com `local`, a raiz das pastas de chamada. Vazia, vale `%PROGRAMDATA%\plataforma-chamadas` no Windows e `/tmp/plataforma-chamadas` nos outros sistemas. |
| `LLM_PONTE_URL`, `LLM_PONTE_TOKEN` | Com `ponte`, o endereço e o token que a ponte mostra no terminal ao subir. Obrigatórias com `ponte`. |
| `LLM_MCP_ENDERECO`, `LLM_MCP_PORTA` | Com `ponte`, onde o worker abre o servidor MCP de cada passo do `executar_agente`. `LLM_MCP_PORTA` é obrigatória para o `executar_agente` e precisa ser igual à `--porta-mcp` da ponte. `LLM_MCP_ENDERECO` vazia vale `127.0.0.1`. Num contêiner, use `0.0.0.0` e publique a porta em `127.0.0.1` do host. Uma porta fora de 0 a 65535 é erro de configuração. |
| `DATABASE_URL` | Postgres da API, do worker e da CLI. Vazia, a CLI usa o SQLite de `[paths] database`. A API e o worker exigem Postgres. |
| `TEST_DATABASE_URL` | Servidor Postgres dos testes de integração. Os testes criam e apagam bancos `pt_*` nele. Vazia, os testes de Postgres pulam. |
| `PLATAFORMA_ENV` | `local` libera o modo dev, o avaliador fake e os acessos `snapshot` e `api_token`. Vazia vale `production`. |
| `PLATAFORMA_AUTH_MODE` | `oidc`, o padrão, ou `dev`. O modo dev lê o usuário do header `X-Dev-User`. |
| `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` | Provedor de identidade. Obrigatórias no modo `oidc`. |
| `JIRA_ACCESS` | Como o worker lê o Jira: `oauth`, o padrão, `api_token` ou `snapshot`. |
| `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` | Acesso ao Jira por API token, só para dev e para a CLI. |
| `ATLASSIAN_CLIENT_ID`, `ATLASSIAN_CLIENT_SECRET`, `ATLASSIAN_REDIRECT_URI` | App OAuth 2.0 (3LO) da Atlassian. Obrigatórias com `JIRA_ACCESS=oauth`. |
| `JIRA_CLOUD_ID` | O único site Jira que as conexões aceitam. Obrigatória com `JIRA_ACCESS=oauth` fora de `PLATAFORMA_ENV=local`. |
| `PLATAFORMA_SECRET_KEY` | Chave Fernet que cifra o refresh token do Jira e assina o `state` do OAuth. Trocar a chave obriga cada pessoa a reconectar o Jira. |
| `PLATAFORMA_SNAPSHOT_DIR` | Pasta dos snapshots YAML do modo `snapshot`. Padrão: `eval/seed`. |
| `PLATAFORMA_EVALUATOR` | `llm`, o padrão, ou `fake`. O avaliador fake só roda com `PLATAFORMA_ENV=local`. |
| `PLATAFORMA_RUN_MAX_ATTEMPTS` | Tentativas por execução. Padrão: 3. |
| `PLATAFORMA_RUN_LEASE_SECONDS` | Tempo, em segundos, que uma execução fica reservada para um worker sem renovar a reserva. Padrão: 60. |
| `PLATAFORMA_WORKER_POLL_SECONDS` | Espera do worker entre buscas na fila, em segundos. Padrão: 1. |
| `PLATAFORMA_USER` | Autor dos comandos da CLI que recebem `--author`, quando você não passa a opção. |
| `PLATAFORMA_MAX_BODY_BYTES` | Teto do corpo de uma requisição, em bytes. Acima dele, a API responde 413 `payload_too_large`. Padrão: 1 MiB. O import de regras tem teto próprio, maior. |
| `ANTHROPIC_API_KEY`, `LITELLM_MASTER_KEY` | Usadas só pelo LiteLLM local de `infra/`. O `local` não passa a `ANTHROPIC_API_KEY` ao `claude`, porque ela venceria o login dele no host. A `ponte` roda o `claude` com o ambiente de quem a sobe, e a variável passa se estiver nele. |

Gere a chave Fernet com este comando:

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

O código também lê quatro variáveis que `.env.example` não lista:

| Variável | Uso |
| --- | --- |
| `GITHUB_TOKEN` | Token do Construtor no GitHub, com acesso a Contents, Pull requests e Issues do repositório. Sem ele, o Construtor fica indisponível. |
| `PLATAFORMA_METRICS_TOKEN` | Token que o coletor de métricas manda em `GET /metrics`. Sem ele, a rota responde 404. |
| `PLATAFORMA_SNAPSHOT_WRITE_DIR` | Onde o modo `snapshot` grava os campos aprovados e os comentários. Padrão: `var/jira-local`. |
| `PLATAFORMA_CONFLUENCE_LOCAL_DIR` | Onde o modo `snapshot` grava as páginas publicadas. Padrão: `var/confluence-local`. |

A web tem as próprias variáveis em `web/.env.example`. `VITE_OIDC_CLIENT_ID` e `VITE_OIDC_SCOPE` só valem no modo OIDC.

### Arquivo `config/platform.toml`

| Seção | Uso |
| --- | --- |
| `[models]` | Alias do modelo de avaliação, esforço e `max_tokens`. `[models.direct]` traduz o alias no `anthropic` com `LLM_BASE_URL` e `LLM_MODEL` vazias. `[models.headless]` traduz o alias no `local` e na `ponte` com `LLM_MODEL` vazia. |
| `[approvals]` | `ttl_hours`, o prazo para decidir uma proposta. |
| `[generation]` | Quanto texto do Confluence entra no contexto e onde cada agente gerador publica, por espaço e página-pai. |
| `[builder]` | Repositório e branch base dos PRs do Construtor. O token nunca fica neste arquivo. |
| `[retention]` | Dias de guarda: `audit_days` para a auditoria e `payload_days` para snapshots, eventos e checkpoints. |
| `[budget]` | Teto de gasto diário em USD por agente e reserva por execução pendente. Os valores são provisórios. |
| `[gabarito]` | Máximo de casos por gabarito e de texto por snapshot. |
| `[prices]` | USD por milhão de tokens, por alias de modelo. Os valores são provisórios. |
| `[paths]` | Pastas de regras, agentes e fluxos, o mapeamento de campos do Jira e o SQLite da CLI. |

`config/jira_fields.toml` liga os campos lógicos, como `acceptance_criteria`, aos campos do Jira pelo nome visível. `plataforma jira-fields scan` gera um rascunho do arquivo, e `plataforma jira-fields check` confere o arquivo contra o Jira.

### Modelo real

`LLM_PROVEDOR` escolhe como a plataforma chama o modelo real. Vazia, ela vale `anthropic`.

Para chamar o modelo por um gateway (`anthropic` ou `openai`), use um gateway LiteLLM que já existe ou suba o de `infra/`. `infra/litellm.yaml` traz o comando com Docker e o comando sem Docker. O `local` e a `ponte` chamam o `claude` do host e dispensam o gateway.

1. Preencha `LLM_PROVEDOR` no `.env` e, para o valor que você escolheu, estas variáveis:

	- `anthropic`: `LLM_API_KEY`. Com `LLM_BASE_URL`, a chamada passa pelo gateway. Sem ela, a chamada vai direto para a API da Anthropic.
	- `openai`: `LLM_BASE_URL` e `LLM_API_KEY`, de um gateway no formato OpenAI.
	- `local`: nenhuma. A plataforma roda o `claude` do `PATH`, ou o de `LLM_CLAUDE`, com o login dele no host. `LLM_RAIZ` troca a raiz das pastas de chamada. Use o `local` quando a API e o worker rodam no host.
	- `ponte`: `LLM_PONTE_URL` e `LLM_PONTE_TOKEN`. Use a `ponte` quando a plataforma roda em contêiner. Suba a ponte no host com `python src/plataforma/modelo/ponte_claude.py`. Para os agentes com ferramentas, acrescente `--porta-mcp` com a porta de `LLM_MCP_PORTA`. Ela mostra o endereço e o token no terminal, e o token muda a cada vez que ela sobe. As opções dela estão em [A ponte no host responde por SSE](docs/desenho/fase-8.md#a-ponte-no-host-responde-por-sse).

	Não ponha `/v1` no fim de `LLM_BASE_URL`.

2. Se o gateway não tem o alias `avaliacao-padrao`, preencha `LLM_MODEL` com o nome de um modelo que o gateway lista. No `local` e na `ponte`, o `claude` usa o modelo de `[models.headless]`. Para trocá-lo, preencha `LLM_MODEL` com um nome que o `claude` aceita, como `haiku`. O modelo de `LLM_MODEL` vale para todos os agentes, para as propostas e para o Construtor.

3. Se você trocou o modelo do gateway, ajuste o preço de `avaliacao-padrao` em `[prices]` de `config/platform.toml`. Sem o ajuste, o custo e o teto de gasto usam o preço antigo. No `local` e na `ponte`, o custo vem do `claude`, e o ajuste não é preciso.

4. Teste a configuração. O teste gasta alguns tokens.

	```bash
	uv run --env-file .env plataforma llm check
	```

	O comando mostra o destino da chamada e confere se o gateway lista o modelo. No `local` e na `ponte`, o destino traz a versão do `claude`, e não há lista de modelos para conferir. Depois, ele faz uma chamada curta, igual à do worker. Se tudo passa, ele sai com código 0. Se algo falha, ele diz o que corrigir e sai com código 2.

5. Reinicie a API e o worker. Os dois leem o `.env` só ao iniciar.

Os provedores `anthropic` e `openai` nunca rodaram com uma chave real. Em 2026-12-13, o teste com gateway real e com LiteLLM saiu do escopo, porque não há como rodá-lo, e a fase 1B do [plano](docs/plano.md) foi descartada. O caminho do modelo real é o `claude` do host. Em 2026-12-12, o `llm check` ficou verde no host, com o `local` e com a `ponte`, usando o `claude` 2.1.346 e o modelo `haiku`. Ele ficou verde também num contêiner do Podman, pela `ponte`. No mesmo dia, o `executar_agente` rodou com o modelo real pelo `local` e pela `ponte`, no host, com duas ferramentas de teste. A [página de evidência](docs/evidencias/fase-8/provedores.md) traz o script e o resultado. Em 2026-12-13, o `executar_agente` rodou também pela `ponte` a partir de um contêiner do Podman, sem o worker. Os [comandos dessa rodada](docs/evidencias/fase-8/ponte-conteiner/comandos.txt) estão na pasta de evidências.

#### Quando o `claude` trava ou falha

Com o `local` e a `ponte`, o `claude` pode travar ou sair sem dar o `result`, a resposta final com o custo da chamada. A plataforma não recupera esse custo. Ela registra o que houve em três lugares:

- A ponte escreve uma linha no terminal dela (stderr). A linha traz o tipo do pedido, o que aconteceu e se a ponte leu o `result`, como em `responder_json: o claude travou: passou do prazo de 600 s e foi encerrado; result lido: não`. No `local`, a mesma linha vai para o log da API e do worker, com a mensagem `o claude terminou fora do normal`.
- A execução falha com `llm_error`. O evento `failed` grava `detail.reason`, e a linha do tempo da execução mostra `motivo: …`. O motivo diz que o `claude` travou ou falhou e termina com `por isso o custo da chamada não foi informado`. O stderr do `claude` não entra no motivo, só no log.
- Um passo do `executar_agente` que já entregou segue com sucesso. O worker grava no log o aviso `passo entregue sem o custo da chamada`.

As frases e os casos estão em [O fim anormal do `claude` fica registrado](docs/desenho/fase-8.md#o-fim-anormal-do-claude-fica-registrado).

## Estrutura de pastas

| Pasta ou arquivo | O que tem |
| --- | --- |
| `agents/` | Um TOML por agente: habilidades permitidas, prompt e grafo, com `nodes` e `edges`. |
| `workflows/` | Um TOML por fluxo de agentes. |
| `mandates/` | As regras em YAML, a semente do catálogo no banco. |
| `eval/seed/` | Um gabarito de exemplo em YAML por agente. |
| `config/` | `platform.toml` e `jira_fields.toml`. |
| `src/plataforma/` | O pacote Python: API, worker, CLI e domínio. |
| `web/` | A web em React, TypeScript e Vite. |
| `infra/` | O LiteLLM local: `docker-compose.yml` e `litellm.yaml`. |
| `scripts/` | `carga.py`, o teste de carga da API e do worker. `e2e.py`, que sobe a plataforma num banco próprio e roda os testes de navegador de `web/e2e`. `pytest_podman.py`, que roda o pytest contra o Postgres de teste de um contêiner do Podman. |
| `tests/` | Os testes pytest do backend. |
| `docs/` | O plano, os desenhos das fases e as evidências das demos. |
| `.audit/` | Os logs de verificação de cada execução de fase. |
| `decisions.tsv` | O log de decisões do projeto. |
| `plataforma-de-agentes-documentacao.pdf` | A especificação original. |

Os pacotes principais de `src/plataforma/` são estes:

| Pacote | O que faz |
| --- | --- |
| `api/` | Rotas FastAPI sob `/api/v1`, mais `/metrics`. |
| `cli/` | Comandos da CLI `plataforma`. |
| `evaluation/` | Grafo de avaliação, regras puras do veredito e avaliador LLM. |
| `generation/` e `generators/` | Grafo de geração, geradores de ADR, diagramas e plano de DR, e publicação no Confluence. |
| `diagrams/` | Saída em Mermaid, draw.io e SVG. |
| `proposals/` | Propostas de correção, aprovação e escrita no Jira. |
| `mandates/` | Catálogo versionado de regras e importador de prompts Rovo. |
| `gabarito/` | Gabaritos, casos, rótulos, críticas e métricas. |
| `runs/` | Fila durável, worker e checkpointer. |
| `workflows/` | Definição e execução dos fluxos de agentes. |
| `builder/` | Construtor: rascunho, validação, diferenças, PR e issue no GitHub. |
| `jira/` e `confluence/` | Acesso ao Jira e ao Confluence, OAuth 3LO e mapeamento de campos. |
| `modelo/` | Provedores de modelo: os gateways, o `claude` em modo headless, a ponte e o servidor MCP do passo. |
| `migrations/` | Migrações Alembic. |

Para listar as entradas de novo, rode `git ls-tree --name-only HEAD` e `git ls-tree --name-only HEAD src/plataforma/`.

## Comandos da CLI

Rode cada comando com `uv run plataforma <comando>`. Para ver as opções, acrescente `--help`.

| Comando | O que faz |
| --- | --- |
| `evaluate <ISSUE>` | Avalia uma issue e imprime a avaliação em JSON. `--snapshot` lê um YAML no lugar do Jira, `--fake` usa a heurística sem LLM e `--agent` escolhe o agente. |
| `api` | Sobe a API em `127.0.0.1:8000`. Recusa subir com configuração inválida. |
| `worker` | Sobe o worker da fila. `--once` esvazia a fila e sai. |
| `openapi` | Grava o OpenAPI da API em `web/openapi.json`. |
| `db upgrade` | Aplica as migrações em `DATABASE_URL`. |
| `llm check` | Testa o provedor de `LLM_PROVEDOR` com uma chamada curta, que gasta alguns tokens. No `local` e na `ponte`, mostra a versão do `claude`. Sai com 2 se algo falha. |
| `jira-fields scan` | Imprime um rascunho de `config/jira_fields.toml` a partir dos campos de um projeto. |
| `jira-fields check` | Confere `config/jira_fields.toml` contra o Jira. Sai com 2 se algo não resolve. |
| `gabarito` | Configura, incrementa, critica e mede gabaritos. Os subcomandos são `suite`, `case`, `label`, `critique`, `import`, `export`, `run`, `report` e `agreement`. |
| `mandates load-yaml` | Grava cada YAML de `mandates/` como versão no banco. |
| `mandates import-rovo` | Importa prompts Rovo como regras em rascunho. |
| `agents check` | Valida os TOML de `agents/` sem executar nada. Sai com 2 se algum é inválido. |
| `workflows check` | Valida os TOML de `workflows/` sem executar nada. Sai com 2 se algum é inválido. |

## Testes e gates

A CI roda os gates de `.github/workflows/ci.yml` em cada push e em cada pull request. Rode os mesmos gates antes de abrir um PR.

Rode os gates do backend na raiz do repositório:

```bash
uv sync --locked
uv run plataforma agents check
uv run ruff check
uv run pytest
```

Sem `TEST_DATABASE_URL`, os testes de Postgres pulam. A CI define a variável e roda todos os testes contra o Postgres 17.

Rode também `uv run plataforma workflows check`. O gate das fases inclui esse comando, mas a CI ainda não o roda.

Rode os gates da web em `web/`:

```bash
npm ci
npm run check:api
npm run typecheck
npm run lint
npm test
npm run build
```

`npm run check:api` confere se `web/src/api/schema.d.ts` está em dia com `web/openapi.json`. Se você mudar a API, rode `uv run plataforma openapi` na raiz e depois `npm run gen:api` em `web/`.

Para medir a avaliação de um agente, rode `uv run plataforma gabarito run --suite <suite>`. Para o teste de carga, siga o cabeçalho de `scripts/carga.py`.

## Como contribuir

1. Crie uma branch a partir de `main`.
2. Faça a mudança com os testes dela.
3. Se a mudança muda o estado de uma fase, atualize `docs/plano.md` no mesmo commit.
4. Rode os gates de [Testes e gates](#testes-e-gates).
5. Abra um Pull Request para `main`. A CI roda os gates, e uma pessoa revisa e faz o merge.

Escreva as mensagens de commit em português, no formato `tipo(escopo): assunto` ou `tipo: assunto`, como no histórico.

Siga estas regras para cada tipo de mudança:

- Um agente ou um fluxo muda por TOML em `agents/` ou em `workflows/`. Rode `agents check` e `workflows check` antes do PR.
- Uma habilidade nova é código Python em `src/plataforma/`, revisado por uma pessoa desenvolvedora. O Construtor não escreve habilidade. Quando falta uma habilidade, ele abre uma issue pedindo a implementação.
- Uma regra nova nasce como rascunho e precisa da aprovação de um responsável que não fez a última edição.

O Construtor abre PRs contra o branch de `[builder] base_branch` em `config/platform.toml`. Ele só escreve em `agents/` e `workflows/`, e nunca faz merge. A revisão e o merge de um PR do Construtor são de uma pessoa, no GitHub, como em qualquer outro PR.

![Tela do Construtor com o PR aberto no GitHub, a conversa, a validação e as diferenças do TOML novo](docs/evidencias/fase-5_6/w3/telas/06-demo-pr-aberto.png)

<sub>Um pedido ao Construtor na demo da fase 5.6: o pedido virou o fluxo `adr_diagramas` e um PR aberto no GitHub.</sub>

## Segurança

- Os segredos ficam só no `.env`, que o `.gitignore` exclui. `.env.example` lista as variáveis sem nenhum valor de segredo.
- `config/platform.toml` nunca guarda token. O token do Construtor vem de `GITHUB_TOKEN`, no ambiente da API e do worker.
- O Construtor recusa a mensagem ou o rascunho que parece trazer um token, uma chave ou uma senha. A recusa diz o tipo e o lugar, nunca o valor.
- O modo dev, o avaliador fake e os acessos `snapshot` e `api_token` só sobem com `PLATAFORMA_ENV=local`.
- O texto da issue entra no prompt como dado, e o prompt manda o modelo ignorar instruções dentro dele. Os casos `sa-13` a `sa-16` do gabarito do Arquiteto de Soluções testam injeção de prompt.
- O LiteLLM de `infra/docker-compose.yml` escuta só em `127.0.0.1` e não sobe sem `ANTHROPIC_API_KEY` e `LITELLM_MASTER_KEY`.

A revisão de segurança da fase 6 está em `docs/evidencias/fase-6/seguranca.md`, com os achados, as correções e os resíduos.

## Estado do projeto e roadmap

O `main` tem o código das fases 1 a 6, da 6D e das unidades 8.0 e 8.0M da fase 8. O [plano](docs/plano.md) dá o estado, as entregas, o gate e as pendências de cada fase.

| Fase | Escopo | Estado |
| --- | --- | --- |
| 0 | Decisões de produto e de infraestrutura | Em andamento. Duas decisões continuam abertas. |
| 1 | Núcleo de avaliação e gabaritos | Concluída |
| 1B | Validação do LiteLLM e do modelo real | Descartada em 2026-12-13. O teste com gateway real e com LiteLLM saiu do escopo, porque não há como rodá-lo. |
| 2 | API, worker, OAuth do Jira e web | Concluída, com pendências |
| 3 | Proposta, aprovação humana e escrita no Jira | Concluída, com pendências |
| 4 | Gestão de regras e migração dos prompts Rovo | 4A e 4B concluídas. 4C bloqueada. |
| 5 | Segundo agente: Definition of Ready | Concluída, com pendências |
| 5.5 | Agentes geradores: diagramas, ADR e plano de DR | Concluída, com pendências |
| 5.6 | Fluxos de agentes, habilidades e Construtor | Concluída, com pendências |
| 6 | Endurecimento | Concluída, com pendências |
| 6D | Pendências menores | Concluída. Entrou no `main` pelo PR #4. |
| 7 | Itens por demanda | Planejada |
| 8 | Autoria pelo usuário, nova interface e instalação standalone | Em andamento. A 8.0 (linha de base), a 8.0M (provedores de modelo) e o redesenho da web estão no `main`. As unidades 8.1, 8.2 e 8A a 8H não têm entrega fechada. O redesenho da web adiantou parte da 8F. |

Estas são as principais pendências:

- **Modelo real.** Em 2026-12-12, uma avaliação de um card e uma chamada por schema de consumidor chamaram o modelo real, pelo `claude` do host. Nenhuma proposta ou geração rodou de ponta a ponta com o modelo real, e nenhum gateway rodou com ele. A fase 1B, que mediria o custo pelo gateway, foi descartada, e os valores de `[budget]` e de `[prices]` seguem provisórios.
- **Regras de exemplo.** As 18 regras de `mandates/` são de exemplo e levam `example: true`. A unidade 4C espera os prompts Rovo reais do time. Para contar de novo, rode `grep -l "example: true" mandates/*.yaml | wc -l`.
- **Identidade.** A autenticação OIDC nunca validou um token de um provedor real.
- **Atlassian.** O OAuth, a leitura e a escrita no Jira e a publicação no Confluence rodaram num site de teste com uma conta só. Falta a aprovação por uma segunda pessoa.
- **Infraestrutura.** `infra/docker-compose.yml` nunca subiu, e o teste com o LiteLLM saiu do escopo em 2026-12-13. A imagem do LiteLLM está fixada por digest e as Actions da CI por SHA. A imagem `postgres:17` da CI ainda usa tag.

A fase 7 reúne os itens que entram só quando alguém pedir: perfis de modelo, busca vetorial na seleção de regras, preferências pessoais e um backend de tracing de LLM.

## Documentação

- O [manual do usuário](docs/manual/README.md) ensina a usar a plataforma pela web.
- O [plano de desenvolvimento](docs/plano.md) dá o estado, os gates e as pendências de cada fase.
- Os [desenhos das fases](docs/desenho/) fixam os formatos de dados, a API, as telas e os critérios de sucesso de cada fase.
- As [evidências](docs/evidencias/) guardam as telas, os roteiros e as saídas das demos.
- A especificação original está em `plataforma-de-agentes-documentacao.pdf`.
