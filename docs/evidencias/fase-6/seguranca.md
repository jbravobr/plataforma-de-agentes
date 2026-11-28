# Evidência: revisão de segurança da fase 6 (unidade 6C)

Esta página registra a revisão de segurança de 2026-11-28. A página atende o gate "Revisão de segurança sem HIGH aberto, com o relatório em `docs/evidencias/fase-6/`" de [`docs/desenho/fase-6.md`](../../desenho/fase-6.md). As linhas de `.audit/fase-6c.tsv` registram as decisões.

A revisão partiu da base `627bf7c`, o aceite da 6B, na branch `fase-6/endurecimento-v2`. As correções vão de `46a0eb6` a `175c563`, e o comando `git log --oneline 627bf7c..175c563` lista os 20 commits. A correção do L3 veio depois do relatório, nos commits `b85d289` e `86c14b5`. Nada foi enviado ao remoto.

Nenhuma senha nem URL de banco aparece aqui.

## A revisão termina sem HIGH aberto

As duas revisões acharam 0 HIGH, 4 MEDIUM e 8 LOW. Depois, uma revisão automática achou um furo na correção do M-a, que este relatório chama de M-a2. Cada achado foi conferido no código antes da correção, e todos se sustentaram.

- **HIGH.** Nenhum.
- **MEDIUM.** Os 4 estão corrigidos, e o furo M-a2 também.
- **LOW.** Os 8 estão corrigidos.

