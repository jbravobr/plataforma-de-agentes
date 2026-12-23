# Plataforma de agentes

## O que é

A plataforma é standalone, atende um usuário por instalação e roda em contêiner na máquina dele. O arquiteto cria agentes, skills, Mandates (as regras de arquitetura da casa) e workflows só por formulários na web, sem editar TOML, JSON, YAML nem Python. A U1 trouxe o esqueleto e as telas **Configurações → Modelo** e **Configurações → Atlassian**, cada uma com um botão **Testar conexão**. A U2 trouxe os cadastros de Mandates, Skills e Agentes e a exportação e importação de pacotes. A U3 trouxe a conversa com um agente. A U4 trouxe os artefatos. A U5 trouxe os workflows e as execuções. A U6 trouxe a revisão e a entrega. A U7 trouxe a retomada de execuções interrompidas e a cifra dos segredos. Veja [Workflows e execuções](#workflows-e-execuções).

Para ver a plataforma em uso, assista ao [vídeo narrado de 15 minutos](docs/video/README.md), com um card incompleto e um completo. Para aprender a usar cada tela, leia o [manual do usuário](docs/manual/README.md).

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

Se o cadastro do agente lista artefatos, ele os entrega na conversa, e você os vê e baixa. A [conferência de citações](#acompanhar-uma-execução) das execuções vale aqui, para o ADR e o relatório de curadoria. Na conversa, as fontes são os mandates vigentes, o que o agente leu ao responder e o que você escreveu. Para revisar e entregar no Confluence e no Jira, use um workflow. Veja [Workflows e execuções](#workflows-e-execuções).

## Workflows e execuções

Um workflow é uma sequência de fases. Cada fase tem um agente, uma instrução, os artefatos que ela deve entregar e, se você quiser, um portão. Você dispara o workflow sobre um card do Jira. A execução roda em segundo plano até a última fase e depois espera a sua revisão.

### Montar um workflow

Cada fase precisa de um agente, então cadastre os agentes antes, em **Construir → Agentes**. Um workflow tem de 1 a 20 fases.

1. Abra **Construir → Workflows**.
2. Clique em **Novo a partir do modelo** para partir do modelo pronto, ou em **Novo em branco**.
3. Preencha **Nome** e **Descrição**.
4. Preencha cada fase:
   - **Nome da fase**
   - **Agente**
   - **Instrução**
   - **Artefatos esperados**: **Relatório de curadoria**, **ADR**, **Diagrama de fluxo**, **Diagrama C4** e **Diagrama de sequência**. O agente entrega esses artefatos mesmo que o cadastro dele não os liste.
   - **Portão** e, se você o ativa, o **Critério do portão**
5. Para mudar as fases, use **Adicionar fase**, os botões **↑** e **↓** e **Remover**. **Recomeçar do modelo** troca as fases pelas do modelo pronto.
6. Clique em **Criar workflow**. Em um workflow que já existe, **Editar** abre o mesmo formulário, com o botão **Salvar**.

O modelo pronto **Curadoria → Artefatos → Revisão** traz três fases:

- **Curadoria**: o agente lê o card, avalia se ele está pronto para virar solução e entrega o **Relatório de curadoria**. A fase termina em portão, com o critério "O card tem objetivo, critérios de aceite e volume esperado."
- **Artefatos**: o agente propõe a solução e entrega o **ADR** e o **Diagrama de fluxo**. A fase não tem portão.
- **Revisão**: o agente confere o ADR e os diagramas contra o card, o direcionamento e os mandates que se aplicam. Ele registra como crítica cada ponto que não atende um mandate, com o código dele, e como pergunta cada par de regras que não vale junto, com os dois trechos e um caso concreto. A fase termina em portão, com o critério "Os artefatos respeitam os mandates que se aplicam."

A fase **Revisão** é trabalho de um agente. A sua revisão vem depois, em [Revisar uma execução](#revisar-uma-execução).

Com agentes cadastrados, o modelo sugere um agente para cada fase. Nas fases com artefatos, ele sugere o primeiro agente cujo cadastro lista todos os artefatos da fase. Na **Revisão**, ele sugere o primeiro agente que lê Mandates e não entrega artefatos. Se nenhum agente serve, a fase fica em **Escolha o agente…**. Se já existe um workflow com o nome do modelo, o nome do novo ganha o sufixo "(cópia)".

O portão dá um veredito no fim da fase, contra o critério que você escreveu: **Atende**, **Atende com ressalvas** ou **Não atende**. O portão não para a execução. **Não atende** marca a execução e registra uma crítica, e as fases seguintes rodam. Quando o agente termina a fase sem dar o veredito, a plataforma registra uma crítica e dá à fase o veredito **Sem veredito**. Esse veredito também marca a execução. A tela mostra **Marcada por um portão** ao lado do estado.

Cada edição que muda algo gera uma versão. Uma execução usa a versão que você disparou e mostra o número dela. **Excluir** apaga o workflow e o histórico dele, e as execuções já feitas continuam. Um agente que está numa fase de um workflow não pode ser excluído. Tire o agente das fases antes.

### Disparar uma execução

1. Em **Trabalhar → Execuções** ou em **Trabalhar → Início**, clique em **Disparar workflow**. Em **Construir → Workflows**, o botão **Disparar** de cada workflow abre o mesmo diálogo, com o workflow já escolhido.
2. Escolha o **Workflow**.
3. Informe o **Card do Jira**, como `PSR-482`.
4. Sem a conexão Atlassian, cole o **Texto do card**. A primeira linha vira o título.
5. Em **Direcionamento**, escreva o que os agentes devem priorizar ou evitar. O campo é opcional, e o texto vai a todas as fases.
6. Clique em **Disparar**.

A execução nasce em **Na fila**, e a tela abre a execução. Com a conexão que você configurou em [Configurar a Atlassian](#configurar-a-atlassian), os agentes leem o card no Jira. Sem ela, a execução usa o texto que você colou.

### Acompanhar uma execução

A tela da execução se atualiza sozinha enquanto a execução roda. Ela mostra:

- as **Fases**, cada uma com o agente, o estado (**Na fila**, **Rodando agora**, **Concluída**, **Parou aqui** ou **Interrompida**) e, nas fases com portão, o veredito
- o **Diário da atividade**, com o que aconteceu, na ordem
- as **Fontes consultadas**: o que os agentes leram no Jira, no Confluence e nos Mandates
- as **Suposições, críticas e perguntas** que os agentes registraram
- os **Artefatos**, na versão mais nova de cada um

Enquanto trabalham, os agentes registram três tipos de item. Cada item recebe um código, como S1, C1 ou P1.

- **Suposições**: o que o agente não sabia e supôs para seguir.
- **Críticas**: um risco ou um problema no card, nas fases anteriores ou na solução. A plataforma também registra uma crítica quando uma fase não entrega o artefato esperado, quando o modelo recusa a fase, quando o agente não dá o veredito do portão e quando o portão dá **Não atende**.
- **Perguntas ao arquiteto**: o que o agente quer que você responda.

Depois da última fase, o confronto das regras registra um quarto tipo, as **Regras que se chocam**, com códigos como D1. Veja [Revisar uma execução](#revisar-uma-execução).

A execução não para para esperar resposta. Você responde às perguntas na revisão, depois da última fase. Cada fase recebe o card, o direcionamento que você escreveu, o resumo e o veredito das fases anteriores, os registros e os artefatos já entregues.

A plataforma confere o que o agente cita. Ela recusa a entrega de um ADR ou de um relatório de curadoria que cita um mandate que não está vigente. Recusa também o ADR que cita um trecho que não está na fonte. O agente corrige a citação, ou entrega sem ela e registra uma suposição. A plataforma diz ao agente, pelo nome, o que não coube na leitura, como mandates e artefatos.

Em **Trabalhar → Execuções**, os filtros **Todas**, **Em andamento**, **Aguardando você**, **Paradas** e **Entregues** estreitam a lista. O número ao lado de **Execuções** no menu conta as que estão em **Aguardando você** ou **Pronta para entregar**. O **Início** mostra o que está em andamento, o que espera por você e o que parou.

### Quando a execução para

A execução só para quando é impossível seguir. Ela passa a **Falhou** nestes casos:

- A plataforma não lê o card. Ele não existe no Jira, a conta Atlassian não tem acesso a ele, ou a conexão Atlassian não está configurada e você não colou o texto.
- O modelo não está configurado em **Configurações → Modelo**.
- O agente de uma fase foi excluído.
- O provedor do modelo falha. Se a falha pode passar, a plataforma tenta a fase até três vezes, com pausas de 2 e 6 segundos. Uma configuração incompleta do modelo não ganha nova tentativa.
- A plataforma tem um erro interno.

A tela mostra o alerta **A execução parou**, com o motivo. O botão **Disparar de novo** abre o diálogo com o mesmo workflow e a mesma chave de card. A nova execução usa a versão atual do workflow e roda todas as fases. Se você colou o texto do card, cole o texto de novo.

### Retomar uma execução interrompida

Quando a plataforma reinicia, a execução que estava em **Na fila** ou **Em andamento** passa a **Interrompida**. O alerta **A execução foi interrompida** diz o motivo. Para seguir da fase que parou:

1. Abra a execução. O filtro **Paradas** lista as execuções **Falhou** e **Interrompida**.
2. Clique em **Retomar**.

A execução passa a **Em andamento**, e a tela volta a se atualizar sozinha. As fases **Concluída** ficam como estão, e o modelo não roda de novo para elas. A fase que parou volta para a fila e roda de novo. Os registros e os artefatos que ela já tinha ficam. Se a plataforma reiniciou durante o confronto das fases, a retomada confronta de novo. A execução guarda o texto do card que leu, e a retomada usa esse texto. Se a execução parou antes de ler o card, a retomada lê o card no Jira.

A plataforma recusa a retomada nestes casos. A execução continua **Interrompida**, e o alerta mostra o motivo:

- O agente de uma fase que ainda falta foi excluído. Dispare o workflow de novo, com outro agente nessa fase.
- Você colou o texto do card, e a plataforma reiniciou antes de guardá-lo. Dispare o workflow de novo, com o texto.

**Retomar** só aparece na execução **Interrompida**. Em **Falhou**, resolva o motivo e clique em **Disparar de novo**. Um workflow excluído não impede a retomada, porque a execução guarda as fases da versão que você disparou.

**Retomar** vale só antes da revisão. Se a plataforma reinicia durante um ajuste ou durante o confronto pedido na revisão, a revisão mostra **O último pedido não saiu**. Peça de novo. No ajuste, o artefato volta para decidir.

### Revisar uma execução

Quando a última fase termina, a plataforma confronta as regras. Um modelo do nível forte lê o card, as fontes que os agentes abriram, o seu direcionamento, as suas respostas e os artefatos. Ele procura os trechos que não valem juntos, mas não escolhe qual vale. A execução continua **Em andamento** até o confronto acabar.

Cada choque vira um item em **Regras que se chocam**. O item traz um código como D1, os trechos lado a lado e um caso concreto em que eles dão respostas diferentes. A plataforma confere cada trecho na fonte e descarta o que não acha lá. Os limites que não se completam no valor exato, como dois valendo em R$ 500 mil, são achados sem o modelo. O modelo só fecha um deles com um trecho que cite o valor e decida o ponto, e a nota fica na revisão para você conferir. Se o modelo acha que os limites tratam de assuntos diferentes, o item continua aberto e traz essa leitura: se ela estiver certa, clique em **Não há choque**. O texto que o confronto não leu, ou que não coube, vira uma crítica da plataforma.

Quando o confronto acaba, a execução passa a **Aguardando você**, e a tela dela mostra **Revisar agora**. Na revisão, você pode:

- Responder às **Perguntas ao arquiteto**. Escreva em **Sua resposta** e clique em **Registrar resposta**. As perguntas sem resposta vêm primeiro, agrupadas por fase. **Editar a resposta** muda uma resposta registrada.
- Decidir cada item de **Regras que se chocam**. Leia os trechos e o caso, escreva qual regra vale em **Sua resposta** e clique em **Registrar resposta**.
- Decidir cada crítica aberta em **Críticas e portões**, do mesmo modo. A seção mostra também o veredito de cada portão.
- Conferir as **Suposições dos agentes**. Clique em **Confirmar** ou em **Corrigir**. Ao corrigir, escreva em **O que vale** e clique em **Registrar a correção**. Conferir não é obrigatório para entregar.
- Decidir cada item de **Artefatos**. Escolha o artefato na lista, leia a versão no visor e clique em **Aceitar** ou em **Pedir ajuste**.

Em uma pergunta, em um choque e em uma crítica, **Não sei** deixa o item aberto e segura a entrega. Leve o item a quem sabe e registre a resposta depois. Para dizer que um choque não existe, escreva o motivo em **Sua resposta** e clique em **Não há choque**. Para dizer que uma crítica não muda nada, escreva o motivo e clique em **Não muda nada**. O confronto também trata uma crítica quando acha o trecho de um artefato ou de uma decisão sua que a resolve. Uma crítica da própria plataforma, como a do portão não atendido, só você resolve.

Cada resposta e cada conferência entram no ADR e desfazem o aceite dele. Um pedido de ajuste também desfaz o aceite do ADR. O ADR que o agente escreveu antes das suas respostas e correções não pode ser aceito, porque a regra antiga pode continuar no texto. No lugar de **Aceitar**, o visor mostra **Atualizar com as respostas**, que pede ao agente a versão nova. Responda a tudo antes e atualize uma vez só. Depois aceite o ADR de novo. O aceite vale só para a versão aceita. Uma versão nova volta a ficar para decidir. A versão nova de um ADR ou de um diagrama também desfaz o aceite dos outros ADRs e diagramas, porque eles foram aceitos contra o texto antigo. A curadoria continua aceita.

**Pedir ajuste** pede uma versão nova do artefato:

1. Escreva em **O que ajustar**.
2. Clique em **Enviar o ajuste**.

O agente da fase que entregou o artefato o refaz com o seu comentário e as suas respostas. **Atualizar com as respostas** faz o mesmo pedido, sem comentário. A execução passa a **Em ajuste**, e a revisão fica travada até a versão nova chegar. A versão nova aparece como "v2 para decidir", por exemplo. Se o ajuste não sai, a execução volta a **Aguardando você**, com o alerta **O último pedido não saiu**. Peça o ajuste de novo. Para pedir ajuste em um artefato aceito, clique antes em **Desfazer o aceite**.

Ao abrir a revisão, o navegador desenha o PNG de cada diagrama. A publicação e o download esperam por esse PNG.

A plataforma confronta as regras no máximo duas vezes por execução: no fim das fases e, se algo mudou na revisão, antes da entrega. O segundo confronto espera você decidir o resto. Quando você termina, a seção **Confronto das regras** mostra o botão **Confrontar as regras**. Clique nele. A execução passa a **Confrontando as regras**, e a revisão fica travada até o resultado chegar. Se o confronto não sai, a execução volta a **Aguardando você**, com o alerta **O último pedido não saiu**. Peça de novo. Se o confronto do fim das fases não saiu, o botão aparece de imediato. Depois do segundo confronto, a plataforma não confronta o que você mudar. A tela avisa, e você confere o que mudou.

A entrega abre quando você decide todos os itens abertos e aceita todos os artefatos na versão mais nova. Os itens abertos são as perguntas, os choques e as críticas. Se algo mudou depois do último confronto e ainda cabe outro, a entrega espera por ele. Até lá, a seção **Entrega** lista o que falta. Com a entrega aberta, a execução está **Pronta para entregar**.

O confronto reduz as contradições caladas, mas não as elimina. Só os choques de limite numérico ou de data são achados sem o modelo. Um choque de papel, condição ou termo depende de o modelo achá-lo. Para medir quantos passam, veja a [medição do confronto](scripts/confronto/readme.md). Uma execução que chegou à revisão antes do confronto existir não passa por ele: a revisão dela não o exige, e as críticas dela só avisam.

### Entregar uma execução

A seção **Entrega** tem até três destinos. Cada um tem o próprio estado. Se um destino falha, a tela mostra o motivo, e os outros ficam como estão.

- **Publicar no Confluence**: escolha o **Espaço** e a **Página-pai**, ou deixe **Na raiz do espaço**, e clique em **Publicar**. A página se chama "CHAVE · título do ADR (execução N)". Sem ADR, vale o título do relatório de curadoria. Ela traz os documentos e a imagem de cada diagrama, e o ADR sai com as suas respostas. Os arquivos `.drawio` e `.mmd` de cada diagrama ficam anexados. **Publicar de novo** atualiza a mesma página, com uma versão nova.
- **Comentar no card do Jira**: clique em **Comentar em PSR-482**, com a chave do seu card. A tela mostra o texto antes. O comentário leva o link da página, então publique no Confluence primeiro. **Atualizar o comentário em PSR-482** muda o mesmo comentário.
- **Baixar os arquivos**: clique em **Baixar psr-482-artefatos.zip**, com a chave do seu card. O pacote traz cada documento em Markdown e, de cada diagrama, os arquivos `.mmd`, `.drawio` e `.png`.

Para publicar e comentar, configure **Configurações → Atlassian**. Com um card do Jira, a execução passa a **Entregue** quando a página e o comentário saem. O download é opcional. Com um card colado no disparo, a entrega é só o download, e a execução passa a **Entregue** depois dele.

Se você muda algo na revisão depois de entregar, o que já saiu fica pendente de novo. Publicar de novo atualiza a mesma página, e comentar de novo atualiza o mesmo comentário.

## Exportar e importar pacotes

Em **Configurações → Pacotes**, você leva agentes, skills e workflows para outra instalação, ou traz os de um colega.

Para exportar, desmarque os agentes, as skills e os workflows que não vão e clique em **Exportar pacote**. A tela baixa o arquivo `pacote-agentes-AAAA-MM-DD.json`. Um workflow leva junto os agentes das fases, e um agente leva junto as skills que ele fixa. O pacote nunca leva mandates, configurações nem segredos.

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
npm --prefix web ci && npm --prefix web run build && uv run ruff check && uv run ruff format --check && uv run pytest -n 8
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

O Vite repassa `/api` para a porta 8000. O protótipo aprovado da interface, em `prototipo/index.html`, é a referência inicial, de antes da revisão com confronto das regras. Onde ele difere do app, vale o app.
