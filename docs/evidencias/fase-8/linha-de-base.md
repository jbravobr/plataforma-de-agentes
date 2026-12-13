# Evidência: linha de base da interface atual (unidade 8.0)

Esta página registra a linha de base medida em 2026-12-10, na branch `fase-8/linha-de-base`. A página atende o gate "Os números ficam em `docs/evidencias/fase-8/linha-de-base.md`" da unidade 8.0 de [`docs/desenho/fase-8.md`](../../desenho/fase-8.md). A 8F, a 8G e o gate da fase 8 comparam os próprios números com os desta página. As linhas da fase `fase-8-linha-de-base` de `decisions.tsv` registram as decisões da rodada.

A rodada rodou no commit `1d2b815`, com duas correções do harness ainda sem commit: o `aquecer`, em `web/e2e/medidor.ts`, e a falha da rodada quando um processo sai durante os testes, em `scripts/e2e.py`. Os números das jornadas e do desempenho vêm dos quatro JSON da pasta [`linha-de-base/`](linha-de-base/), que o harness gravou. Os números estão como o JSON traz, com ponto decimal. Um número de outra fonte traz a fonte no próprio texto.

Cada valor tem um de três rótulos:

- **Medido.** O valor vem de um JSON da rodada ou de uma leitura direta, como o estado de um PR no GitHub.
- **Contado.** O valor vem da leitura do guia ou do desenho. Nada rodou.
- **Inferido.** O valor sai de valores medidos ou contados, por dedução.

## A 8.0 entra por PR com o `llm check` pendente

