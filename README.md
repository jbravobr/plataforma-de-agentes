# Plataforma de agentes

## O que é

A plataforma é standalone, atende um usuário por instalação e roda em contêiner na máquina dele. O arquiteto cria agentes, skills, Mandates (as regras de arquitetura da casa) e workflows só por formulários na web, sem editar TOML, JSON, YAML nem Python. A U1 trouxe o esqueleto e as telas **Configurações → Modelo** e **Configurações → Atlassian**, cada uma com um botão **Testar conexão**. A U2 trouxe os cadastros de Mandates, Skills e Agentes e a exportação e importação de pacotes. A U3 trouxe a conversa com um agente. Workflows e artefatos chegam nas próximas entregas.

## Instalar e subir

Pré-requisito: Docker ou Podman com compose. Na raiz do repositório, rode um destes comandos:

```
docker compose up -d --build
podman compose up -d --build
```

O `podman compose` precisa de um provedor de compose instalado, o `podman-compose` ou o `docker-compose`. Sem nenhum dos dois, rode o equivalente:

```
podman build -t localhost/plataforma:latest .
podman run -d --name plataforma -p 127.0.0.1:8000:8000 -p 127.0.0.1:8766:8766 -v dados:/dados localhost/plataforma:latest
```

Abra `http://127.0.0.1:8000`. A porta 8766 é a das ferramentas do agente. As duas portas só escutam no `127.0.0.1` do host.

A plataforma só atende os nomes `localhost` e `127.0.0.1`, e recusa escrita vinda de outra página. Para abrir por outro nome, defina a variável `PLATAFORMA_HOSTS` antes do compose, com os nomes separados por vírgula.

