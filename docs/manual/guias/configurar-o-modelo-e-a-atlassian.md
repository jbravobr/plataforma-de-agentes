# Configurar o modelo e a Atlassian

Neste guia, você liga a plataforma ao modelo de linguagem e à sua conta Atlassian. No fim, os agentes respondem e leem cards do Jira e páginas do Confluence.

## Antes de começar

- Tenha a plataforma no ar em `http://127.0.0.1:8000`. Se ela não está, siga [Instalar e subir](../../../README.md#instalar-e-subir).
- Escolha como a plataforma chega ao modelo. Reúna o que a opção pede:
  - **Claude Code (headless)** usa o Claude Code instalado no computador onde a plataforma roda. Precisa da ponte no ar, que se sobe por linha de comando. Os comandos estão em [Subir a ponte do Claude no host](../../../README.md#subir-a-ponte-do-claude-no-host). A ponte imprime o endereço e o token que você usa abaixo.
  - **Gateway corporativo (LiteLLM)** usa o gateway da empresa. Tenha a URL, a chave virtual, o formato da API e o nome que o gateway dá a cada nível.
- Para a Atlassian, tenha o nome do site da empresa, o e-mail da conta e um API token pessoal. Crie o token em id.atlassian.com, em **Segurança → Tokens de API**.

A Atlassian é opcional para testar. Sem ela, você cola o texto do card ao disparar um workflow. Mas só com ela a plataforma publica no Confluence e comenta no Jira.

## Configurar o modelo com o Claude Code (headless)

1. No menu, abra **Configurações → Modelo**.
2. Marque **Claude Code (headless)**.
3. Cole em **URL da ponte** o endereço que a ponte imprimiu, como `http://192.168.80.1:8765`.
4. Cole em **Token da ponte** o token que a ponte imprimiu. Ele muda toda vez que a ponte sobe.
5. Clique em **Testar conexão**. O teste usa o que está na tela e custa centavos.
6. Clique em **Salvar**.

![Tela Configurações, Modelo, com Claude Code (headless) marcado. A URL da ponte é http://127.0.0.1:8765, o token aparece como Guardado com o botão Trocar, e os níveis Rápido, Padrão e Forte mostram haiku, sonnet e opus. Abaixo ficam os botões Testar conexão e Salvar.](../imagens/modelo-claude.png)

O campo **Níveis** só mostra o modelo que cada nível usa e não se edita. Os níveis **Rápido**, **Padrão** e **Forte** usam `haiku`, `sonnet` e `opus`.

## Configurar o modelo com o gateway

1. No menu, abra **Configurações → Modelo**.
2. Marque **Gateway corporativo (LiteLLM)**.
3. Cole em **URL do gateway** o endereço sem `/v1` no fim. A plataforma põe o `/v1`.
4. Cole em **Chave** a chave virtual.
5. Em **Formato**, escolha **Anthropic** ou **OpenAI**.
6. Em **Mapa de modelos**, escreva o nome que o gateway dá a cada nível: **Rápido**, **Padrão** e **Forte**. O nome não tem espaço.
7. Clique em **Testar conexão**.
8. Clique em **Salvar**.

![Tela Configurações, Modelo, com Gateway corporativo (LiteLLM) marcado. Os campos URL do gateway, Chave e os três nomes do Mapa de modelos estão vazios. O Formato oferece Anthropic e OpenAI.](../imagens/modelo-gateway.png)

O teste do gateway chama só o nível rápido. Os níveis padrão e forte só são chamados quando um agente os usa.

## Configurar a Atlassian

1. No menu, abra **Configurações → Atlassian**. A página se chama **Atlassian Cloud**.
2. Em **Site**, escreva o nome da empresa, como `horizonte-seguros`. A tela mostra `.atlassian.net` ao lado. Se você colar o endereço completo, a tela guarda só o nome.
3. Em **E-mail**, escreva o e-mail da sua conta Atlassian.
4. Em **API token**, cole o token que você criou.
5. Clique em **Testar conexão**.
6. Clique em **Salvar**.

![Tela Configurações, Atlassian Cloud. O site é horizonte-seguros, o API token aparece como Guardado com o botão Trocar. O resultado do teste diz Conectado a https://horizonte-seguros.atlassian.net, com a conta do Jira e a contagem de 3 páginas do Confluence que a conta enxerga.](../imagens/atlassian.png)

## O que aparece depois

- Um aviso diz "Configuração salva."
- O fim do menu mostra o modelo escolhido: "Claude Code (headless)", "Gateway corporativo (LiteLLM)" com o formato, ou "Modelo não configurado".
- O teste mostra o resultado abaixo dos botões. Um teste bom diz "Ponte encontrada e Claude Code respondendo", "Conexão com o gateway funcionando" ou "Conectado a" seguido do site.
- O segredo que você colou passa a aparecer como **Guardado**. A tela nunca mostra o segredo de volta. Use **Trocar** para colar outro.
- Se você muda a URL da ponte, a URL do gateway ou o site, a tela pede o segredo de novo. O segredo guardado só vale para o endereço em que você o guardou.

Se o teste falha, o resultado diz a causa. A [referência](../referencia.md#resultados-do-teste-de-conexão) lista cada mensagem e o que fazer. Para saber como a plataforma protege os segredos, leia [Segredos](../../../README.md#segredos).

## Próximo guia

[Cadastrar mandates e skills](cadastrar-mandates-e-skills.md).