| Item do gate | Estado |
| --- | --- |
| Os números em `docs/evidencias/fase-8/linha-de-base.md` | Registrados nesta página |
| O `llm check` verde com o modelo real | Pendente. O gate da 8.0M fecha o item. Veja [o `llm check` com o modelo real](#o-llm-check-com-o-modelo-real-está-pendente) |

## Os números que a 8F, a 8G e a fase comparam

| Medida | Linha de base | Rótulo | Meta ou critério do desenho | Gate |
| --- | --- | --- | --- | --- |
| JavaScript inicial, em gzip | 191609 bytes, num arquivo, sem o `mermaid` | Medido | Abaixo de 200 KB em gzip | 8F |
| LCP | Mediana de 3 entre 52 ms e 96 ms, conforme a rota | Medido | Abaixo de 1,5 s na instalação do compose | 8F |
| INP | Até 16 ms, o piso do que o navegador reporta, com o navegador aquecido. Veja [o INP do navegador frio](#no-navegador-frio-o-inp-passa-de-100-ms) | Medido | Abaixo de 100 ms nas telas de edição | 8G |
| Ações do **Painel** até a terceira publicação do `issue_completa` | 11: 10 cliques e 1 digitação | Medido | O disparo e a aprovação pedem menos cliques | Fase 8 |
| Ações do **Painel** até o rascunho de um workflow no Builder | 3: 2 cliques e 1 digitação | Medido | A criação da Skill e do agente pede menos passos que o caminho de PR | Fase 8 |
| Ações do **Painel** até a resposta a um pedido de agente no Builder | 3, sem rascunho, com o assistente fake | Medido | Igual à linha anterior | Fase 8 |
| Passos do rascunho até o agente existir | 4, sendo 3 fora da plataforma | Contado | Igual à linha anterior | Fase 8 |
| Piso do caminho de PR para um agente | 3 ações até o rascunho e 4 passos depois dele | Inferido | Igual à linha anterior | Fase 8 |
| Tempo do caminho de PR de ponta a ponta | Sem valor: o caminho nunca chegou ao fim | Medido | A criação da Skill e do agente leva até 5 minutos nas sessões com arquitetos | Fase 8 |

## Desempenho da carga inicial

### O JavaScript inicial é um arquivo só, sem o `mermaid`

| Arquivo | Bytes | Bytes em gzip |
| --- | --- | --- |
| `/assets/index-Dtw8noPg.js` | 645587 | 191609 |

O teste junta o caminho de cada resposta `.js` das 12 navegações medidas: as 4 rotas de [LCP por rota](#lcp-por-rota), com 3 amostras cada. O único caminho é `/assets/index-Dtw8noPg.js`. Para cada caminho, o teste lê o arquivo em `<pasta de trabalho>/dist`, onde fica o build da rodada, e comprime o arquivo com `gzipSync`, do Node. O valor em gzip é o do arquivo comprimido pelo teste, não o tamanho que o `vite preview` transferiu.

O `mermaid` não vai no primeiro carregamento. O `drawMermaid`, em `web/src/ui/MermaidDiagram.tsx:29`, carrega a lib com `await import("mermaid")`. O build gera a lib num chunk separado, `/assets/mermaid.core-BRMPQxmm.js`, com 671879 bytes. Esse tamanho vem de `<pasta de trabalho>/dist/assets`, no build da rodada (medido). Nenhuma das 4 rotas medidas carrega esse chunk (medido). Só a `ProposalPage`, da rota `/propostas/:proposalId`, desenha diagramas com o `MermaidDiagram`.

Os 191609 bytes em gzip são o app sem o `mermaid`. A meta da 8F é 200 KB em gzip. Com 1 KB igual a 1000 bytes, a folga até a meta é de 8391 bytes, de 200000 − 191609 (inferido).

### LCP por rota

| Rota | Mediana de 3 | Amostras, na ordem | Elemento do LCP |
| --- | --- | --- | --- |
| `/entrar` | 96 ms | 148, 96 e 92 ms | Parágrafo do aviso de modo dev |
| `/` | 52 ms | 64, 52 e 48 ms | Subtítulo do **Painel** |
| `/catalogo` | 72 ms | 128, 72 e 72 ms | Célula da coluna **Para quê** da tabela de Skills, na sexta linha e quarta coluna. É a linha da Skill `confluence.context.read@1` |
| `/execucoes` | 52 ms | 64, 52 e 48 ms | Subtítulo de **Execuções** |

Antes da primeira rota, o teste abre `/entrar` uma vez e descarta essa navegação de aquecimento. Depois, ele mede cada rota 3 vezes. Cada repetição segue estes passos:

1. O teste abre um contexto novo do navegador.
2. Ele desliga o cache do contexto com `Network.setCacheDisabled`, pelo CDP.
3. Nas rotas depois do login, ele faz o login como `ana` nesse contexto.
4. Ele navega até a rota com `page.goto`, numa navegação completa.
5. Ele espera o título `h1` da rota e a rede parar (`networkidle`).
6. Ele lê a última entrada `largest-contentful-paint` com um `PerformanceObserver`.
7. Ele confere que o `do_cache` da amostra vale 0, com `expect(...).toBe(0)`.
8. Ele fecha o contexto.

O campo `lcp_mediana_de_3` do `desempenho.json` guarda, por rota, a mediana das 3 amostras, as amostras e o elemento do LCP. O elemento é o da amostra mediana.

O aquecimento e a mediana existem por causa da primeira navegação do processo do navegador. Essa navegação dava cerca de 300 ms e viciava a rota que caísse nela. Nas rodadas do painel de revisão, `/entrar` como primeira navegação deu de 296 a 364 ms, contra 80 a 112 ms depois dela. Esses números do painel não estão nos JSON desta rodada.

Nesta rodada, a primeira amostra é a maior nas 4 rotas. Em `/entrar`, ela deu 148 ms, mesmo depois do aquecimento. Com 3 amostras, o valor de uma única amostra alta nunca vira a mediana.

O campo `do_cache` conta as respostas que o navegador serviu do cache ou revalidou na navegação medida. Ele conta os eventos `requestServedFromCache`, as respostas com `fromDiskCache` e as respostas 304, de revalidação. O teste exige 0 em cada amostra. Com o cache ligado, o teste de desempenho falha. Um mutante do teste, com `cacheDisabled: false`, falhou (medido). O JSON traz a soma das 3 amostras, e a soma deu 0 nas 4 rotas.

A meta da 8F vale na instalação do compose, com o banco semeado. Esta rodada usou o `vite preview` em `127.0.0.1` e o banco novo que o `scripts/e2e.py` cria.

### O INP por jornada é o do navegador aquecido

| Jornada | Interações de 16 ms ou mais | INP |
| --- | --- | --- |
| `issue_completa` até as publicações | 2 | 16 ms |
| Builder: agente | 37 | 16 ms |
| Builder: workflow | 0 | `null` |

`null` quer dizer que nenhuma interação da jornada chegou a 16 ms. Nesta rodada, só o pedido de workflow ao Builder deu `null`. As outras duas jornadas deram 16 ms.

Antes de cada jornada, o teste chama o `aquecer`, de `web/e2e/medidor.ts`. O `aquecer` segue estes passos:

1. Ele abre um contexto novo do navegador e faz o login como `ana`.
2. Ele abre **Executar workflow** e digita `aquecimento` no campo **Issue do Jira**.
3. Ele abre o **Builder** e digita `aquecimento` no campo **O que você quer?**.
4. Ele abre o **Catálogo** e fecha o contexto.

Depois do `aquecer`, a jornada liga o observador do INP na própria página, em outro contexto. As interações do `aquecer` não entram no INP.

O navegador só reporta interações de 16 ms ou mais. O observador pede esse piso com `durationThreshold: 16`, o menor valor que a Event Timing API aceita. Na segunda revisão do painel, os dois revisores também mediram 16 ms, em jornadas diferentes. Esses valores dos revisores não estão nos JSON desta rodada.

A linha de base do INP é "até 16 ms, o piso do que o navegador reporta", com o navegador aquecido. A jornada que chega a 16 ms muda de uma rodada para outra. Na rodada anterior, sem o `aquecer`, só o pedido de workflow chegou a 16 ms, com 1 interação. O pedido de agente teve 0 interações de 16 ms ou mais naquela rodada e 37 nesta. Os JSON da rodada anterior estão no commit `1d2b815`. Na revisão do painel, o pedido de agente sozinho deu 0 interações em todas as rodadas, então os 37 parecem ruído desta rodada. A causa não foi medida. A linha de base não é um número para a 8G bater.

O INP é a pior interação reportada pela Event Timing API. Com 50 interações ou mais, o teste ignora a pior a cada 50, como a definição do INP.

A ação `digitacao` digita tecla por tecla, com `pressSequentially`. O `fill()` não gera evento de teclado, e a Event Timing API não via a digitação feita com ele.

O observador junta as interações de todas as páginas que a aba abre. Ele começa antes do login. O login preenche o campo **Usuário** com `fill()`, sem evento de teclado. Por isso, do login, só o clique em **Entrar** entra no INP. Esse clique não entra na contagem de ações.

As telas de edição da meta são os editores da 8G e ainda não existem. Os valores desta tabela vêm das jornadas.

#### No navegador frio, o INP passa de 100 ms

Sem o `aquecer`, o INP dependia da ordem dos testes. Com uma jornada como primeiro teste do navegador, o INP deu de 120 a 176 ms. A `issue_completa` sozinha deu 136 e 176 ms, e o pedido de agente ao Builder sozinho deu de 120 a 160 ms, nas rodadas do autor e da revisão do painel. Com o `aquecer`, a `issue_completa` sozinha deu 16 ms. Cada pedido ao Builder sozinho também deu 16 ms. Esses valores vêm de rodadas com uma jornada só e não estão nos JSON desta rodada (medido).

O custo vem da primeira passagem pelas telas do app neste navegador, não só do navegador recém-aberto. Na revisão do painel, um aquecimento que digitou numa página fora do app ainda deixou o pedido de agente em 16 a 88 ms. Só a passagem pelas telas do app zerou o custo (medido). A causa não foi medida. Na suíte completa, o teste de desempenho roda antes das jornadas. Por isso, sem o `aquecer`, a suíte completa media as jornadas num navegador que já tinha navegado (inferido).

A meta da 8G é um INP abaixo de 100 ms nas telas de edição. O INP do navegador frio passa dessa meta, e o do navegador aquecido fica no piso. A 8G precisa decidir se a meta vale para a primeira visita ao app.

## Jornada: disparar o `issue_completa` e chegar às publicações

A jornada começa no **Painel**, logo depois do login. Ela termina quando a terceira proposta mostra **Publicada no Confluence**. O card é o `PSR-980`.

| Medida | Valor |
| --- | --- |
| Ações | 11 |
| Cliques | 10 |
| Digitações | 1 |
| Tempo | 41.3 s |

O tempo inclui a espera pelos passos do workflow, que o worker roda com o avaliador e os geradores fake.

As ações seguem a ordem do JSON:

| # | Tipo | Alvo |
| --- | --- | --- |
| 1 | `clique` | `menu Executar workflow` |
| 2 | `digitacao` | `Issue do Jira` |
| 3 | `clique` | `Executar workflow` |
| 4 | `clique` | `Decidir a proposta do passo adr` |
| 5 | `clique` | `Aprovar adr` |
| 6 | `clique` | `Voltar do navegador` |
| 7 | `clique` | `Decidir a proposta do passo diagramas` |
| 8 | `clique` | `Aprovar diagramas` |
| 9 | `clique` | `Voltar do navegador` |
| 10 | `clique` | `Decidir a proposta do passo dr` |
| 11 | `clique` | `Aprovar dr` |

Entre uma proposta e a seguinte, o usuário volta à execução com o **Voltar** do navegador. O teste conta cada **Voltar** como um clique. Cada uma das três publicações pede uma aprovação separada, com o botão **Aprovar**.

Depois da medição, o teste volta à execução e confere o status **Concluída**.

## Jornada: pedir um agente ou um workflow ao Builder

Na interface atual, um agente novo passa pelo Builder, por um PR no GitHub e por um reinício. O [desenho da fase 8](../../desenho/fase-8.md) registra que "o agente só existe depois do merge e do reinício".

### Medido: do Painel até a resposta do Builder

| Medida | Pedido de agente | Pedido de workflow |
| --- | --- | --- |
| Pedido | "quero um agente que confira se o card está pronto conforme os Mandates" | "quero um workflow que gere só ADR e diagramas para Epics" |
| Ações | 3 | 3 |
| Cliques | 2 | 2 |
| Digitações | 1 | 1 |
| Tempo | 3 s | 3 s |
| Rascunho | Não (`false`) | Sim (`true`) |
| Título da recomendação | **O Builder precisa de mais detalhes** | **Criar um workflow** |

Os dois pedidos têm as mesmas três ações: `menu Builder`, `O que você quer?` e `Pedir ao Builder`. O tempo vai do **Painel** até a recomendação aparecer. O campo `rascunho` vale `true` quando a página mostra um botão cujo nome começa com **Aprovar e abrir**.

As condições do Builder nesta rodada são estas:

- O assistente fake não cria agente. O pedido de agente volta com **O Builder precisa de mais detalhes**, sem rascunho. A resposta é a `CLARIFY` do `FakeAssistant`, em `src/plataforma/builder/assistant.py`.
- Com o modelo real, o pedido de agente pode ter outro resultado. Esse resultado ainda não foi medido, porque o `llm check` com o modelo real está pendente.
- O Builder roda com o assistente fake, mas não roda sem GitHub. Ele lê o commit-base do repositório real `jbravobr/plataforma-de-agentes`, que a chave `repo` de `config/platform.toml` define, com o `GITHUB_TOKEN`.
- O teste para antes de **Aprovar e abrir o PR** e não abre PR.

### Contado, não medido: do rascunho até o agente existir

Os passos depois do rascunho não rodaram. A tabela conta passos, não ações. Um passo pode pedir mais de um clique ou comando. Ler o diff e conferir o hash não contam como passo.

| # | Passo | Onde | Fonte |
| --- | --- | --- | --- |
| 1 | Clicar em **Aprovar e abrir o PR** | Plataforma | [Guia do Builder, seção "Aprovar e abrir o PR"](../../manual/guias/pedir-ao-construtor.md#aprovar-e-abrir-o-pr) |
| 2 | Revisar o PR e fazer o merge | GitHub | Guia do Builder: "A revisão e o merge ficam com uma pessoa, no GitHub." |
| 3 | Atualizar o checkout do servidor com o merge | Servidor | [`docs/desenho/fase-5_6.md`](../../desenho/fase-5_6.md), item "Recarga": o registry lê os TOML novos no boot |
| 4 | Reiniciar a API e o worker | Servidor | [`docs/desenho/fase-8.md`](../../desenho/fase-8.md): "O agente só existe depois do merge e do reinício." |

O guia do Builder cobre os passos 1 e 2. Os passos 3 e 4 vêm dos desenhos.

### Medido: o caminho de PR nunca chegou ao fim

O único PR que o Builder já abriu é o #1 de `jbravobr/plataforma-de-agentes`, "feat(workflows): workflow adr_diagramas (ADR e diagramas)". Ele foi aberto em 2026-11-28T02:19:51Z e, em 2026-12-10, segue aberto, sem merge. O caminho de PR não tem tempo de ponta a ponta. O único tempo medido no caminho é o da parte na plataforma: 3 s do **Painel** até o rascunho do workflow.

### Inferido: o piso do caminho de PR para um agente

Com o assistente fake, o pedido de agente não chega ao rascunho, e o trecho do agente até o rascunho fica sem medida. Qualquer pedido passa pelas 3 ações medidas antes da primeira resposta do Builder. Um agente criado pelo Builder pede então pelo menos 3 ações até o rascunho e os 4 passos contados depois dele.

## O `llm check` com o modelo real está pendente

O gate da 8.0 pede um `llm check` verde com o modelo real, pelo gateway. O comando não rodou. A máquina desta rodada não tem acesso a um gateway LLM nem a uma API de modelo, e o `LLM_API_KEY` está vazio no `.env`. Por isso, a 8.0 entra por PR com o `llm check` pendente.

O gate da unidade 8.0M, Provedores de modelo, fecha a pendência. Pelo desenho, o gate da 8.0M roda o `llm check` pelo Claude Code do host em modo headless, sem interface e sem gateway. O desenho da 8.0M está em `docs/desenho/fase-8.md`, na branch `fase-8/provedores-de-modelo`. Essa versão do desenho aceita o `llm check` pendente no gate da 8.0 quando não há gateway. A versão desta branch ainda pede o `llm check` verde.

```sh
uv run --env-file .env plataforma llm check
```

Estado: pendente, até o gate da 8.0M.

O comando imprime o destino e os modelos do `.env` e faz uma chamada curta por modelo e esforço. Verde quer dizer código de saída 0.

## Condições da rodada

| Item | Valor |
| --- | --- |
| Data | 2026-12-10, em UTC |
| Branch e commit | `fase-8/linha-de-base`, no commit `1d2b815`, com as correções do `aquecer` e do `scripts/e2e.py` ainda sem commit |
| Sistema operacional | Windows 11 |
| Navegador | O Chrome instalado na máquina (`channel: "chrome"`), headless, pelo `@playwright/test` 1.65.2 |
| Janela | 1360 por 900 pixels, `locale` `pt-BR` e fuso `America/Sao_Paulo` |
| Throttling | Nenhum, nem de CPU nem de rede |
| Web | O build do `vite build`, em `<pasta de trabalho>/dist`, servido pelo `vite preview` em `127.0.0.1`, numa porta livre |
| API e worker | A API em `127.0.0.1`, em outra porta livre, e um worker, com `PLATAFORMA_WORKER_POLL_SECONDS` igual a 0.5 |
| Banco | Postgres 17 em contêiner Podman. O `scripts/e2e.py` cria um banco novo por rodada e apaga o banco no fim |
| Avaliador e geradores | Fake (`PLATAFORMA_EVALUATOR=fake`) |
| Jira | Snapshot (`JIRA_ACCESS=snapshot`), com o card `PSR-980` gravado pelo script |
| Confluence | Local (`PLATAFORMA_CONFLUENCE_LOCAL_DIR`) |
| Usuário | `ana`, no modo de autenticação `dev`. O mesmo usuário dispara e aprova, como no standalone |
| Aquecimento | O teste de desempenho abre `/entrar` uma vez antes das medidas. Cada jornada chama o `aquecer` antes de ligar o observador do INP |
| Testes | 4, em sequência, num worker do Playwright, numa rodada sozinha na máquina. Os 4 passaram |

## Como regenerar os números

Rode o comando na raiz do repo:

```sh
GITHUB_TOKEN=$(gh auth token) TEST_DATABASE_URL=<servidor Postgres> uv run python scripts/e2e.py <pasta de trabalho> <pasta de saída>
```

Os quatro JSON saem na `<pasta de saída>`: `desempenho.json`, `jornada-issue-completa.json`, `jornada-builder-agente.json` e `jornada-builder-workflow.json`. Os JSON desta página estão em `docs/evidencias/fase-8/linha-de-base/`.

O script tem este comportamento:

- Ele cria um banco `e2e_<12 caracteres de um uuid>` no servidor de `TEST_DATABASE_URL` e apaga o banco no fim. O usuário da URL precisa poder criar banco.
- Ele pede ao sistema duas portas livres em `127.0.0.1`, uma para a API e outra para a web.
- Ele roda `plataforma db upgrade` e `plataforma mandates load-yaml`. Depois, ele roda o `tsc -b` e faz o build da web com o `vite build`, em `<pasta de trabalho>/dist`.
- Ele sobe a API, o worker e o `vite preview`, que serve `<pasta de trabalho>/dist`.
- Ele passa o endereço da API ao `vite preview` em `PLATAFORMA_API_URL`, que `web/vite.config.ts` lê. O proxy de `/api` do `vite preview` aponta para esse endereço. Sem a variável, o proxy aponta para `http://127.0.0.1:8000`.
- Ele aborta se a API, o worker ou a web saírem antes de ficarem prontos.
- Ele falha a rodada quando a API, o worker ou a web saem durante os testes. Nesse caso, ele imprime `processo saiu durante os testes` e sai com 1, mesmo com o Playwright verde. Com o Playwright vermelho, ele sai com o código do Playwright.
- Ele não lê o `.env`. Os processos que ele sobe não herdam as variáveis que começam com `ATLASSIAN`, `JIRA`, `LLM`, `ANTHROPIC`, `PLATAFORMA` e `DATABASE`.
- Ele grava `api.log`, `worker.log` e `web.log` na `<pasta de trabalho>`. Ele aponta os resultados do Playwright para `<pasta de trabalho>/test-results`.
- Ele roda os comandos sem shell, com `uv run` e com `node node_modules/...`. Os argumentos depois das duas pastas chegam intactos ao `playwright test`, mesmo com espaço ou `|`.
- Quando o Playwright roda e nenhum processo sai, o script sai com o código de saída do Playwright.
- A linha `banco <nome> apagado` só traz `rc=<código>` quando o Playwright rodou. O código dessa linha é o mesmo com que o script sai. Quando o Playwright não roda, a rodada falha, a linha não traz código, e a causa sai depois dela, no stderr.

Com pastas de trabalho diferentes, duas rodadas podem rodar ao mesmo tempo. Cada rodada tem as próprias portas, o próprio banco, o próprio build e os próprios resultados do Playwright. Duas rodadas simultâneas passaram, uma com 4 testes e a outra com 3 (medido).

Os números desta página vêm de uma rodada sozinha na máquina. O Chrome precisa estar instalado, porque a configuração usa `channel: "chrome"`. Sem `GITHUB_TOKEN`, o Playwright pula as duas jornadas do Builder.

## O que ficou fora

- **A criação de uma Skill.** Pelo [guia do Builder](../../manual/guias/pedir-ao-construtor.md#pedir-uma-habilidade-que-não-existe), o Builder abre uma solicitação de implementação no GitHub, e uma pessoa desenvolvedora implementa a Skill. Nenhum passo desse caminho foi medido.
- **O pedido de agente com o modelo real.** Ele espera o `llm check` com o modelo real.
- **Os passos depois do rascunho.** Os 4 passos foram contados e não rodaram.
- **O LCP na instalação do compose.** A meta da 8F vale nessa instalação, que a unidade 8.2 entrega.
- **O INP nas telas de edição.** Essas telas são os editores da 8G.
