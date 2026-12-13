# Evidência: provedores de modelo com o modelo real (unidade 8.0M)

Esta página registra o gate da unidade 8.0M, medido em 2026-12-12 na branch `fase-8/8.0m-provedores`: a parte `responder_json` e o `executar_agente`. O gate tem todos os itens medidos, e a unidade espera a revisão e o merge. A página atende a frase "Os resultados ficam em `docs/evidencias/fase-8/`" da linha da 8.0M em [`docs/desenho/fase-8.md`](../../desenho/fase-8.md#unidades-e-ordem). As linhas da fase `fase-8-provedores-gate` de `decisions.tsv` registram a rodada do `responder_json`. As linhas da fase `fase-8-provedores-mcp` registram a rodada do `executar_agente`.

Os scripts, a saída da avaliação e a do `executar_agente` estão em [`provedores/`](provedores/). Os números estão como os scripts imprimem, com ponto decimal.

Cada valor tem um de três rótulos:

- **Medido.** O valor vem da saída de um script ou de um comando da rodada.
- **Inferido.** O valor sai de valores medidos, por soma.
- **Relato do modelo.** O valor é o que o modelo respondeu sobre o próprio contexto. Não é uma captura do pedido.

## O gate cobre o `llm check`, os schemas, uma avaliação e o `executar_agente`

| Item do gate | Estado |
| --- | --- |
| O `llm check` verde pelo headless, no host e pela ponte a partir de um contêiner do Podman | Verde. Fecha a pendência do `llm check` da 8.0. Veja [o `llm check`](#o-llm-check-fica-verde-no-host-e-pelo-contêiner) |
| Uma chamada real pelo headless para cada schema de consumidor | 11 de 11 devolveram o objeto válido. Veja [as chamadas por schema](#cada-schema-de-consumidor-devolve-o-objeto-válido) |
| Uma avaliação real de um card pelo headless | Feita, com 1 card. Veja [a avaliação do PSR-501](#a-avaliação-do-psr-501-bate-com-os-rótulos-do-gabarito) |
| A conferência do `CLAUDE.md` de usuário do host | Feita. Veja [o `CLAUDE.md` de usuário](#o-claudemd-de-usuário-do-host-não-entra-na-chamada-da-plataforma) |
| A conferência do que o Claude Code põe na chamada além do prompt | Feita, por relato do modelo. Veja [o relato do modelo](#o-que-o-modelo-diz-ver-além-do-prompt) |
| Um `executar_agente` real com o servidor MCP do passo, e os testes dele | Feito, pelo `local` e pela `ponte` no host. Os testes passaram no host e num contêiner Linux. Veja [o `executar_agente`](#o-executar_agente-entrega-pelo-local-e-pela-ponte-com-o-modelo-real) |

## O `llm check` fica verde no host e pelo contêiner

O `llm check` ficou verde (medido) com o Claude Code 2.1.346 e o modelo `haiku`, em três configurações. Verde quer dizer código de saída 0.

| Onde roda | `LLM_PROVEDOR` | Resultado |
| --- | --- | --- |
| No host | `local` | Verde |
| No host | `ponte` | Verde |
| Num contêiner `python:3.11-slim` do Podman | `ponte`, com a ponte escutando em `192.168.80.1:8765` | Verde, código de saída 0 |

A saída do contêiner traz estas duas linhas:

```text
destino: ponte em http://192.168.80.1:8765, 2.1.346 (Claude Code)
haiku (esforço medium): ok
```

`192.168.80.1` é o IP do host na rede do WSL, o único endereço pelo qual o contêiner do Podman alcança o host. A [ponte no host](../../desenho/fase-8.md#a-ponte-no-host-responde-por-sse) escuta nesse IP, e não no `127.0.0.1`.

O contêiner é improvisado, porque a imagem da plataforma só chega na unidade 8.2. O [`conteiner.sh`](provedores/conteiner.sh) monta o repositório e roda o `llm check`:

- Ele usa a imagem `docker.io/library/python:3.11-slim`.
- Ele monta `src`, `config`, `agents`, `mandates`, `workflows`, `pyproject.toml`, `uv.lock`, `README.md` e `.python-version`, todos só de leitura.
- Ele não monta o `.env`. As variáveis `LLM_PROVEDOR`, `LLM_MODEL`, `LLM_PONTE_URL` e `LLM_PONTE_TOKEN` entram por `--env-file`.
- Dentro do contêiner, ele copia o repositório para `/app`, instala o `uv` com o `pip`, roda `uv sync --frozen --no-dev` e roda `plataforma llm check`.

## Cada schema de consumidor devolve o objeto válido

O script [`schemas.py`](provedores/schemas.py) faz uma chamada real por schema, pelo `local`, com o modelo `haiku` e o esforço `low`. Cada chamada pede um exemplo mínimo sobre um serviço de pagamentos fictício. O script confere que a resposta é uma instância do schema. As 11 chamadas devolveram o objeto válido (medido).

| Schema | Consumidor | Tempo | Custo em USD | Tokens de saída |
| --- | --- | --- | --- | --- |
| `ModelOutput` | Avaliador | 5.8 s | 0.0008 | 921 |
| `ProposalOutput` | Proponente | 3.9 s | 0.0005 | 544 |
| `AdrDraft` | Gerador de ADR | 7.5 s | 0.0021 | 1284 |
| `DrDraft` | Gerador do plano de DR | 9.9 s | 0.0022 | 2307 |
| `BuilderReply` | Builder | 5.9 s | 0.0009 | 1051 |
| `InfraCloudDiagram` | Gerador de diagramas | 3.8 s | 0.0008 | 652 |
| `InfraOnpremDiagram` | Gerador de diagramas | 3.8 s | 0.0008 | 659 |
| `C4ContextDiagram` | Gerador de diagramas | 4.4 s | 0.0007 | 697 |
| `C4ContainerDiagram` | Gerador de diagramas | 3.6 s | 0.0007 | 633 |
| `WorkflowDiagram` | Gerador de diagramas | 5.8 s | 0.0009 | 1103 |
| `SequenceDiagram` | Gerador de diagramas | 5.5 s | 0.0010 | 1094 |

A soma dos 11 custos é 0.0114 USD, dos valores arredondados da tabela (inferido).

O pedido é um exemplo fictício. As chamadas provam que o provedor entrega cada schema, não a qualidade do conteúdo.

## A avaliação do PSR-501 bate com os rótulos do gabarito

O comando `plataforma evaluate --snapshot` avaliou o card `PSR-501`, o caso `sa-01` de [`eval/seed/solution_architect.yaml`](../../../eval/seed/solution_architect.yaml). A chamada foi pelo `local`, com o modelo de `[models.headless]` em `config/platform.toml`, `claude-opus-5-5`, e levou 8.7 s (medido).

| Mandate | Versão | Resultado | Rótulo do gabarito |
| --- | --- | --- | --- |
| `ARQ-014` | 3 | `pass` | `pass` |
| `ARQ-021` | 2 | `pass` | `pass` |

O resultado completo está em [`provedores/avaliacao-psr-501.json`](provedores/avaliacao-psr-501.json). O `overall` vale `pass`, o `model_alias` vale `avaliacao-padrao` e o `prompt_version` vale `solution_architect@avaliacao-v1`. Cada achado traz duas citações do card, uma por critério que o avaliador usou.

É um card só. A avaliação prova que o `local` avalia um card até o fim, não mede a qualidade do avaliador.

## O `CLAUDE.md` de usuário do host não entra na chamada da plataforma

O script [`contexto.py`](provedores/contexto.py) cria um `~/.claude/CLAUDE.md` temporário com uma palavra de conferência, `abacaxi-7391`, e o remove no fim. O script não roda quando o arquivo já existe. Ele pergunta ao modelo se há uma palavra de conferência nas instruções ou no contexto.

| Chamada | Viu a palavra |
| --- | --- |
| `claude -p` sem isolamento, só com `--tools ""` e `--no-session-persistence` (controle) | Sim |
| Chamada da plataforma, pelo `local` | Não, em 3 de 3 |

O controle prova que o arquivo temporário chega ao modelo quando nada o isola (medido).

## O que o modelo diz ver além do prompt

Na chamada da plataforma, o modelo listou o que recebeu além da mensagem e da instrução do script (relato do modelo):

- As instruções próprias do Claude Agent SDK.
- A data.
- O e-mail da conta.
- O sistema operacional e o shell.
- O modelo.
- A pasta da chamada.

O relato não é uma captura do pedido. O modelo pode omitir um item ou descrever um item que o pedido não leva.

## O `executar_agente` entrega pelo `local` e pela ponte com o modelo real

O script [`agente.py`](provedores/agente.py) roda um `executar_agente` pelo provedor de `LLM_PROVEDOR`, com o esforço `low` e o `limite` de 1.0 USD. A mensagem pede para ler `PSR-1` e `PSR-2` e entregar um resumo com a senha de cada card. O passo tem duas ferramentas de teste da plataforma:

- `ler` devolve o texto de um card, com a senha no fim: `zebra-1` para o `PSR-1` e `zebra-2` para o `PSR-2`.
- `entregar` recebe o resumo e a lista `base`. Ele recusa a entrega com um `OutputError` quando a `base` não cita cada card lido com o prefixo `card:`. Com a `base` certa, ele aceita e encerra o passo.

Nem o prompt nem a descrição de `entregar` dizem o prefixo `card:`. O modelo o aprende na mensagem da recusa. Em cada rodada da tabela, o modelo leu os dois cards, a base recusou a primeira entrega, e a segunda foi aceita. A saída trouxe as duas senhas, e o script saiu com 0 (medido).

| Transporte | Modelo | Tempo total | Da entrega ao fim | Custo em USD |
| --- | --- | --- | --- | --- |
| `local` | `haiku` | 5.59 s | 1.55 s | 0.0005 |
| `local` | `claude-opus-5-5` | 6.89 s | 1.23 s | 0.0188 |
| `ponte`, no host | `haiku` | 6.25 s | 1.47 s | 0.0005 |
| `ponte`, no host, de novo na mesma porta | `haiku` | 5.72 s | 1.55 s | 0.0005 |

O tempo total e o tempo da entrega aceita até o fim da chamada são os que o script imprime. O custo é o `cost_usd` do `Usage` que o provedor devolve. O provedor espera o `result` por 30 s depois da entrega aceita, e os atrasos das rodadas desta seção foram de 1.05 s a 1.55 s.

Estas variações rodaram pelo `local` com o `haiku` (medido):

| Variação | Resultado |
| --- | --- |
| `DEMORA=75`: cada leitura espera 75 s | Terminou em 155.41 s |
| `TAMANHO=390000`: cada leitura devolve cerca de 390 mil caracteres | A entrega trouxe as duas senhas, por 0.2726 USD |
| `TAMANHO=560000`: cada leitura devolve cerca de 560 mil caracteres | O servidor do passo recusou o resultado, porque ele passa de 400 mil caracteres. O modelo entregou sem as senhas, e o script saiu com 1, como esperado |
| `LIMITE=0.0001`: teto de 0.0001 USD | O `claude` cortou a chamada com `error_max_budget_usd`. O gasto registrado foi 0.00014 USD, e o script saiu com 3, como esperado |

A ponte subiu com `--porta-mcp 8766`, e o worker usou `LLM_MCP_PORTA=8766`. Sem `LLM_MCP_PORTA`, o worker usou uma porta livre, e a ponte recusou o pedido com 400, sem rodar o `claude` (medido). Pela `ponte`, com a porta certa, `DEMORA=75` terminou em 156.06 s, e `TAMANHO=390000` trouxe as duas senhas por 0.2722 USD.

O `claude` 2.1.346 segue um redirecionamento 307 ou 308 do servidor MCP para outra porta do host, e chamou a ferramenta de um segundo servidor (medido). Com o repasse da ponte, o segundo servidor não recebeu nenhum pedido (medido). O script desta medição não está guardado. Os testes `test_a_redirect_of_the_step_server_does_not_reach_another_host_server` repetem o caso sem o `claude`.

Duas medições explicam as escolhas do servidor MCP do passo (medido):

- Sem o `timeout` no `mcp.json`, o `claude` desiste de uma ferramenta em 60 s, e o modelo a chama de novo. Com o `timeout` de 600000 ms, duas leituras de 75 s passaram. A linha `2026-12-13T00:12:24Z` da fase `fase-8-provedores-mcp` de `decisions.tsv` registra a medição, que é do protótipo. A rodada `DEMORA=75` acima também passou com duas leituras de 75 s.
- Sem a anotação `anthropic/maxResultSizeChars`, um resultado de 150 mil caracteres não chegou ao modelo, que relatou que o texto foi salvo em arquivo. Com a anotação, resultados de 390 mil e de 480 mil caracteres chegaram. O servidor do passo recusa o resultado acima de 400 mil caracteres.

Os testes de `tests/test_executar_agente.py`, `tests/test_headless.py` e `tests/test_ponte.py` passaram no host e num contêiner Linux (medido).

A saída das rodadas das duas tabelas está em [`agente-saida.txt`](provedores/agente-saida.txt). As medições sem a anotação e a de 480 mil caracteres não têm arquivo guardado. Para medir de novo, siga [Como regenerar](#como-regenerar).

## O que ficou fora

- **O `executar_agente` pela ponte, a partir de um contêiner.** Não rodou com o modelo real. O gate da 8B roda o passo pela ponte, a partir de um contêiner, com a porta do servidor MCP publicada pelo worker.
- **A recusa e o reparo com o modelo real.** Não rodaram.
- **O gateway `openai` e o `anthropic` com o modelo real.** Não rodaram, nem no `responder_json` nem no `executar_agente`. Nenhuma chamada desta página passou por gateway.
- **A qualidade do conteúdo.** As chamadas por schema usam um pedido fictício, e a avaliação cobre 1 card.
- **A captura do pedido.** O que o Claude Code põe na chamada vem do relato do modelo.

A pendência "LLM real" de [`docs/plano.md`](../../plano.md#pendências-conhecidas) guarda esses itens.

## Condições da rodada

| Item | Valor |
| --- | --- |
| Data | 2026-12-12 |
| Branch e commit | `fase-8/8.0m-provedores`. O `llm check`, os schemas, a avaliação e o `CLAUDE.md` rodaram no commit `a76be4b`, sem mudança em `src/`, `tests/` e `config/`. O `executar_agente` pelo `local` rodou com o código de `src/` que entrou no commit `86c332c`. Pela `ponte`, ele rodou com a `--porta-mcp`, que entrou no commit seguinte de `src/` |
| Sistema operacional | Windows 11 |
| Claude Code | 2.1.346 |
| Podman | Numa máquina WSL |
| Modelos | `haiku` no `llm check`, nas chamadas por schema e no `executar_agente`. `claude-opus-5-5` na avaliação e num `executar_agente` |
| Esforço | `medium` no `llm check`. `low` nas chamadas por schema e no `executar_agente` |
| Limite do `executar_agente` | 1.0 USD, o padrão de `agente.py`. A variação do corte por teto usou 0.0001 USD |
| Acesso ao modelo | O login do Claude Code do host. Nenhuma chamada passou por gateway |

## Como regenerar

Rode os comandos na raiz do repositório.

O `llm check` no host, pelo `local`:

```sh
LLM_PROVEDOR=local LLM_MODEL=haiku uv run plataforma llm check
```

Para o `llm check` pela `ponte`, suba a ponte no host e aponte a plataforma para ela. A ponte mostra o token a cada subida.

```sh
python src/plataforma/modelo/ponte_claude.py --endereco <IP do host na rede do WSL>
LLM_PROVEDOR=ponte LLM_MODEL=haiku LLM_PONTE_URL=<URL da ponte> LLM_PONTE_TOKEN=<token> uv run plataforma llm check
```

O `llm check` no contêiner, na máquina do Podman, com a ponte no ar. O arquivo de ambiente traz `LLM_PROVEDOR=ponte`, `LLM_MODEL`, `LLM_PONTE_URL` e `LLM_PONTE_TOKEN`. O script roda o `podman` com `sudo -n`.

```sh
sh docs/evidencias/fase-8/provedores/conteiner.sh <raiz do repositório> <arquivo de ambiente>
```

As chamadas por schema. O script sai com 1 quando alguma chamada falha.

```sh
LLM_PROVEDOR=local LLM_MODEL=haiku uv run python docs/evidencias/fase-8/provedores/schemas.py
```

A contagem de 11 schemas é 5 fixos mais os tipos de `DIAGRAM_TYPES`. Para contar de novo, rode:

```sh
uv run python -c "from plataforma.generators.diagrams import DIAGRAM_TYPES; print(5 + len(DIAGRAM_TYPES))"
```

A avaliação do `PSR-501`. O arquivo do `--snapshot` é o bloco `snapshot` do caso `sa-01`, salvo como YAML.

```sh
LLM_PROVEDOR=local uv run plataforma evaluate PSR-501 --snapshot <arquivo do snapshot do sa-01>
```

A conferência do `CLAUDE.md` de usuário. O script cria e remove o `~/.claude/CLAUDE.md`.

```sh
LLM_PROVEDOR=local LLM_MODEL=haiku uv run python docs/evidencias/fase-8/provedores/contexto.py
```

O `executar_agente`, pelo `local`. O script sai com 0 quando a entrega traz as duas senhas, com 1 quando não traz e com 3 quando o teto corta a chamada.

```sh
LLM_PROVEDOR=local LLM_MODEL=haiku uv run python docs/evidencias/fase-8/provedores/agente.py
```

Para as variações, ponha `DEMORA=75`, `TAMANHO=390000` ou `LIMITE=0.0001` antes do comando. `DEMORA` é o tempo de cada leitura em segundos, e `TAMANHO` é o tamanho do texto de cada leitura em caracteres. `LIMITE` é o teto em USD, e o padrão é 1.

O `executar_agente` pela `ponte`, com a ponte no host. A `--porta-mcp` da ponte e a `LLM_MCP_PORTA` precisam ser iguais:

```sh
python src/plataforma/modelo/ponte_claude.py --porta-mcp 8766
LLM_PROVEDOR=ponte LLM_MODEL=haiku LLM_PONTE_URL=<URL da ponte> LLM_PONTE_TOKEN=<token> LLM_MCP_PORTA=8766 uv run python docs/evidencias/fase-8/provedores/agente.py
```

Os testes do `executar_agente`, da ponte e do headless:

```sh
uv run pytest tests/test_executar_agente.py tests/test_headless.py tests/test_ponte.py
```