| Achado | Severidade | O que acontecia | Status | Commit do teste | Commit da correção |
| --- | --- | --- | --- | --- | --- |
| [M-a](#m-a-a-proposta-de-página-mostrava-página-restrita-do-confluence) | MEDIUM | A proposta de página mostrava página restrita do Confluence a quem não lê a página. | Corrigido | `09a870f` | `5c31ba9` |
| [M-a2](#m-a2-a-correção-do-m-a-tinha-um-furo-transitivo) | MEDIUM, furo do M-a | A página que só um passo anterior do workflow leu não protegia a proposta seguinte. | Corrigido | `e02b2ba` | `dc78e72` |
| [M-b](#m-b-o-gabarito-gastava-sem-teto) | MEDIUM | O eval do gabarito gastava sem teto. | Corrigido | `6fe985f` | `6ef647c` |
| [M-c](#m-c-a-aprovação-de-regra-não-ficava-presa-ao-conteúdo) | MEDIUM | A aprovação de regra não ficava presa à versão exibida, e quem escreveu o texto aprovava. | Corrigido | `46a0eb6` | `05db2dc` |
| [M-d](#m-d-o-mermaid-cli-recebia-os-segredos-do-ambiente) | MEDIUM | O mermaid-cli recebia os segredos do ambiente, era baixado na hora e acessava a rede. | Corrigido | `026cc5c` | `6ecf600` |
| [L1](#l1-o-texto-do-c4-escrevia-diretiva-do-mermaid) | LOW | O texto do C4 escrevia a diretiva `%%{init}%%`. | Corrigido | `c3928b2` e `5c8a768` | `14b3255` e `cb563fe` |
| [L2](#l2-escape-do-json-e-barra-homóglifa-fechavam-o-bloco-de-dados) | LOW | Escape do JSON e barra homóglifa fechavam o bloco de dados do prompt. | Corrigido | `459206c` | `c078d60` |
| [L3](#l3-o-comentário-com-a-marca-de-outro-autor-era-editado) | LOW | A publicação editava o comentário marcado de outro autor. | Corrigido | `b85d289` | `86c14b5` |
| [L4](#l4-a-proposta-não-guardava-o-site-do-jira) | LOW | O OAuth subia sem o site do Jira, e a proposta não guardava o site. | Corrigido | `149e635` | `071bbe4` |
| [L5](#l5-o-builder-lia-o-github-antes-de-conferir-o-orçamento) | LOW | O Builder lia o GitHub antes de conferir o orçamento. | Corrigido | `6d7fdd7` | `175c563` |
| [L6](#l6-a-documentação-interativa-respondia-fora-do-local) | LOW | `/docs`, `/redoc` e `/openapi.json` respondiam fora do local. | Corrigido | `5c8a768` | `cb563fe` |
| [L7](#l7-a-api-não-limitava-o-tamanho-da-regra-nem-da-importação) | LOW | A API não limitava o tamanho da regra nem da importação. | Corrigido | `5c8a768` | `cb563fe` |
| [L8](#l8-o-request-id-do-cliente-aceitava-quebra-de-linha-no-fim) | LOW | O request id do cliente aceitava uma quebra de linha no fim. | Corrigido | `5c8a768` | `cb563fe` |

## Escopo

A revisão cobriu o código inteiro da plataforma na base `627bf7c`:

- o backend, em `src/plataforma`
- a web, em `web/src`
- a configuração, em `config/` e `.env.example`
- a infra, em `infra/`
- a CI, em `.github/`

## Revisores

Duas revisões independentes leram o código. Uma rodou no modelo Claude Opus, e a outra no Claude Fable. Os dois modelos são do mesmo fornecedor, a Anthropic. Por isso, a garantia é mais fraca que a de uma revisão por modelo de outro fornecedor, que o Claude Code não oferece.

Depois da correção do M-a, a revisão automática do coordenador achou um furo transitivo nessa correção. Essa revisão também roda num modelo Claude. O furo é o [M-a2](#m-a2-a-correção-do-m-a-tinha-um-furo-transitivo), corrigido nesta fase.

## Método

Cada achado corrigido tem um par de commits:

1. O commit do teste põe o teste como `xfail(strict=True)`. Na web, a marca é `it.fails`.
2. O commit da correção corrige o código e tira a marca.

O L6, o L7, o L8 e a parte web do L1 dividem o par `5c8a768` e `cb563fe`. A parte do servidor do L1 tem um par próprio.

Alguns testes entraram no commit da correção, e não no commit do teste. A seção de cada achado separa os testes que falhavam antes dos que entraram com a correção.

Cada commit passou nos gates antes de entrar: `uv run pytest`, `uv run ruff check`, `uv run plataforma agents check` e `uv run plataforma workflows check`. O pytest rodou contra o Postgres, num banco próprio, `f6c_admin`. O commit que tocou a web ou a API também regenerou o openapi e os tipos e passou no typecheck, no lint, no `check:api`, no vitest e no build.

Os commits da frente W1 são os do M-d, do L1 no servidor, do L2 e do L5. Um subagente fez esses commits num worktree, com o banco próprio `f6c_w1`. Eles entraram na branch por cherry-pick. Um conflito em `src/plataforma/runtime.py` foi resolvido à mão: a linha do `render` fica ao lado do `site=` novo.

A saída de cada teste que falhava antes da correção ficou no scratchpad da sessão, fora do repo.

## Achados MEDIUM

### M-a. A proposta de página mostrava página restrita do Confluence

**Onde.** `src/plataforma/generation/context.py` lia o id de qualquer URL `/wiki/...pages/<id>` ou `pageId=`, de qualquer host, com o acesso de quem pediu. `visible`, em `src/plataforma/proposals/service.py`, deixava ver e decidir a proposta quem só lê a issue. A API expõe o `new_text`, os anexos e os achados da proposta.

**Prova de que falhava.** bia não lê a página 1001. Ela recebeu 200 ao ver e 200 ao aprovar a proposta feita com essa página.

**Correção.**

- O contexto só aceita a página citada por URL do host do site conectado. O host vem da URL que o Confluence devolve com a própria página. A URL de outro site fica fora do contexto, com o motivo novo `foreign_site`.
- O globalId do remote link não tem host e continua aceito. Ele não dá capacidade nova, porque a URL do próprio site com qualquer id já é aceita. A checagem de leitura do item seguinte cobre os dois casos.
- A proposta `page_publish` grava `payload.sources`, com o id, o título e a URL de cada página lida. Para ver, aprovar e rejeitar a proposta, a pessoa precisa ler a issue e cada página com o próprio acesso, por `confluence.page(id)`. Quem não lê recebe 404.
- O "sim" da leitura da página fica 60 s em cache no processo, como o da issue. Uma falha do Confluence nessa leitura vira 502 `confluence_error`.
- A tela da proposta lista as páginas lidas, com link.
- O campo novo entra no hash do payload só quando tem valor. Uma proposta aberta antes da correção mantém o hash.

**Commits.** Teste `09a870f`, correção `5c31ba9`.

**Testes que falhavam antes.**

- `tests/test_generation_context.py::test_a_link_to_another_site_does_not_bring_the_page_with_that_id_from_this_one`
- `tests/test_generation_oauth.py::test_who_cannot_read_a_page_of_the_context_neither_sees_nor_decides`

**Testes que entraram com a correção.**

- `tests/test_jira_oauth.py::test_the_gate_reads_each_page_with_the_person_token_and_keeps_only_the_yes`
- o teste do cabeçalho da proposta em `web/src/test/publicacao.test.tsx`, que passou a conferir "Páginas lidas"

### M-a2. A correção do M-a tinha um furo transitivo

**Onde.** O artefato de um passo de workflow entrava no contexto do passo seguinte sem dizer de que páginas veio. Por exemplo, o ADR leu a página restrita P, e P ficou fora do contexto dos diagramas por falta de espaço. A proposta dos diagramas não listava P.

**Prova de que falhava.** No workflow `issue_completa` local, bia não lê P. Ela recebeu 200 ao ver a proposta dos diagramas.

**Correção.**

- Cada página do contexto diz de que páginas do Confluence veio o texto dela.
- O artefato de um passo leva as `sources` da proposta aplicada daquele passo. Essas `sources` entram nas `sources` da proposta nova.
- Uma página sem procedência, como a do caso do gabarito, deixa o contexto sem fontes. Com esse contexto, a proposta de página não abre, e o run falha com `domain_rule`.

**Commits.** Teste `e02b2ba`, correção `dc78e72`.

**Testes que falhavam antes.**

- `tests/test_workflow_end_to_end.py::test_a_page_only_the_adr_read_still_guards_the_diagrams_proposal`
- `tests/test_generation_context.py::test_a_given_page_brings_the_confluence_pages_it_came_from`
- `tests/test_generation_context.py::test_a_given_page_without_origin_leaves_the_context_without_sources`
- `tests/test_generation_context.py::test_no_page_proposal_opens_from_a_context_with_a_page_of_unknown_origin`

### M-b. O gabarito gastava sem teto

**Onde.** Em `src/plataforma/budget.py`, a admissão do `suite_eval` reservava um `reserve_usd` só. Em `src/plataforma/runs/worker.py` e `src/plataforma/gabarito/measure.py`, o worker não conferia o gasto entre os casos. Um agente sem `daily_usd` não tinha teto.

**Prova de que falhava.** O pedido de eval da suite de 16 casos entrou com 202, com o teto de US$ 1 e a reserva de US$ 0,30 por run. Com o teto de US$ 0,02, o eval rodou os 16 casos e terminou `succeeded`.

**Correção.**

- O pedido reserva `reserve_usd` vezes o número de casos aceitos. A reserva vale na entrada e enquanto o run está pendente.
- O `SuiteEvalRunner` confere o teto entre um caso e o seguinte e para com o código novo `budget_exceeded`.
- O uso dos casos medidos fica no orçamento. `Failed` passa a levar o modelo e o uso, e a falha não apaga o que o run já tinha gravado.
- A seção `[gabarito]` do `config/platform.toml` ganha `max_cases = 200` e `max_snapshot_chars = 100000`. `max_cases` limita os casos propostos ou aceitos por suite e os casos aceitos por eval. `max_snapshot_chars` limita o texto somado nos campos do snapshot do caso.
- Os dois limites valem para criar caso, para o feedback que vira caso, para a importação e para o eval. A importação acima dos limites é recusada inteira. As sementes têm no máximo 16 casos e 22 910 caracteres.
- `agents check` e a validação do Builder recusam agente sem teto em `[budget] daily_usd`. Os cinco agentes do repositório já tinham teto, e nenhum precisou ganhar um.

**Commits.** Teste `6fe985f`, correção `6ef647c`.

**Testes que falhavam antes.**

- `tests/test_budget.py::test_a_suite_eval_reserves_once_per_accepted_case`
- `tests/test_budget.py::test_the_suite_eval_stops_between_cases_when_the_agent_reaches_its_limit`. Com o teto de US$ 0,02, o eval para depois de 3 casos de US$ 0,0075.
- `tests/test_gabarito_service.py::test_a_suite_takes_up_to_max_cases_and_a_snapshot_up_to_max_snapshot_chars`
- `tests/test_gabarito_service.py::test_an_import_over_the_limits_is_refused_whole`
- `tests/test_builder_drafting.py::test_an_agent_without_a_daily_budget_fails_like_agents_check`

**Teste que entrou com a correção.** `tests/test_agents.py::test_check_refuses_an_agent_without_a_daily_budget`

### M-c. A aprovação de regra não ficava presa ao conteúdo

**Onde.** A regra das duas pessoas só olhava o último editor. Em `src/plataforma/mandates/repository.py`, `edit` não exigia owner, e `discard` ficava aberto a qualquer pessoa. O resto do achado fica em `decide`, de `src/plataforma/mandates/lifecycle.py`, e em `src/plataforma/api/routes/mandates.py`.

**Prova de que falhava.** Um repro rodou num banco novo:

- ana escreveu o texto, bia fez a última edição, e ana aprovou.
- caio não é owner da regra de outra pessoa e não criou essa regra. Mesmo assim, ele a editou e a descartou.
- bia aprovou um texto trocado depois que a tela dela o mostrou.

**Correção.**

- O approve leva o `updated_at` da versão que a tela mostrou. Se a versão mudou, ou se o pedido não diz qual versão viu, a API responde 409 `mandate_changed`. A web manda o valor.
- Quem criou a versão ou tem evento `edited` nela não aprova essa versão. A API responde 409 `same_editor_cannot_approve`.
- Só owners e quem criou a versão editam e descartam o rascunho. A web esconde esses botões das outras pessoas.

O pedido da correção falava só do evento `edited`. A correção também barra quem criou a versão, porque essa pessoa escreveu o texto inicial. Antes, o `edited_by` inicial já era o criador.

**Commits.** Teste `46a0eb6`, correção `05db2dc`.

**Testes que falhavam antes.**

- a classe `TestTwoPeople`, em `tests/test_mandate_repository.py`
- `tests/test_api_mandates.py::test_approve_is_bound_to_the_version_the_screen_showed`

**Testes que entraram com a correção.**

- `tests/test_mandate_lifecycle.py::test_only_owners_and_the_creator_discard_a_draft`
- `tests/test_mandate_lifecycle.py::test_neither_the_creator_nor_an_editor_approves`
- a corrida `mandate_changed`, em `web/src/test/regras.test.tsx`

### M-d. O mermaid-cli recebia os segredos do ambiente

**Onde.** `src/plataforma/diagrams/svg.py` passava o `os.environ` inteiro ao subprocesso. Sem o `mmdc` instalado, ele caía sempre no `npx -y`, em qualquer ambiente.

**Prova de que falhava.**

- Os 7 segredos que o teste pôs no ambiente chegaram ao subprocesso.
- Fora do local, o `npx` foi usado.
- A config do puppeteer não tinha bloqueio de rede.
- Um CSS do SVG buscou `/fill.png` num servidor HTTP local, por `localhost` e por `127.0.0.1`.

**Correção.**

- O subprocesso recebe só `PATH`, `HOME`, `SystemRoot`, `TEMP`, `TMP` e `LOCALAPPDATA`, mais as variáveis `PUPPETEER_*`.
- Fora de `PLATAFORMA_ENV=local`, só o `mmdc` instalado roda. Sem ele, nenhum SVG sai, e o aviso manda instalar o `mmdc`. O worker lê o modo de `Settings.local`, na montagem.
- O Chrome sobe com `--host-rules=MAP * ~NOTFOUND`.

Dois protótipos na máquina de desenvolvimento definiram a correção:

- **Ambiente.** O protótipo tirou uma variável por vez. Sem `PATH`, o npx não acha o `mmdc`. Sem `SystemRoot`, o Chrome trava. Sem `LOCALAPPDATA`, o npx baixa o pacote de novo. `HOME` fica por inferência, para o Linux, e não foi medido.
- **Rede.** Sem a flag, o pedido chega ao servidor por `localhost`, por `127.0.0.1` e pelo IP da LAN. Com a flag, nenhum pedido chega. Um proxy morto foi descartado, porque sozinho ele não bloqueia o loopback. O IPv6 não foi testado.

**Commits.** Teste `026cc5c`, correção `6ecf600`, da frente W1.

**Testes que falhavam antes.** Todos ficam em `tests/test_diagram_svg.py`:

- `test_the_mermaid_cli_gets_no_secret_from_the_environment`
- `test_outside_local_only_an_installed_mmdc_renders`
- `test_in_local_npx_runs_the_pinned_mermaid_cli_when_there_is_no_mmdc`
- `test_the_puppeteer_config_blocks_the_network`
- `test_the_css_of_the_svg_reaches_no_server`, nos casos `[localhost]` e `[127.0.0.1]`. Esse teste faz o render real.

## Achados LOW

### L1. O texto do C4 escrevia diretiva do Mermaid

**Onde.** O texto do C4 aceitava a diretiva `%%{init}%%`.

**Prova de que falhava.** A diretiva saiu crua no `.mmd` do `c4_context` e do `c4_container`. Um `themeCSS` vindo do diagrama chegou ao CSS do SVG.

**Correção.**

- Em `src/plataforma/diagrams/mermaid.py`, `C4_ESCAPES` e `C4_TITLE_ESCAPES` passam a trocar `%`, `{` e `}` pelos caracteres de largura cheia. O C4 não decodifica entidade.
- O `MERMAID_CONFIG` do servidor, em `src/plataforma/diagrams/svg.py`, e o da web, em `web/src/ui/MermaidDiagram.tsx`, ganham `secure`. A lista é o padrão do mermaid 12.4 mais `themeCSS`, `themeVariables`, `fontFamily` e `altFontFamily`.

**Commits.** No servidor, teste `c3928b2` e correção `14b3255`, da frente W1. Na web, teste `5c8a768` e correção `cb563fe`.

**Testes que falhavam antes.**

- `tests/test_diagram_mermaid.py::test_no_text_of_the_model_becomes_a_mermaid_directive`, em todo campo de texto dos 6 exemplos
- `tests/test_diagram_mermaid.py::test_c4_text_swaps_percent_and_braces_for_full_width_ones`
- `tests/test_diagram_svg.py::test_a_directive_in_the_diagram_does_not_reach_the_svg`, nos casos `themeCSS` e `fontFamily`
- "uma diretiva no texto do diagrama não troca o tema, o CSS nem as fontes da tela", em `web/src/test/publicacao.test.tsx`

### L2. Escape do JSON e barra homóglifa fechavam o bloco de dados

**Onde.** Em `src/plataforma/evaluation/prompt.py`, estes fechamentos passavam:

- `<\t/issue>`, `<\n/issue>` e `<\u0000/issue>`. O JSON escreve esses caracteres como escape com letra, e a regex não pegava esses escapes.
- as barras homóglifas U+FF0F, U+2215, U+2044 e U+29F8

**Prova de que falhava.** Com o leitor tolerante novo, 96 de 102 casos dos 6 construtores de prompt falharam, e o teste aleatório também.

**Correção.** A correção vai na raiz. Todo `<` do corpo JSON sai como `\u003c`. O JSON continua válido e devolve o mesmo dado. A regex saiu.

**Commits.** Teste `459206c`, correção `c078d60`, da frente W1.

**Teste que falhava antes.** `tests/test_prompt_delimiters.py`, com 7 fechamentos novos em `CLOSERS`. O leitor do teste é cego a escape JSON de espaço, de controle e de caractere invisível. Ele lê as barras homóglifas e o `\/` como `/`.

**Conferido.** Os 6 construtores de prompt passam por `data_block`. Fora de bloco fica só o `repair_message`, com o erro da resposta do próprio modelo.

### L3. O comentário com a marca de outro autor era editado

**Onde.** Em `src/plataforma/generation/comments.py`, `JiraComments.find` casava qualquer comentário com a linha da marca, de qualquer autor. A publicação editava esse comentário com o acesso de quem aprovou.

**Prova de que falhava.** Com um comentário plantado com a marca na issue, a publicação tentou editar esse comentário e terminou em `('failed', 'jira_forbidden')`.

**Correção.** A correção segue a opção C: a proposta grava o id do comentário que a plataforma criou. Ela não pede escopo OAuth novo.

- A migração `0014`, em `src/plataforma/migrations/versions/0014_comentario_da_proposta.py`, sobe depois da `0013`. Ela cria as colunas `proposals.comment_nonce`, String 32, e `proposals.comment_id`, String 64. As duas ficam NULL na proposta antiga.
- As duas colunas ficam fora do modelo `PageProposal` e, por isso, fora da API. O openapi não mudou.
- `Proposals.comment_slot`, em `src/plataforma/proposals/repository.py`, gera o nonce com `secrets.token_hex(16)` na primeira chamada. Na retomada, ele devolve o mesmo nonce.
- `Proposals.comment_slot` também acha o `comment_id` da última publicação aplicada do mesmo artefato, na mesma issue e no mesmo site (`cloud_id`).
- `Proposals.finish(..., comment_id=)` grava o id quando a publicação termina `applied`.
- A marca passa de `plataforma:<artefato>` para `plataforma:<artefato>:<nonce>`, na função `marker`, de `src/plataforma/generation/publishing.py`.
- `IssueComments.find` devolve o id do comentário mais antigo com a marca. O Jira é lido com `orderBy=created`. `create` devolve o id criado, e `FoundComment` foi apagado.

`publish_comment`, em `src/plataforma/generation/publishing.py`, segue estes passos:

1. Com o id gravado de uma publicação anterior, a função edita só esse id.
2. Se esse comentário não existe mais, o PUT leva 404 e levanta `CommentGoneError`. A função segue para o passo 3, como a busca pela marca fazia quando alguém apagava o comentário.
3. A função procura o comentário com a marca completa, com o nonce. Esse comentário só existe se esta mesma escrita já fez o POST antes de o worker morrer. Se a função acha o comentário, ela usa o id dele.
4. Se a função não acha o comentário, ela cria um.

**Idempotência.** O worker pode morrer entre o POST do comentário e a gravação do id. Na retomada, o passo 3 acha o comentário pela marca completa. O nonce é aleatório e fica gravado no banco antes do POST. Fora do banco, ele só aparece no comentário que a plataforma cria. Por isso, quem comenta na issue não consegue plantar a marca antes do POST.

O id da proposta e o `payload_hash` foram descartados como nonce. Os dois aparecem na API para quem vê a proposta, antes da publicação.

**Opções descartadas.** As opções A e B casavam o autor do comentário, e as duas pedem um escopo OAuth que `SCOPES` não pede:

- A opção A lia o accountId com `GET /rest/api/3/myself`, que exige `read:jira-user`.
- A opção B lia o accountId com `GET /wiki/rest/api/user/current`, que exige `read:confluence-user`.

A branch `fase-6c/w1-comentario-autor`, com o teste `6e464eb` e a correção `faec17f` da opção A, fica fora da `fase-6/endurecimento-v2`.

**Commits.** Teste `b85d289`, correção `86c14b5`.

**Testes que falhavam antes.** Todos ficam em `tests/test_publishing.py`:

- `test_a_planted_marked_comment_is_left_alone_and_the_link_goes_in_a_new_comment`. Antes, terminava em `('failed', 'jira_forbidden')`.
- `test_worker_killed_after_creating_the_comment_resumes_without_a_second_one`. Antes, dava `DID NOT RAISE WorkerKilled`, porque a publicação editava o comentário plantado em vez de criar o seu.
- `test_a_republication_edits_the_comment_the_platform_created`. Antes, a primeira publicação já falhava, e a issue ficava com 1 comentário só.

**Testes que entraram com a correção.**

- `tests/test_publishing.py::test_a_republication_whose_comment_was_deleted_writes_a_new_one`
- `tests/test_confluence_client.py::test_the_first_of_two_comments_with_the_same_marker_is_found`, no Jira e no local
- `tests/test_confluence_client.py::test_editing_a_comment_that_is_gone_says_so`, no Jira e no local
- `tests/test_migrations.py::test_the_6c_migration_is_the_head_right_after_the_6a_one`, que passa a conferir que a `0014` é a head, depois da `0013`

**Resíduos.** A correção deixa estes casos:

- O comentário com a marca antiga, `plataforma:<artefato>`, nunca é editado. A primeira republicação de um artefato publicado antes da `0014` cria um comentário novo, e o antigo fica na issue.
- A republicação aprovada por outra pessoa edita o comentário que a primeira publicação criou. Sem a permissão do Jira para editar comentário alheio, o PUT leva 403, e a proposta termina em `jira_forbidden`, como antes. A página fica publicada.
- Depois que a plataforma posta o comentário, o nonce fica visível nele. Quem copia a marca completa para um comentário seu, antes de uma retomada, não ganha nada. A busca devolve o comentário mais antigo, que é o da plataforma.
- Um POST de comentário que chega ao Jira mas responde 5xx deixa a proposta em `failed`, sem id gravado. A próxima proposta do artefato cria outro comentário.

### L4. A proposta não guardava o site do Jira

**Onde.** `src/plataforma/settings.py` e `visible`, em `src/plataforma/proposals/service.py`.

**Prova de que falhava.** A configuração subia sem o site, e `visible` só conferia a leitura da issue.

**Correção.**

- Em `src/plataforma/settings.py`, `JIRA_ACCESS=oauth` fora do local passa a exigir `JIRA_CLOUD_ID`.
- O payload hasheado da proposta guarda o `cloud_id` da conexão de quem pediu. Na proposta de campo, o valor fica na coluna nova `proposals.cloud_id`, da migração `0013`. Na proposta de página, ele fica dentro de `page`.
- Quem está conectado a outro site recebe 404 ao ver e ao decidir a proposta.

**Commits.** Teste `149e635`, correção `071bbe4`.

**Testes que falhavam antes.**

- `tests/test_settings.py::test_oauth_outside_local_needs_the_jira_site_of_the_organization`
- `tests/test_proposal_site.py`
- `tests/test_jira_writing.py::test_the_field_proposal_keeps_the_jira_site_of_the_requester`
- `tests/test_generation_oauth.py::test_the_page_proposal_keeps_the_jira_site_of_the_requester`

**Teste que entrou com a correção.** `tests/test_migrations.py::test_the_6c_migration_is_the_head_right_after_the_6a_one` confere que a `0013` é a head.

**Resíduo.** A escrita no worker não confere o site de novo. A conferência fica na decisão. Uma proposta aberta antes da `0013` não tem site. Ela vence no prazo de 24 h das aprovações.

### L5. O Builder lia o GitHub antes de conferir o orçamento

**Onde.** Em `src/plataforma/builder/service.py`, o `github.snapshot` rodava antes da conferência do orçamento.

**Prova de que falhava.** Com o orçamento `builder` no teto, o pedido fez 9 leituras no GitHub antes do 429.

**Correção.** O `github.snapshot` foi para dentro do `with self._budget.spending(...)`.

**Commits.** Teste `6d7fdd7`, correção `175c563`, da frente W1.

**Teste que falhava antes.** `tests/test_budget.py::test_a_builder_request_over_the_limit_never_calls_github`

### L6. A documentação interativa respondia fora do local

**Onde.** Em `src/plataforma/api/app.py`, `/docs`, `/redoc` e `/openapi.json` ficavam abertos fora do local.

**Prova de que falhava.** Os três responderam 200 com a configuração de produção.

**Correção.** Os três só existem com `PLATAFORMA_ENV=local`. `plataforma openapi` continua gerando o arquivo da web.

**Commits.** Teste `5c8a768`, correção `cb563fe`.

**Teste que falhava antes.** `tests/test_api_surface.py::test_the_interactive_docs_exist_only_in_local`

### L7. A API não limitava o tamanho da regra nem da importação

**Onde.** Em `src/plataforma/mandates/types.py`, o título e o texto da regra não tinham tamanho máximo. A importação de `src/plataforma/api/routes/mandates.py` aceitava qualquer número de prompts.

**Prova de que falhava.** Um texto de 20 001 caracteres criou a regra, com 201. Uma importação de 201 prompts entrou, com 200.

**Correção.**

- O título da regra vai até 255 caracteres, e o texto até 20 000. Os limites valem na criação, na edição e no prompt Rovo.
- A importação aceita até 200 prompts.
- Acima dos limites, a API responde 422.
- O snapshot do caso do gabarito, `CaseCreate.snapshot`, ganhou o limite da config `[gabarito] max_snapshot_chars`, do [M-b](#m-b-o-gabarito-gastava-sem-teto). O serviço confere o limite, e por isso ele vale para a API, o feedback e a importação. Um `max_length` fixo no modelo da API só valeria para a API.

**Commits.** Teste `5c8a768`, correção `cb563fe`.

**Teste que falhava antes.** `tests/test_api_surface.py::test_a_rule_text_and_an_import_have_a_size_limit`

### L8. O request id do cliente aceitava quebra de linha no fim

**Onde.** Em `src/plataforma/api/errors.py`, a checagem usava `match` com `$`. O `$` casa antes do `\n` final, e por isso `req-1\n` passava.

**Prova de que falhava.** `re.match` aceitou `req-1\n` e devolveu `True`.

**Correção.** A checagem usa `fullmatch`, na função `request_id_of`.

**Commits.** Teste `5c8a768`, correção `cb563fe`.

**Teste que falhava antes.** `tests/test_api_auth.py::test_a_client_request_id_counts_only_when_the_whole_value_has_the_format`

## Pendências e resíduos

### Pendências justificadas

Estes itens ficam sem correção, por decisão do pedido ou por um motivo medido:

- **`pass` sem evidência.** `check_evidence`, em `src/plataforma/evaluation/rules.py`, nas linhas 28 a 33, aceita `pass` sem evidência. Mudar a regra afeta os gates do gabarito, e a medição real com o modelo é da fase 1B.
- **Imagem e Actions por tag.** `infra/docker-compose.yml` usa `ghcr.io/berriai/litellm:main-stable`. A CI usa `actions/checkout@v4`, `astral-sh/setup-uv@v6` e `actions/setup-node@v4`. A imagem só roda no local, e as Actions só rodam na CI. A fixação por digest e por SHA fica para a fase de deploy.
- **CVEs de dependências.** Os dois auditores rodaram:
  - `uvx pip-audit` sobre a saída de `uv export`, com 232 linhas, não achou vulnerabilidade conhecida.
  - `npm audit` achou 3 vulnerabilidades, 2 críticas e 1 moderada, todas em dependência de desenvolvimento, na cadeia do vitest. `tinypool` é crítica, por GHSA-5gmw-xhrv-c9v3 e GHSA-85c8-ppgw-ccpr. `@vitest/mocker` é moderada, por GHSA-82fw-gwwq-j7x9 e GHSA-qxg6-89mg-rqv8. O terceiro pacote é o próprio `vitest`, que depende dos dois.
  - `npm audit --omit=dev` achou 0.
  - A correção pede o vitest 5, uma versão major, e só afeta os testes e a CI. O item fica como pendência.

### Resíduos das correções

As correções deixaram estes resíduos:

- **L4.** A escrita do worker não confere o site de novo.
- **L2.** O sinal de menor homóglifo, U+FF1C e U+FE64, ainda passa cru no bloco. O pedido não cobria esse caso.
- **M-d.** O IPv6 não foi testado no bloqueio de rede.
- **M-d.** `HOME` fica no ambiente do mermaid-cli por inferência.
- **Tamanho do corpo.** A API não tem limite geral de tamanho do corpo da requisição. Os limites são por campo.
- **L3.** O comentário com a marca antiga, de antes da `0014`, nunca é editado. A primeira republicação cria um comentário novo.
- **L3.** A republicação aprovada por outra pessoa termina em `jira_forbidden` sem a permissão do Jira para editar comentário alheio. A página fica publicada.
- **L3.** Um POST de comentário que chega ao Jira mas responde 5xx deixa a proposta sem id gravado. A próxima proposta do artefato cria outro comentário.

## Conferido e descartado

Todos os achados das duas revisões se sustentaram no código. Nenhum foi descartado inteiro.

Estas partes dos achados foram conferidas e descartadas:

- **L1.** O título no frontmatter do flowchart e da sequência não é caminho de diretiva, porque o mermaid tira o frontmatter antes de procurar diretiva. Os rótulos desses tipos já trocavam `%` por `#37;`.
- **M-d.** O proxy morto não serve de bloqueio de rede, porque sozinho ele não bloqueia o loopback.
- **M-d.** `PATHEXT`, `windir`, `ComSpec`, `USERPROFILE` e `APPDATA` saíram do ambiente. O protótipo mostrou que elas não fazem falta.
- **M-a.** Exigir host também do globalId não dá proteção a mais, pelo motivo do [M-a](#m-a-a-proposta-de-página-mostrava-página-restrita-do-confluence).
- **L2.** Nenhum outro construtor de prompt monta bloco sem `data_block`.

## Gates no fim

No fim da revisão, em `175c563`, todos os gates passam:

| Gate | Base `627bf7c` | Fim da revisão `175c563` |
| --- | --- | --- |
| `uv run pytest` | 1304 passed | 1390 passed |
| `uv run ruff check` | ok | ok |
| `uv run plataforma agents check` | ok | ok |
| `uv run plataforma workflows check` | ok | ok |
| Web: typecheck, lint, `check:api` e build | ok | ok |
| Web: vitest | 155 passed | 158 passed |

Os commits da frente W1 passaram nos gates no worktree dela, antes do cherry-pick. Depois do cherry-pick, os gates do backend rodaram de novo, um commit por vez, sobre os commits da W1 na branch. Os dois commits do L3 também passaram nos gates do backend, num banco próprio, `f6l3_admin`:

| Commit | `uv run pytest` | ruff, `agents check` e `workflows check` |
| --- | --- | --- |
| `026cc5c` | 1330 passed, 6 xfailed | ok |
| `6ecf600` | 1337 passed | ok |
| `c3928b2` | 1341 passed, 5 xfailed | ok |
| `14b3255` | 1346 passed | ok |
| `459206c` | 1292 passed, 97 xfailed | ok |
| `c078d60` | 1389 passed | ok |
| `6d7fdd7` | 1389 passed, 1 xfailed | ok |
| `b85d289` | 1390 passed, 3 xfailed | ok |
| `86c14b5` | 1398 passed | ok |

O último commit da W1, `175c563`, fecha a revisão e aparece na tabela anterior. Os commits da W1 não mudam a web.

A contagem de `b85d289` é inferida. O pytest saiu com rc 0, e o commit só acrescenta os 3 testes em xfail à base de 1390. A contagem de `86c14b5` foi medida.

O HEAD final da branch é `86c14b5`, com 1398 passed no `uv run pytest`. Os commits do L3 não mudam a API, e o openapi ficou igual. Por isso, os gates da web não rodaram neles.
