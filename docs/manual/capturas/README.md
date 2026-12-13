# Capturas do manual

Os scripts desta pasta geram as imagens de `docs/manual/imagens/` com a web de verdade, rodando contra a API e o worker de verdade, com dados de exemplo. Rode de novo quando uma tela mudar.

- `capturar.py` cria o banco `pd_manual`, grava os dados de exemplo, sobe os processos, roda o navegador, para os processos e apaga o banco.
- `capturar.mjs` dirige o Chrome instalado com `playwright-core` e grava as imagens.

## Pré-requisitos

- Um servidor Postgres de desenvolvimento. A variável `TEST_DATABASE_URL` aponta para ele, com um usuário que cria e apaga bancos. Não grave a senha em arquivo do repositório.
- `uv`, Node.js e o Google Chrome instalados.
- As dependências da web instaladas: `npm ci` em `web/`.
- Uma pasta fora do repositório com `playwright-core`. Por exemplo:

  ```sh
  mkdir -p ~/manual-navegador
  cd ~/manual-navegador
  npm init -y
  npm install playwright-core
  ```

- As portas 8000, 5173 e 8765 livres.

## Rodar tudo

Na raiz do repositório:

```sh
uv run python docs/manual/capturas/capturar.py tudo <pasta de trabalho> <pasta do navegador>
```

A `<pasta de trabalho>` recebe as issues de exemplo, o Jira e o Confluence locais e os logs dos processos. O script apaga e recria essa pasta. No fim, ele imprime quantas imagens gravou e os erros de console, e apaga o banco `pd_manual`.

## Recapturar uma parte

As seções rodam nesta ordem, e cada uma usa o que as anteriores deixaram no banco: `inicio`, `tutorial`, `jira`, `feedback`, `correcao`, `geracao`, `workflow`, `regras`, `importacao`, `gabaritos`, `catalogo`, `builder` e `limites`.

1. Suba os processos num terminal e deixe-o aberto:

   ```sh
   uv run python docs/manual/capturas/capturar.py subir <pasta de trabalho>
   ```

2. Em outro terminal, capture as seções, na ordem:

   ```sh
   uv run python docs/manual/capturas/capturar.py telas <pasta de trabalho> <pasta do navegador> inicio tutorial
   ```

3. Feche o primeiro terminal e apague o banco:

   ```sh
   uv run python docs/manual/capturas/capturar.py apagar
   ```

## O que é simulado

O ambiente roda com `PLATAFORMA_ENV=local`, `PLATAFORMA_AUTH_MODE=dev`, `JIRA_ACCESS=snapshot` e `PLATAFORMA_EVALUATOR=fake`. Nada fala com Jira, Confluence, GitHub ou modelo de linguagem reais.

- As issues PSR-700 a PSR-740 são arquivos YAML. A página "Visão do sistema de pedidos" fica no Confluence local.
- O avaliador, o proponente, os geradores e o assistente do Construtor são os fakes da plataforma.
- O GitHub é o de `tests/fake_github.py`, servido em `http://127.0.0.1:8765` com o token de teste dele. A API e o worker mandam para lá o que pediriam a `api.github.com`.
- A tela de login com o provedor de identidade sai da API em modo dev. O roteiro troca só a resposta de `/api/v1/auth/config` para `mode: oidc`.
- As conexões com o Jira da página **Jira** são linhas gravadas direto no banco, com conta e site de exemplo.
- O orçamento esgotado é um gasto de exemplo gravado no banco.
- A retenção roda de verdade, sobre execuções postas 100 dias no passado.

## Estado das imagens

As 95 imagens de `docs/manual/imagens/` são de 2026-11-28, do commit `0a864f1`. Elas são anteriores ao redesenho da interface (PRs 8 a 11). Todas mostram a identidade visual antiga, e várias mostram nomes que a interface não usa mais: o menu no alto, o título **Painel**, a palavra **Status** e os nomes **Workflow** e **Builder**.

O roteiro `capturar.mjs` também é anterior ao redesenho e não roda contra a web atual. Ele espera o título **Painel** logo depois do login, e a web atual abre em **Início**. Outros trechos procuram nomes que a interface mudou. O comando abaixo lista as linhas:

```sh
grep -n "Painel\|Executar workflow\|execução do workflow\|Workflow de agentes\|Outros owners\|Pedir ao Builder\|Responder ao Builder\|Diff contra\|Propostas pendentes que eu pedi" docs/manual/capturas/capturar.mjs
```

Atualize esses trechos antes de rodar o roteiro. Depois de refazer as imagens, apague o aviso sobre as imagens em [Sobre as imagens](../README.md#sobre-as-imagens) e esta seção.
