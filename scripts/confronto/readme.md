# Medição do confronto das regras

O `medir.py` diz quantas contradições entre mandates o confronto deixa passar e quantos falsos alarmes ele dá, por tipo. Ele roda o mesmo código da plataforma: o prompt, o detector de limites, a conferência dos trechos e a chance de corrigir. Não usa o banco nem o Jira.

## Rodar

Com o Claude Code instalado e logado nesta máquina, sem ponte e sem contêiner:

```
uv run python scripts/confronto/medir.py --saida data/confronto/opus.jsonl
```

O modelo é o do nível forte, `opus`. São 76 casos, com uma ou duas chamadas ao modelo em cada um. Cada chamada consome a sua conta. Para começar com menos, use `--tipo papel`, que roda 12 casos.

Pelo gateway, ponha a chave na variável `CONFRONTO_CHAVE_DO_GATEWAY` e rode:

```
uv run python scripts/confronto/medir.py --gateway https://gateway.exemplo --formato anthropic --modelo NOME_DO_FORTE
```

Outras opções:

- `--sem-modelo`: mede só o que o código acha. Não custa nada.
- `--vezes 3`: roda cada caso três vezes, porque o modelo responde de outro jeito a cada vez.
- `--paralelo 2`: casos ao mesmo tempo. O padrão é 4.
- `--relatorio ARQUIVO`: mostra de novo o relatório de uma saída.

Se a medição parar no meio, rode o mesmo comando com a mesma `--saida`: só roda o que falta ou falhou. A saída de outro modelo, de outros casos ou de outra versão do `confronto.py` ou do `limites.py` é recusada.

## Ler o relatório

- **Achadas:** casos com contradição em que um item cita as duas frases que se chocam.
- **Despercebidas:** os outros casos com contradição.
- **Achadas pelo código:** quantas das achadas vieram do detector de limites, sem depender do modelo.
- **Falsos alarmes:** casos sem contradição que geraram algum item.
- **Itens a mais:** itens, nos casos com contradição, que não são a contradição esperada.

O caso em que o modelo não respondeu fica fora das taxas e aparece à parte. A saída `.jsonl` traz cada item com os trechos, para conferir à mão.

## Os casos

O `casos.toml` tem 38 pares: 4 de valor, prazo, ordem, exceção e estado, e 6 de papel, condição e termo. Cada par vira um caso com contradição e um gêmeo quase igual, sem contradição. Assim, um modelo que acusa tudo não parece bom. Seis mandates de outros assuntos acompanham cada caso.

Os casos foram escritos para esta medição e não vêm de mandates reais. Com 4 a 6 casos por tipo, um caso muda a taxa do tipo em 17 a 25 pontos: use-a para ver onde o confronto falha, não como número exato. Os textos são curtos, e uma execução real traz mais texto. Por isso, a taxa real pode ser pior.

Para acrescentar um caso, copie um `[[par]]` e atualize a contagem em `tests/test_medir_confronto.py`.

## O que o código acha sozinho

Medido com `--sem-modelo`:

| Tipo | Achadas | Falsos alarmes |
| --- | --- | --- |
| valor | 2/4 | 1/4 |
| prazo | 1/4 | 0/4 |
| papel, condição, ordem, exceção, estado e termo | 0/30 | 0/30 |

O detector acha o choque de número ou data só quando as duas regras citam o mesmo valor, como "até 256 KB" e "a partir de 256 KB". Valores diferentes para a mesma coisa, como 99,9% e 99,5%, dependem do modelo. O falso alarme é de duas regras com o mesmo número e assuntos diferentes: o envio de arquivos e o tamanho do log.

## O resultado com o modelo

Medido em 25/12/2026 com o `opus` do Claude Code 2.1.357, no commit `58246f7`, uma vez cada caso. Custo informado: US$ 1,74.

| Tipo | Achadas | Falsos alarmes |
| --- | --- | --- |
| valor | 4/4 | 1/4 |
| prazo | 4/4 | 0/4 |
| papel | 6/6 | 0/6 |
| condição | 6/6 | 0/6 |
| ordem | 4/4 | 1/4 |
| exceção | 4/4 | 0/4 |
| estado | 4/4 | 0/4 |
| termo | 6/6 | 0/6 |
| Total | 38/38 | 2/38 |

Nenhuma contradição passou. Isso não prova que nenhuma passa: os casos são curtos e diretos, e 38 acertos ainda são compatíveis com até uns 8% de contradições perdidas em casos do mesmo tipo.

Os falsos alarmes:

- `valor-4-sem`: vem do código. O modelo viu que os assuntos são diferentes, mas a plataforma deixa o item para o arquiteto confirmar.
- `ordem-4-sem`: vem do modelo e é discutível. A migração roda antes da subida, e a versão anterior precisa estar pronta para voltar: se a migração não for compatível com ela, a volta falha. O caso tem uma tensão que não era para ter.
