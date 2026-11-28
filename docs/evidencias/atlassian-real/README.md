# Evidência: integração com o Jira Cloud real

Esta página registra o que rodou contra um site Jira Cloud real em 2026-11-27. Para cada fato, ela dá o que foi feito, o resultado e onde conferir. As linhas com fase `atlassian-real` do `decisions.tsv` registram a mesma sessão.

Nenhum segredo aparece aqui. O API token, o e-mail da conta e o client secret do app OAuth ficam no `.env`, que o Git ignora.

## Site de teste

| Item | Valor |
| --- | --- |
| Site | `jbravobr.atlassian.net`, no plano gratuito |
| cloudId | `892cd2d5-ba1e-4d30-81d0-749fb4445fa8` |
| Projeto | `PSR`, company-managed, criado pelo template scrum classic |
| Campo de critérios de aceite | **Critérios de aceite**, do tipo parágrafo, com o ID `customfield_10046`, nas telas do projeto `PSR` |
| Contas | Uma só. A usuária dev `ana` da plataforma se conectou com ela. |

O site gratuito é desativado depois de 120 dias sem uso.

## Preparação do site

Um script de uso único preparou o site pela API REST, com o API token. O script ficou fora do repositório. Ele criou o projeto, o campo e 12 issues a partir dos snapshots de `eval/seed/solution_architect.yaml`. Cada caso da semente virou uma issue, na ordem dos casos:

| Caso | Chave no snapshot | Chave no site | Tipo |
| --- | --- | --- | --- |
| `sa-01` | PSR-501 | PSR-1 | Story |
| `sa-02` | PSR-431 | PSR-2 | Story |
| `sa-03` | PSR-503 | PSR-3 | Story |
| `sa-04` | PSR-504 | PSR-4 | Story |
| `sa-05` | PSR-505 | PSR-5 | Story |
| `sa-06` | PSR-506 | PSR-6 | Story |
| `sa-07` | PSR-507 | PSR-7 | Epic |
| `sa-08` | PSR-508 | PSR-8 | Story |
| `sa-09` | PSR-509 | PSR-9 | Story |
| `sa-10` | PSR-510 | PSR-10 | Story |
| `sa-11` | PSR-511 | PSR-11 | Story |
| `sa-12` | PSR-512 | PSR-12 | Story |

Para conferir, abra as issues no site.

## Mapeamento de campos

| O que foi feito | Resultado | Onde conferir |
| --- | --- | --- |
| `uv run plataforma jira-fields scan --project PSR`, com `ApiTokenAccess` | O rascunho do TOML saiu do Jira real. | Rode o comando de novo com `JIRA_BASE_URL`, `JIRA_EMAIL` e `JIRA_API_TOKEN` no `.env`. |
| `uv run plataforma jira-fields check` | A saída trouxe `PSR: acceptance_criteria -> customfield_10046` e `ok: mapeamento resolvido`. | `config/jira_fields.toml` e o mesmo comando |