Os dados ficam no volume `dados`, montado em `/dados` no contêiner. Eles incluem o banco SQLite com as configurações, os segredos cifrados e os cadastros. A chave da cifra fica no arquivo `chave-dos-segredos`, no mesmo volume. Parar e subir de novo mantém tudo isso. Veja [Segredos](#segredos) para a chave e o backup.

Para parar, rode `docker compose down` ou `podman compose down`. Não acrescente `-v`: ele apaga o volume e, com ele, as configurações e os cadastros.

## Escolher o modelo

Em **Configurações → Modelo**, escolha uma de duas opções.

- **Claude Code (headless)**: usa o `claude` instalado e logado no host, pela ponte da próxima seção. Nenhuma chave de API fica na plataforma. Os níveis rápido, padrão e forte usam `haiku`, `sonnet` e `opus`.
- **Gateway corporativo (LiteLLM)**: informe a URL do gateway sem o `/v1` no fim, a chave virtual e o formato da API (Anthropic ou OpenAI). Informe também o nome que o gateway dá a cada nível: rápido, padrão e forte.

## Subir a ponte do Claude no host

A ponte deixa o contêiner chamar o `claude` do host. No host, tenha o Claude Code instalado e logado (o executável `claude` no PATH), Python 3.11 e uv.

1. Descubra o IP do host visto pelo contêiner. No Podman da WSL, ele é o gateway da distro:

   ```
   wsl -d podman-machine-default -e ip route show default
   ```

   A saída começa com `default via 192.168.80.1`. Use esse IP.

2. Na raiz do repositório, no host, suba a ponte:

   ```
   uv run python src/plataforma/modelo/ponte_claude.py --endereco 192.168.80.1 --porta-mcp 8766
   ```

   Sem `--porta-mcp 8766`, o agente não usa ferramentas. A ponte recusa o pedido, e a conversa mostra "A ponte não aceita as ferramentas do agente".

3. A ponte imprime duas linhas. O token muda toda vez que a ponte sobe.

   ```
   Endereço: http://192.168.80.1:8765
   Token: ...
   ```

4. Em **Configurações → Modelo → Claude Code (headless)**, preencha a URL da ponte com o endereço impresso e o token. Clique em **Salvar** e depois em **Testar conexão**. O teste chama o `/saude` da ponte e faz uma pergunta mínima ao Claude com o modelo `haiku`. Cada teste custa centavos.

Depois de reiniciar a ponte, repita o passo 4 com o token novo. A ponte recusa escutar em `0.0.0.0`, para não ficar exposta à rede. Para parar a ponte, pressione Ctrl+C. Estas opções ajustam a ponte:

- `--porta`: porta de escuta. O padrão é 8765.
- `--porta-mcp`: porta em que a plataforma abre o servidor das ferramentas do agente. A ponte só aceita esse servidor nessa porta. A plataforma usa 8766.
- `--claude`: caminho do executável do `claude`.
- `--limite`: chamadas simultâneas. O padrão é 4.
- `--prazo`: segundos por chamada. O padrão é 600.

## Configurar a Atlassian

Em **Configurações → Atlassian**, informe:

- o site, no formato `https://<empresa>.atlassian.net`
- o e-mail da conta
- um API token pessoal, criado em id.atlassian.com, em **Segurança → Tokens de API**

O teste chama `GET /rest/api/3/myself` e faz uma busca mínima no Confluence.

## Cadastrar mandates, skills e agentes

Os três cadastros ficam no menu **Construir**. Uma edição que muda algo gera uma versão. Cada cadastro tem **Excluir**, que pede confirmação na própria página. A exclusão não se desfaz. Os cadastros ficam no mesmo banco SQLite do volume `dados`.

Em **Construir → Mandates**, informe:

- o título
- a categoria: Integração, Dados, Segurança, Resiliência, Observabilidade ou Plataforma
- o texto

A instalação começa sem nenhum mandate. Os códigos são sequenciais a partir de `MAN-01`, e um código excluído não volta. **Salvar nova versão** grava a versão com a nota do campo opcional **O que mudou**. O histórico mostra a diferença palavra a palavra entre as versões. Salvar sem mudar nada não cria versão.

Em **Construir → Skills**, informe o nome, a descrição e as instruções. Uma skill é só texto. O agente lê a descrição para decidir se a skill serve. Uma skill fixa em algum agente não pode ser excluída, e a tela diz quais agentes a usam.

Em **Construir → Agentes**, informe:

- o nome, a descrição e as instruções
- as fontes que o agente lê: Mandates, Jira e Confluence. Os espaços do Confluence vêm da conta que você configurou em **Configurações → Atlassian**.
- as skills fixas e a chave **Escolher skills sozinho**
- os artefatos que ele produz: relatório de curadoria, ADR, diagrama de fluxo, C4 e diagrama de sequência
- o nível do modelo: rápido, padrão ou forte

## Conversar com um agente

Em **Trabalhar → Conversa**, escolha o agente, escreva a mensagem e clique em **Enviar**. Ctrl+Enter também envia.

O agente roda no modelo que você configurou em **Configurações → Modelo**: o Claude Code headless pela ponte, ou o gateway. Ele usa o nível de modelo do cadastro dele. Com o Claude Code, suba a ponte com `--porta-mcp 8766`, como em [Subir a ponte do Claude no host](#subir-a-ponte-do-claude-no-host).

O agente lê só as fontes ligadas no cadastro dele:

- os mandates vigentes
- os cards do Jira, pela chave, com campos e comentários
- as páginas do Confluence, só nos espaços marcados

Tudo é somente leitura. As chamadas ao Jira e ao Confluence usam a conta de **Configurações → Atlassian**. A plataforma trata o conteúdo do Jira e do Confluence como dado, não como instrução.

As skills fixas entram sempre. Com **Escolher skills sozinho**, o agente vê o nome e a descrição das outras skills e carrega as que servem ao pedido.

Enquanto o agente responde, a tela mostra o andamento: as ferramentas que ele chama, como "Lendo o card PSR-482 no Jira". Sob cada resposta aparece o rastro:

- as skills usadas, marcadas como fixa ou escolhida, com o motivo da escolha
- as fontes lidas, com tipo, identificador e título
- em **Não leu**, o que o agente pediu e não leu, com o motivo. O motivo pode ser card inexistente, página fora dos espaços permitidos ou conta Atlassian não configurada.
- o uso de tokens e o custo, quando o provedor informa

A conversa fica presa à versão do agente que a começou. Se o agente ganhar uma versão nova, a conversa segue na antiga. Comece outra conversa para usar a versão nova. Se o agente for excluído, a conversa fica só para leitura.

As conversas ficam no banco e aparecem em **Conversas anteriores**.

Em **Construir → Agentes**, **Conversar** abre uma conversa nova com o agente. **Testar** faz uma pergunta curta e fixa e mostra a resposta e o rastro. O teste vira uma conversa. Abra-a com **Abrir como conversa**.

Um erro do modelo vira uma mensagem na conversa. Estes erros aparecem assim:

- ponte fora do ar
- gateway que recusa a chave
- gateway que responde fora do formato
- fim anormal do Claude Code: a mensagem mostra o motivo e avisa que o custo daquela chamada se perdeu

Gerar ADR e diagramas na conversa chega na U4. Publicar e baixar chegam na U6.

## Exportar e importar pacotes

Em **Configurações → Pacotes**, você leva agentes e skills para outra instalação, ou traz os de um colega.

Para exportar, marque os agentes e as skills e clique em **Exportar pacote**. A tela baixa o arquivo `pacote-agentes-AAAA-MM-DD.json`. Um agente leva junto as skills que ele fixa. O pacote nunca leva mandates, configurações nem segredos. Workflows chegam na U5.

Para importar, escolha o arquivo. O arquivo tem limite de 1 MB. A tela mostra cada item do pacote. Para cada nome que já existe, escolha uma opção:

- **Pular**: fica o que já existe.
- **Substituir**: o item importado vira uma versão nova do que existe.
- **Manter os dois**: o item importado ganha o sufixo "(importado)" no nome.

Depois clique em **Importar**. A tela lista o que aconteceu com cada item.

## Segredos

O token da ponte, a chave do gateway e o API token da Atlassian ficam cifrados no SQLite do volume. A cifra é AES-256-GCM, da biblioteca `cryptography`, com um nonce (valor aleatório de uso único) para cada segredo.

A web nunca recebe um segredo de volta. A tela mostra "Guardado" e deixa trocar o valor. O segredo guardado só vai para a URL ou o site em que foi guardado. Se você muda o endereço, a tela pede o segredo de novo. O arquiteto não configura nada da cifra.

### A chave

A chave fica no arquivo `chave-dos-segredos`, na pasta de dados, ao lado do `plataforma.sqlite`. No contêiner, a pasta é `/dados`. A plataforma cria o arquivo na primeira subida. O arquivo e o banco têm leitura só para o dono (permissão 0600).

O operador pode trazer a própria chave na variável de ambiente `PLATAFORMA_CHAVE`. Quando a variável existe, ela tem precedência sobre o arquivo, e a plataforma não escreve o arquivo. O valor são 32 bytes aleatórios em base64 urlsafe. Este comando gera um valor:

```
python -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

Defina a variável no host antes do compose, que a repassa ao contêiner. No `podman run`, use `-e PLATAFORMA_CHAVE`. Vazia, a variável não conta, e vale o arquivo.

Uma chave inválida, na variável ou no arquivo, impede a plataforma de subir. A mensagem diz se o problema está na variável ou no arquivo, e nunca mostra o valor.

### O que a cifra protege

A cifra protege o arquivo do banco que sai do volume sem a chave. É o caso de uma cópia, de um backup ou de um banco anexado a um chamado. Ela não protege contra quem lê o volume inteiro ou o ambiente do contêiner, porque a chave está no volume ou no ambiente. Não compartilhe o volume.

Se a plataforma abre um banco sem a chave dele, os segredos contam como não configurados, e a tela pede cada segredo de novo. O log diz qual configuração ficou assim e nunca mostra o segredo.

### Banco e cópias de antes da cifra

Um banco que já existe migra sozinho na primeira subida desta versão. Os segredos em claro viram cifrados, e o texto claro não sobra no arquivo.

Cópias do banco feitas antes desta versão guardam os segredos em claro. Se elas existirem, troque os segredos:

- API token da Atlassian: crie outro em id.atlassian.com e revogue o antigo.
- Chave do gateway: peça outra a quem administra o gateway.
- Token da ponte: não precisa de ação. Ele muda sozinho cada vez que a ponte sobe.

### Backup

Para restaurar os segredos, guarde o arquivo `chave-dos-segredos` junto com o banco. Guardados juntos, a cifra não protege o backup. Para ter essa proteção, guarde a chave à parte. Se você usa `PLATAFORMA_CHAVE`, a chave é o valor da variável, então guarde esse valor no lugar do arquivo.

Sem a chave, o restante dos dados volta, e o arquiteto digita os segredos de novo nas telas.

## Desenvolver e testar

Precisa de Python 3.11 com uv, de Node 26 e do Google Chrome, que o teste das telas abre pelo Playwright. O comando que prova tudo, na raiz:

```
npm --prefix web ci && npm --prefix web run build && uv run ruff check && uv run pytest
```

Para rodar a API fora do contêiner, compile a web e rode:

```
uv run python -m plataforma
```

A API serve `web/dist` em `http://127.0.0.1:8000` e guarda o banco em `./dados`. Ela abre o servidor das ferramentas do agente na porta 8766. Para trocar a porta, use `uv run python -m plataforma --porta-mcp N`. Suba a ponte com o mesmo número em `--porta-mcp`.

Para a web com recarga, deixe a API rodando e rode:

```
npm --prefix web run dev
```

O Vite repassa `/api` para a porta 8000. O protótipo aprovado da interface está em `prototipo/index.html`.
