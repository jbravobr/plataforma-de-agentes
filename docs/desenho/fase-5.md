# Desenho — Fase 5: segundo agente (Definition of Ready)

Este desenho usa os nomes que a interface mostra. O código chama a regra de `Mandate`, a execução de `run`, o gabarito de `suite`, o fluxo de `workflow` e o responsável de `owner`. A tabela completa está em [Nomes no código](../manual/referencia.md#nomes-no-código).

Objetivo: a plataforma roda mais de um agente. Cada agente é definido por um TOML, carregado por um registry e montado por uma factory. O segundo agente, `definition_of_ready`, avalia se uma Story está pronta para entrar na sprint, com regras e gabarito próprios. Decisão do usuário em 2026-11-27.

Base: fase 4 na branch `fase-4/mandates`. Hoje `src/plataforma/agents.py` tem um dicionário fixo com `solution_architect`, e toda regra aprovada e vigente entra em toda avaliação.

## Decisões fixas

- TOML de agente em `agents/<id>.toml`, validado por Pydantic (`AgentDefinition`, frozen, extra=forbid):
  ```toml
  id = "definition_of_ready"
  name = "Definition of Ready"
  description = "Avalia se a Story está pronta para a sprint."
  flow = "evaluation"            # template de fluxo; único valor nesta fase
  input = "issue"                # esquema de entrada; único valor nesta fase (issue_key)
  proposals = true               # se oferece "Propor correção" (fase 3)
  suite = "definition_of_ready-smoke"   # gabarito padrão do agente

  [model]
  alias = "avaliacao-padrao"     # opcional; padrão do platform.toml
  effort = "medium"              # opcional

  [prompt]
  role = "Você revisa Stories antes do planejamento da sprint..."   # papel no system prompt
  ```
  O formato é fechado: `flow` e `input` são `Literal` com um valor só agora. Novo template = novo valor + código na factory, não string livre.
- Registry: `AgentRegistry.load(dir)` lê todos os TOML, recusa id duplicado, id diferente do nome do arquivo, `suite` inexistente só como aviso (o gabarito pode ser criado depois). `GET /agents` e o worker leem do registry. O `solution_architect` vira `agents/solution_architect.toml` e sai de `agents.py`.
- Factory: `build_agent_graph(definition, ...)` escolhe o template por `flow` (tabela `FLOWS: dict[Flow, builder]`) e injeta papel do prompt, alias e effort no avaliador. O grafo `evaluation` é o de hoje.
- Ligação regra ↔ agente: a regra ganha `agents: list[str]` (obrigatório e não vazio no `submit`; rascunho pode ficar vazio). A avaliação de um agente só considera regras aprovadas e vigentes cujo `agents` contém o id dele. Migração `0006` adiciona a coluna e preenche `["solution_architect"]` nas regras existentes; `load-yaml` lê o campo (padrão `solution_architect` para YAML sem ele, para os arquivos atuais); o importador Rovo recebe `--agent` (padrão `solution_architect`). Na web, o formulário da regra escolhe os agentes pela lista do registry. Explícito na regra em vez de padrão de id no TOML: a pessoa que aprova a regra vê a qual agente ela vale.
- Validação: `plataforma agents check [dir]` valida todos os TOML (schema, ids, templates conhecidos, alias resolvível pelo `platform.toml`) e sai com código ≠ 0 em erro, com mensagem por arquivo e campo. Um teste roda a CLI contra `agents/` do repo e contra um TOML inválido. O fluxo de trabalho `.github/workflows/ci.yml`, do GitHub Actions, roda `uv run plataforma agents check`, `uv run ruff check`, `uv run pytest` (com serviço Postgres 17) e os gates da web. Não há remoto configurado, então o fluxo de trabalho é escrito e validado só como YAML; rodar no GitHub fica como pendência.
- Avaliador fake: hoje decide por campo (`HEURISTICS[field]`), e duas regras sobre o mesmo campo dariam o mesmo veredito. As pistas do fake passam a ser por regra, num mapa de teste/local (`HEURISTICS_BY_MANDATE`, com o mapa por campo como padrão). Só existe para provar o encanamento.
- Prompt do LLM: o system prompt atual ganha o `role` do agente; `prompt_version` passa a incluir o id do agente (ex.: `definition_of_ready@v1`), para a execução do gabarito separar versões por agente.

## Regras iniciais do Definition of Ready (YAML em `mandates/`, `agents: [definition_of_ready]`, escopo PSR/Story, `example: true` — são de exemplo até o time validar)

| id | regra | campo | severidade |
| --- | --- | --- | --- |
| DOR-001 | Critérios de aceite existem e cada um é verificável (resultado observável, sem termo vago). | acceptance_criteria | mandatory |
| DOR-002 | A descrição diz quem se beneficia e o valor esperado. | description | mandatory |
| DOR-003 | Dependências externas estão declaradas, ou a descrição diz explicitamente que não há. | description | mandatory |
| DOR-004 | O título descreve um resultado, não só uma tarefa técnica. | summary | guidance |

## Gabarito

Gabarito `definition_of_ready-smoke` em `eval/seed/definition_of_ready.yaml`, mesmo formato da semente atual, 12 casos escritos à mão (Stories prontas e não prontas, incluindo empate de regras no mesmo campo: DOR-002 passa e DOR-003 falha na mesma descrição), rótulos do autor `seed`, responsáveis `arquitetura`, metas iguais às do `solution_architect-smoke`. Os snapshots também viram issues no site Jira de teste (projeto PSR) na demo, se o ambiente OAuth estiver disponível; senão, snapshot.

## Unidades e ordem

- 5A (backend): `AgentDefinition` + registry + factory + `agents check`; `solution_architect` em TOML sem mudar comportamento (gate `solution_architect-smoke` continua passando); `Mandate.agents` + migração 0006 + filtro por agente em avaliação, gabarito, propostas e catálogo; fake por regra; regras DOR e semente do gabarito; fluxo de trabalho de CI; OpenAPI.
- 5B (web, depois da 5A): escolher o agente em "Executar agente" (já lista `/agents`), agentes na regra (formulário, lista, filtro), gabarito por agente; demo.

## Critérios de sucesso (gate)

- `uv run pytest`, `uv run ruff check`, `uv run plataforma agents check` e os gates da web verdes.
- Testes que provam:
  - `definition_of_ready` roda de ponta a ponta (API → worker → avaliação → proposta) definido só pelo TOML dele e pelas regras ligadas a ele;
  - `solution_architect` carrega pelo registry e o gate do gabarito `solution_architect-smoke` passa como antes;
  - uma regra só entra na avaliação do agente listado em `agents`; regra sem agente não passa no `submit`;
  - `agents check` recusa TOML inválido (campo desconhecido, `flow` desconhecido, id duplicado, id ≠ arquivo) com mensagem que aponta o arquivo e o campo;
  - o gate do gabarito `definition_of_ready-smoke` passa com o avaliador fake;
  - o fake distingue duas regras no mesmo campo.
- Demo no navegador: executar o `definition_of_ready` numa Story, ver os achados DOR-*, propor correção de um, aprovar; executar os dois gabaritos e ver os dois relatórios; criar uma regra nova para o DoR e vê-la entrar só na avaliação dele.