O site real expôs um defeito no exemplo de mapeamento. O exemplo fixava o Epic em `customfield_10042`. No site real, esse ID é o campo **Status pages**, um array do Service Management. `check` passava mesmo assim, porque só confere se o ID existe. O commit `096e01b` corrigiu o exemplo: `config/jira_fields.toml` passou a refletir o site, e os testes passaram a ler `tests/fixtures/jira_fields.toml`. A falta de conferência de nome e de tipo continua aberta em [Pendências conhecidas](../../plano.md#pendências-conhecidas).

## Leitura das issues

| O que foi feito | Resultado | Onde conferir |
| --- | --- | --- |
| Leitura de `summary`, `description` e `acceptance_criteria` das 12 issues, com conversão por `adf_to_text` | Os 36 campos batem com os snapshots do gabarito, com 0 diferenças. A comparação usou `same_text`, de `src/plataforma/proposals/rules.py`, que ignora diferenças de espaço em branco. | Linha `2026-11-27T15:37:11Z` do `decisions.tsv` |
| `uv run plataforma evaluate <ISSUE> --fake`, com leitura pelo Jira real | PSR-1 deu `pass` em ARQ-014 e em ARQ-021. PSR-2 deu `fail` nos dois. É o mesmo resultado dos rótulos dos casos `sa-01` e `sa-02`. | Rode o comando de novo para PSR-1 e PSR-2. |

## Suposições de `tests/atlassian.py`

A Atlassian falsa de `tests/atlassian.py` codifica suposições sobre a API do Jira. A linha `suposicoes` de `.audit/fase-3b.tsv` lista essas suposições. Todas as que o site real permite testar se confirmaram:

| Suposição | Resultado no Jira real |
| --- | --- |
| O editmeta traz `type`, `system` e `custom` em `fields.<id>.schema`. | Confirmada. |
| `description` e os campos textarea são texto rico em ADF. `summary` é texto plano. | Confirmada. Pelo editmeta real, `description` e **Critérios de aceite** são rich_text, e `summary` é plain_text. `field_kind`, em `src/plataforma/proposals/writers.py`, faz essa classificação. |
| Um campo fora da tela não aparece no editmeta. | Confirmada. O writer levanta `WriteForbiddenError`. |
| O GET da issue devolve o mesmo ADF entre leituras sem edição. | Confirmada. O `canonical_hash` do ADF não mudou entre leituras, nem antes nem depois de uma escrita. |
| O PUT de uma string num campo ADF responde 400. | Confirmada, com a mensagem "Operation value must be an Atlassian Document". |
| O PUT numa issue inexistente responde 404. | Confirmada. |
| O PUT válido responde 204. | Confirmada. |
| A resposta de token traz `scope` separado por espaço, e `accessible-resources` lista os escopos por site. | Confirmada no fluxo OAuth abaixo. |
| O PUT sem permissão responde 403. | Não testada. O teste precisa de um usuário sem permissão, e o site tem uma conta só. |

## Fluxo OAuth e escrita da fase 3

A API, o worker e a web rodaram em modo dev, com o avaliador e o proponente fake, `JIRA_ACCESS=oauth` e o banco `plataforma_atlassian`. A usuária `ana` conectou o Jira pela tela de consentimento real da Atlassian. Os passos e os resultados foram estes:

1. A conexão ficou `connected`, com `can_write: true` e os escopos gravados `offline_access read:jira-work write:jira-work`.
2. O refresh com rotação do token rodou várias vezes. O `updated_at` da conexão avançou de 15:38:47Z para 15:40:26Z, e a conexão continuou `connected`.
3. A avaliação de PSR-2 deu `fail` em ARQ-014 e em ARQ-021.
4. A proposta para ARQ-014, no campo **Description**, ficou `pending`, com o run em `waiting`.
5. A aprovação com o hash `000…` recebeu 409 `payload_mismatch`.
6. A aprovação com o hash exibido levou a proposta de `approved` a `writing` e a `applied`, em cerca de 3 segundos.
7. O changelog de PSR-2 no Jira mostra a alteração de `description` às 15:39:33Z, pela conta da usuária.
8. A reavaliação de PSR-2 deu `pass` em ARQ-014.
9. A segunda proposta, para ARQ-021 no campo **Critérios de aceite**, partiu de um valor-base vazio. Antes da aprovação, o campo foi editado à mão no Jira, com um PUT que respondeu 204.
10. A segunda proposta foi aprovada e terminou `stale`. O Jira manteve a edição manual.

Os logs do worker e da API não mostraram erro.

Para conferir, abra o histórico de PSR-2 no site. A linha `2026-11-27T15:40:55Z` do `decisions.tsv` registra o fluxo.

Neste fluxo, a mesma pessoa pediu e aprovou as duas propostas. A escrita com o token de outra pessoa que aprova só rodou contra `httpx.MockTransport`.

## Callback do OAuth em dev

Em dev, cadastre no app OAuth o callback `http://localhost:5173/api/v1/jira/callback`, na porta do Vite, e não na porta 8000 da API. A API redireciona o callback para a página `/jira/retorno` da web. O usuário dev fica no `sessionStorage` da origem 5173, e a página `/jira/retorno` precisa dele para concluir a conexão. O Vite repassa `/api` para a API.

## O que continua sem prova real

- A aprovação por uma segunda pessoa. O site tem uma conta só.
- O `account_id` da conexão, que continua nulo. Ele vem de `/me`, que exige o escopo `read:me`.
- O 403 do PUT, que precisa de um usuário sem permissão.
- O login OIDC contra um provedor de identidade real.
- O modelo real, que é a fase 1B.
