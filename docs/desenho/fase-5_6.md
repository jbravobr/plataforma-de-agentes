# Desenho — Fase 5.6: workflows de agentes, Skills e Builder

Objetivo: as pessoas constroem, sem escrever código, (1) workflows que encadeiam agentes a partir de um input inicial, (2) agentes compostos por Skills aprovadas e (3) pedem tudo isso ao Builder, que prepara a mudança e abre um Pull Request. Nada entra em produção sem revisão humana e merge.

Decisões do usuário (2026-11-27): definições vivem no Git e entram por PR, como a especificação (seções 10, 11, 21 e 22); workflows são sequências com condições.

Base: fase 5.5 (`fase-5_5/agentes-geradores`). Hoje um agente é um TOML com `flow` fixo (`evaluation` | `generation`); a especificação pede `workflow.nodes`/`workflow.edges` com nós do registry. Esta fase corrige esse desvio.

## Peças

1. Skills (catálogo de capacidades revisadas em código)
   - Uma Skill é uma função Python registrada com contrato: id versionado (`jira.issue.read@1`), propósito, responsável, entrada e saída (modelos Pydantic), efeito externo (`read` | `propose` | `write`), escopos/permissões exigidos, e se exige aprovação humana (toda Skill `write` exige). Registry em código: `SKILLS: dict[SkillId, SkillSpec]`.
   - As capacidades que já existem viram Skills sem mudar comportamento: `jira.issue.read`, `confluence.context.read`, `mandates.evaluate`, `jira.issue.propose_update`, `artifact.generate.<tipo>`, `confluence.page.propose_publish`, `core.approval`, `core.persist_result`.
   - `GET /skills` lista o catálogo (para a web e para o Builder). Skill nova = código + PR revisado por pessoa desenvolvedora (o Builder só prepara a solicitação de implementação).
2. Agente declarativo (o TOML da especificação, seção 11)
   - `[agent]` (id, versão, nome, propósito), `[model]`, `[permissions]` (projetos, campos lidos/escritos, Skills permitidas), `[prompt]`, `[workflow]` com `entrypoint`, `nodes = { nome = "skill.id" }` e `edges` (simples ou `{ conditional = "<roteador registrado>", paths = {...} }`).
   - Factory valida: toda Skill existe e está em `permissions`; todo nó alcançável do entrypoint; todo caminho termina em `END`; sem ciclo (nesta fase); Skill `write` só depois de `core.approval`; tipos de saída de um nó compatíveis com a entrada do seguinte. `agents check` faz o mesmo sem executar nada.
   - `flow = "evaluation"` e `"generation"` viram TOMLs de exemplo expandidos (os agentes atuais reescritos com `nodes`/`edges`), com o mesmo comportamento: os gates das suites de todos os agentes continuam passando.
3. Workflows de agentes (requisito novo, além da especificação)
   - `workflows/<id>.toml`: id, versão, nome, `input` (esquema do input inicial; nesta fase `issue_key` + opções), `steps` em ordem. Cada passo: `agent`, `options`, `when` (condição sobre resultados anteriores, linguagem fechada: `step.<id>.overall in [pass]`, `step.<id>.status == applied`, `always`), `on_fail` (`stop` | `continue`), `inputs` (quais artefatos de passos anteriores entram no contexto do agente).
   - Execução: um run de workflow é um grafo LangGraph pai cujos passos são os grafos dos agentes como subgrafos, com o mesmo checkpointer; cada passo vira um run filho ligado ao pai (rastreável na web). Passos que abrem proposta pausam o workflow até a decisão (interrupt do pai); rejeição/expiração segue `on_fail`.
   - Artefatos de passos anteriores entram no contexto do próximo como páginas de contexto sintéticas (mesmo formato `ContextPage`), com limite de tamanho.
   - Orçamento, idempotência e retomada valem para o workflow inteiro (um passo concluído não roda de novo na retomada).
4. Builder (seções 10 e 22)
   - Conversa na web: a pessoa descreve a necessidade; o Builder (LLM com acesso só de leitura ao catálogo: agentes, Skills, workflows, regras) recomenda alterar ou criar um agente ou workflow, ou informa a Skill que falta.
   - Gera a mudança como arquivos TOML (nunca código Python), valida com o mesmo `agents check`/`workflows check`, e mostra o diff contra o commit-base e o resultado da validação.
   - Pessoa aprova (aprovação presa ao hash do diff, como as propostas) → a plataforma cria a branch `builder/<id>` e abre o PR no GitHub com descrição gerada (pedido, recomendação, validação). Nunca faz merge. Status do PR acompanhado na web.
   - Skill inexistente → o Builder gera uma "solicitação de implementação" (issue no GitHub) em vez de PR.
   - Credencial: GitHub App instalado só no repositório (preferido) ou token fine-grained (Contents + Pull requests + Issues), em variável de ambiente; o Builder recusa caminhos fora de `agents/` e `workflows/`, segredos e chaves desconhecidas.
5. Recarga: depois do merge e do deploy, o registry lê os TOML novos no boot; cada run fixa a versão do agente/workflow (já gravada no run).

## Unidades e ordem

- W1: Skills (registry + contratos) e agente declarativo com `nodes`/`edges`; reescrever os 5 agentes atuais sem mudar comportamento.
- W2: workflows de agentes (TOML, `workflows check`, execução pai/filhos, pausa em proposta, web para disparar e acompanhar).
- W3: Builder (conversa, geração de TOML, diff, aprovação, branch + PR). Bloqueado até existir remoto GitHub e credencial.
- W4: web do catálogo (Skills, agentes, workflows, Builder) e demo.

## Critérios de sucesso (gate)

- Todos os gates atuais verdes; os gates das suites dos 5 agentes iguais aos de antes da reescrita.
- Testes: factory recusa Skill fora das permissões, nó inalcançável, caminho sem `END`, ciclo, `write` sem aprovação, tipos incompatíveis; workflow para quando a condição falha e segue quando passa; retomada não repete passo concluído; passo com proposta pausa o workflow e a aprovação o retoma; o Builder não escreve fora de `agents/` e `workflows/`, não faz merge e só abre PR depois da aprovação presa ao hash.
- Demo: workflow `issue → DoR → Arquiteto de Soluções → ADR → diagramas → plano de DR` numa issue do site de teste, com uma aprovação por publicação; pedido ao Builder ("quero um workflow que gere só ADR e diagramas para Epics") até o PR aberto.
