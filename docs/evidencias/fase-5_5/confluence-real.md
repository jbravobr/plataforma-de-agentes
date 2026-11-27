# Evidência: publicação no Confluence real (G5 da fase 5.5)

Esta página registra o que rodou contra o Confluence real do site de teste em 2026-11-27. É a unidade G5 da fase 5.5. Para cada fato, ela dá o que foi feito, o resultado e onde conferir. A linha `2026-11-27T21:31:10Z` do `decisions.tsv`, com fase `fase-5.5-G5`, registra a mesma sessão. A linha `2026-11-27T21:03:19Z`, com fase `atlassian-real`, registra a conexão.

Nenhum segredo aparece aqui. O client secret do app OAuth fica no `.env`, que o Git ignora.

A prova rodou antes da unidade G4. A G4 partiu do commit `133e318`, que registra a prova no `decisions.tsv`.

## Ambiente

| Item | Valor |
| --- | --- |
| Site | `jbravobr.atlassian.net` |
| cloudId | `892cd2d5-ba1e-4d30-81d0-749fb4445fa8` |
| Espaço | `ARQ`, com o id 425988 |
| Página-pai | 426096, a página inicial do espaço `ARQ`. Em `config/platform.toml`, os três agentes geradores publicam nela, com `space_key = "ARQ"` e `parent_id = "426096"`. |
| Issue | PSR-2 |
| Modo | OAuth real, com o gerador fake e o avaliador fake. O conteúdo dos artefatos é de exemplo. |
| Banco | `plataforma_atlassian` |
| Contas | Uma só. A usuária dev `ana` pediu e aprovou todas as propostas. |

## Conexão com os escopos do Confluence

`ana` conectou de novo pelo consentimento real da Atlassian, agora com os escopos do Confluence. A conexão ficou `connected`, com `can_write` e `can_publish` iguais a `true`, e gravou estes 8 escopos:

- `read:confluence-content.all`
- `read:confluence-props`
- `read:jira-work`
- `read:page:confluence`
- `search:confluence`
- `write:confluence-file`
- `write:jira-work`
- `write:page:confluence`

Pela documentação oficial que a G1 leu, criar página, atualizar página e gravar propriedade só existem na API v2. A v2 só lista escopos granulares. Por isso, a plataforma pede `read:page:confluence` e `write:page:confluence`. As linhas `confluence-escopos` de `.audit/fase-5_5-g1.tsv` registram a leitura.

Para gravar os escopos novos, `ana` desconectou e conectou de novo. Na época, a tela do Jira só oferecia **Reconectar** quando faltava `write:jira-work`. Desde o commit `f52d303`, da G4, a tela também oferece **Reconectar** quando falta a publicação no Confluence. A linha `tarefa-3` de `.audit/fase-5_5-g4.tsv` registra a mudança.

## Publicação dos três agentes

`ana` rodou os três agentes geradores em PSR-2 e aprovou as três propostas. As três páginas nasceram sob a página 426096:

| Agente | Página | Anexos | Achados das regras |
| --- | --- | --- | --- |
| `adr_writer` | 360450 | Não medido | ADR-001 a ADR-004 deram três `pass` e um `inconclusive`. |
| `architecture_diagrams`, com os seis tipos de diagrama | 655361 | 18. O SVG do `c4_container` tem 39 953 bytes. | DIA-004 deu `fail`. |
| `dr_planner` | 524292 | 3 | DRP-001 e DRP-003 deram `fail`. |

O resultado tem mais três fatos:

- Cada uma das três páginas tem as propriedades `plataforma.artifact` e `plataforma.payload_hash`.
- PSR-2 ganhou 3 comentários.
- Os achados `fail` não bloquearam a publicação, como pede o desenho.

Para conferir, abra as páginas 360450, 655361 e 524292 no espaço `ARQ` e os comentários de PSR-2 no site.

## Reconciliação

Depois das três publicações, a prova rodou mais duas propostas do ADR:

1. `ana` gerou o ADR de novo e aprovou a proposta. A página 360450 foi à versão 2. A plataforma editou o mesmo comentário, e PSR-2 continuou com 3 comentários.
2. `ana` gerou uma terceira proposta do ADR. Antes da aprovação, a página foi editada à mão no Confluence e foi à versão 3. A proposta, aprovada, terminou `stale`, e a edição manual ficou na página.

Os logs do worker não mostraram erro.

## Chamadas documentadas que a prova exercitou

A G1 leu o OpenAPI oficial do Confluence e do Jira e registrou as chamadas que a plataforma usa, na linha `2026-11-27T20:12:15Z` de `.audit/fase-5_5-g1.tsv`. A prova real exercitou estas:

| Chamada | Uso na plataforma | Resultado no site real |
| --- | --- | --- |
| `GET /wiki/rest/api/content/search`, da API v1, com CQL e `expand` | Ler o espaço da página-pai e as filhas dela | Funcionou. As três páginas nasceram no espaço da página-pai, e a republicação achou a página do ADR. |
| `POST /wiki/api/v2/pages` | Criar a página | Funcionou nas três páginas. |
| `PUT /wiki/api/v2/pages/{id}`, com a versão atual mais 1 | Atualizar a página | Funcionou. A página do ADR foi à versão 2. |
| `GET` e `POST /wiki/api/v2/pages/{page-id}/properties`, e `PUT /wiki/api/v2/pages/{page-id}/properties/{property-id}` | Gravar `plataforma.artifact` e `plataforma.payload_hash` | Funcionou. As três páginas têm as duas propriedades. Na republicação, a propriedade `plataforma.payload_hash` já existia, e o código atualiza a propriedade com o `PUT`. |
| `PUT /wiki/rest/api/content/{id}/child/attachment`, da API v1, com `X-Atlassian-Token: nocheck` | Subir os anexos | Funcionou. A página de diagramas tem 18 anexos, e a do plano de DR tem 3. |
| `GET`, `POST` e `PUT /rest/api/3/issue/{key}/comment`, do Jira | Achar o comentário pelo marcador, criar o comentário e editar o comentário | Funcionou. PSR-2 tem 3 comentários, e a republicação do ADR editou o comentário dele. |
| Escopos do Jira e do Confluence no mesmo consentimento | A conexão única de cada pessoa | Funcionou. A conexão gravou os 8 escopos. |

## Suposições da G1

A linha `2026-11-27T20:12:16Z` de `.audit/fase-5_5-g1.tsv` lista as suposições que a Atlassian falsa codifica, em `tests/fake_confluence.py` e em `tests/atlassian.py`. Nenhum site real as tinha conferido, e o log as marcou INCONCLUSIVO até a G5. Depois da prova real, elas ficam assim:

| Suposição | Resultado no site real |
| --- | --- |
| Pelo gateway, o caminho leva `/wiki`: `ex/confluence/{cloudid}/wiki/rest/api/...` e `ex/confluence/{cloudid}/wiki/api/v2/...`. | Confirmada. As chamadas da v1 e da v2 funcionaram por esse caminho. |
| O `space.id` da v1 é o `spaceId` da v2. | Confirmada. A plataforma lê o `space.id` da página-pai pela v1 e cria a página pela v2 com esse valor. As três páginas nasceram no espaço `ARQ`. |
| `metadata.properties` vem como mapa pela chave, com `key` e `value`, e a chave com ponto funciona. | Em parte. A gravação das chaves `plataforma.artifact` e `plataforma.payload_hash` funcionou. A leitura pela busca CQL ficou sem prova: a republicação também acharia a página do ADR pelo título exato, pela regra da página órfã de `pick_artifact`, em `src/plataforma/confluence/ports.py`. |
| A v2 não aceita escopo clássico. | Sem prova. A prova usou os escopos granulares. |
| A busca CQL omite a página que a pessoa não lê, e 401 e 403 por escopo contam como não lê. | Sem prova. O site tem uma conta só, e a prova não registrou o contexto lido. |
| O `PUT` de página com versão errada responde 409. | Sem prova. Na terceira proposta do ADR, a plataforma achou a versão 3 antes de escrever. A proposta terminou `stale`, e o `PUT` não saiu. |
| Título repetido no espaço responde 400. | Sem prova. |
| O Confluence devolve o storage format do corpo como foi gravado. | Sem prova. A prova não comparou o corpo lido com o corpo gravado. |
| `_links.base` mais `_links.webui` é a URL da página. | Sem prova. A prova não mediu se o link do comentário abre a página. |
| `accessible-resources` pode trazer o mesmo cloudId uma vez por produto. | Sem prova. A conexão gravou os escopos dos dois produtos, mas a resposta de `accessible-resources` não foi registrada. |
| O remote link do Confluence traz `pageId` no `globalId`. | Sem prova. A prova não registrou o contexto lido. |

## O que continua sem prova real

- A aprovação por uma segunda pessoa. O site tem uma conta só. A publicação com o token de outra pessoa só rodou contra `httpx.MockTransport`, em `tests/test_generation_oauth.py::test_the_page_and_the_comment_go_out_with_the_token_of_whoever_approved`.
- O gerador por LLM. A prova usou o gerador fake. O modelo real fica para a fase 1B.
- A página ligada que a pessoa não lê, no contexto real. Esse caso só rodou contra `httpx.MockTransport`, em `tests/test_generation_oauth.py::test_the_context_is_read_with_the_requester_token_and_skips_what_she_cannot_read`.
- A retomada de um worker morto durante a publicação. Esse caso só rodou nos testes, em `tests/test_publishing.py` e em `tests/test_generation_oauth.py`.
- As suposições marcadas "Sem prova" e "Em parte" na tabela acima.

As lacunas estão em [Pendências conhecidas](../../plano.md#pendências-conhecidas).
