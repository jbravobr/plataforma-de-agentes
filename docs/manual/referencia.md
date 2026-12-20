# Referência

Esta página lista os estados, os códigos, os limites e as mensagens da plataforma. Use-a para saber o que uma palavra da tela quer dizer ou o que fazer diante de uma mensagem. Para fazer uma tarefa, siga um dos guias do [índice do manual](README.md#índice).

Nas mensagens, as letras N e X e as palavras em maiúsculas, como CHAVE, marcam o que a tela troca pelo valor real.

## Estados da execução

| Estado | O que significa | O que fazer |
| --- | --- | --- |
| **Na fila** | O workflow foi disparado e ainda não começou. | Espere. A tela se atualiza sozinha. |
| **Em andamento** | Os agentes rodam as fases. Depois da última fase, a plataforma confronta as regras. | Espere. |
| **Aguardando você** | O confronto acabou e a revisão está aberta. | Clique em **Revisar agora**. |
| **Em ajuste** | Um agente refaz um artefato que você pediu. A revisão fica travada. | Espere a versão nova. |
| **Confrontando as regras** | A plataforma confronta as regras por pedido seu. A revisão fica travada. | Espere o resultado. |
| **Pronta para entregar** | A revisão terminou. | Entregue. Veja [Entregar no Confluence e no Jira](guias/entregar-no-confluence-e-no-jira.md). |
| **Entregando** | Um destino da entrega está saindo. | Espere. |
| **Entregue** | Todos os destinos da execução saíram. | Nada. Se você muda algo na revisão, o que já saiu fica pendente de novo. |
| **Falhou** | A execução não conseguiu seguir. | Resolva o motivo e clique em **Disparar de novo**. Veja [Quando a execução para](guias/quando-a-execucao-para.md). |
| **Interrompida** | A plataforma reiniciou durante a execução. | Clique em **Retomar**. |

A marca **Marcada por um portão** aparece ao lado do estado quando um portão deu **Não atende** ou **Sem veredito**. Ela não muda o estado.

## Estados da fase

| Estado | O que significa |
| --- | --- |
| **Na fila** | A fase espera a vez. |
| **Rodando agora** | O agente trabalha. A tela mostra o passo atual. |
| **Concluída** | A fase terminou. |
| **Parou aqui** | A fase falhou. |
| **Interrompida** | A plataforma reiniciou durante a fase. |

## Vereditos do portão

| Veredito | O que significa |
| --- | --- |
| **Atende** | A fase cumpre o critério do portão. |
| **Atende com ressalvas** | A fase cumpre o critério, com ressalvas. O motivo diz quais. |
| **Não atende** | A fase não cumpre o critério. A plataforma marca a execução e registra uma crítica. As fases seguintes rodam. |
| **Sem veredito** | O agente terminou a fase sem dar o veredito. A plataforma marca a execução e registra a crítica "O agente não deu o veredito do portão da fase X." |

## Situação dos artefatos na revisão

| Situação | O que significa |
| --- | --- |
| **Para decidir** | Há uma versão que você ainda não aceitou. |
| **v2 para decidir** | Uma versão nova chegou depois de um ajuste. O número muda a cada versão. |
| **Falta atualizar** | O ADR é de antes do que você decidiu. Clique em **Atualizar com as respostas**. |
| **Refazendo** | Um agente refaz o artefato. A tela diz "X está refazendo". |
| **Aceito** | Você aceitou esta versão. |

## Códigos

### Registros de uma execução

Cada execução numera os registros por tipo, a partir de 1.

| Código | Tipo | O que é |
| --- | --- | --- |
| `S1`, `S2` | Suposição | O que o agente não sabia e supôs para seguir. |
| `C1`, `C2` | Crítica | Um risco ou um problema no card, nas fases anteriores ou na solução. A plataforma também registra críticas, como a do portão que deu **Não atende**. |
| `P1`, `P2` | Pergunta ao arquiteto | O que o agente quer que você responda. |
| `D1`, `D2` | Regras que se chocam | Um par de trechos que dão respostas diferentes para o mesmo caso. O confronto das regras registra. |

### Cadastros

| Código | Cadastro | Como é numerado |
| --- | --- | --- |
| `MAN-01` | Mandate | Dois dígitos, em sequência. Um código excluído não volta. |
| `S1` | Skill | Em sequência. |
| `1`, `2`, `3` | Agente | O número na lista de agentes. |
| `W1` | Workflow | Em sequência. |

O `S` de uma skill e o `S` de uma suposição são coisas diferentes. A tela de skills e a tela da execução não se misturam.

## Limites

| O que | Limite |
| --- | --- |
| Fases de um workflow | De 1 a 20. |
| Chave do card | Letras maiúsculas, hífen e número, como `PSR-482`. Até 70 caracteres. |
| Direcionamento no disparo | Até 5 000 caracteres. |
| Texto do card colado no disparo | Até 40 000 caracteres. |
| Mensagem numa conversa | Até 20 000 caracteres. |
| Resposta a uma pergunta ou a um choque | Até 1 000 caracteres. |
| Motivo de **Não há choque** ou **Não muda nada** | Até 900 caracteres. |
| Correção de uma suposição | Até 1 000 caracteres. |
| **O que ajustar** | Até 2 000 caracteres. |
| Confrontos das regras por execução | Dois. |
| Tentativas do provedor do modelo por fase | Três, com pausas de 2 e de 6 segundos. |
| Arquivo de pacote | 1 MB. |

## Resultados do teste de conexão

O botão **Testar conexão** mostra um destes resultados. Uma linha abaixo do título dá o detalhe.

### Claude Code (headless)

| Resultado | O que fazer |
| --- | --- |
| "Ponte encontrada e Claude Code respondendo" | Nada. Clique em **Salvar**. |
| "A ponte não respondeu" | Suba a ponte no host. Se ela já está no ar, use na **URL da ponte** o IP do host visto de dentro do contêiner. No Podman da WSL, é o gateway da distro, como `192.168.80.1`. |
| "A ponte recusou o token" | Copie o token que a ponte imprimiu ao subir. Ele muda toda vez que a ponte sobe. |
| "A ponte não achou o Claude Code no host" | Confira se o `claude` está instalado e no PATH do host, ou suba a ponte com `--claude`. |
| "A ponte respondeu com erro" | Leia a frase abaixo do título. |
| "A ponte respondeu, mas o Claude Code falhou" | No host, rode `claude` no terminal e confira se ele está logado. |

### Gateway corporativo (LiteLLM)

| Resultado | O que fazer |
| --- | --- |
| "Conexão com o gateway funcionando" | Nada. O teste chama só o nível rápido. Os níveis padrão e forte não foram chamados. |
| "O gateway recusou a chave" | Confira a chave virtual que o time de plataforma liberou. |
| "O gateway não achou o caminho ou o modelo" | Confira a URL sem `/v1` no fim, o formato e o nome do modelo do nível rápido. |
| "O gateway respondeu N" | Confira o nome do modelo do nível rápido e o formato. A tela mostra o que o gateway disse. |
| "O gateway não respondeu" | Confira a URL e se a rede da empresa, como a VPN ou o proxy, está ligada. |
| "O gateway respondeu fora do formato" | Leia a frase abaixo do título. |

### Atlassian

| Resultado | O que fazer |
| --- | --- |
| "Conectado a SITE" | Nada. A tela mostra a conta do Jira e quantas páginas do Confluence a conta enxerga. |
| "Não consegui chegar ao Atlassian" | Confira o site e a rede. |
| "O Atlassian recusou o e-mail ou o API token" | Confira o e-mail. Se ele está certo, crie um token novo em id.atlassian.com, em **Segurança → Tokens de API**. |
| "A conta não tem acesso ao Jira deste site" | Peça acesso ao Jira desse site ou use outra conta. |
| "O Jira respondeu N" | Confira o nome do site. |
| "O site não respondeu como um Jira Cloud" | Confira o nome do site. |
| "Jira conectado, mas o Confluence não respondeu" | Tente de novo. Se persistir, confira a rede. |
| "Jira conectado, mas a busca no Confluence falhou" | Confira se o site tem o Confluence e se a conta tem acesso a ele. |

## Mensagens da execução

### Motivos de uma execução parada

| Mensagem | Estado | O que fazer |
| --- | --- | --- |
| "O card CHAVE não existe no Jira, ou a conta EMAIL não tem acesso a ele. Sem o card não há o que analisar. Confira a chave e dispare de novo." | **Falhou** | Confira a chave e a conta. Clique em **Disparar de novo**. |
| "A conta Atlassian não está configurada nesta plataforma. Configure em Configurações, Atlassian, e teste a conexão. Ou cole o texto do card CHAVE ao disparar." | **Falhou** | Configure a Atlassian ou dispare de novo com o **Texto do card**. |
| "O provedor falhou na fase X: O modelo não está configurado. Escolha o modelo em Configurações, Modelo, e teste a conexão." | **Falhou** | Configure o modelo. Veja [Configurar o modelo e a Atlassian](guias/configurar-o-modelo-e-a-atlassian.md). |
| "O provedor falhou na fase X: TÍTULO. LINHAS" | **Falhou** | O provedor do modelo falhou, e a plataforma já tentou de novo quando a falha podia passar. Leia o título e resolva a causa. Veja [Mensagens da conversa](#mensagens-da-conversa). |
| "O agente N da fase I, NOME, foi excluído. Escolha outro agente no workflow e dispare de novo." | **Falhou** | Edite o workflow, ponha outro agente na fase e dispare de novo. |
| "A plataforma falhou ao rodar a execução (erro interno TIPO). Dispare de novo." | **Falhou** | Clique em **Disparar de novo**. |
| "A plataforma reiniciou durante a execução. Retome para seguir da fase que parou, sem refazer as fases feitas." | **Interrompida** | Clique em **Retomar**. |

Enquanto o provedor falha e ainda há tentativa, o andamento da fase mostra "TÍTULO. Tentativa N de 3" e a pausa até a próxima.

### Recusas ao retomar

| Mensagem | O que fazer |
| --- | --- |
| "Só uma execução interrompida é retomada. Atualize a tela para ver como esta está." | Atualize a tela. |
| "Não dá para retomar: a plataforma reiniciou antes de guardar o texto colado do card CHAVE. Dispare o workflow de novo com o texto." | Clique em **Disparar de novo** e cole o texto. |
| "Não dá para retomar: o agente N da fase I, NOME, foi excluído. Dispare o workflow de novo com outro agente nessa fase." | Edite o workflow, troque o agente e dispare de novo. |

### Críticas que a plataforma registra

| Mensagem | Quando |
| --- | --- |
| "O modelo recusou a fase X. A execução seguiu sem o que a fase devia produzir." | O modelo recusou rodar a fase. |
| "A fase X não entregou o ARTEFATO esperado." | A fase devia entregar um artefato e não entregou. |
| "O agente não deu o veredito do portão da fase X." | O agente terminou a fase sem dar o veredito. |
| "O portão da fase X não foi atendido: MOTIVO" | O portão deu **Não atende**. |

Só você resolve uma crítica da plataforma.

### Outras mensagens do disparo

| Mensagem | Quando |
| --- | --- |
| "Use a chave do card, como PSR-482." | A chave do card não tem o formato esperado. |
| "A execução mudou enquanto o pedido chegava. Tente de novo." | Outro pedido mudou a execução ao mesmo tempo. |
| "Execução #N disparada sobre CHAVE." | O disparo deu certo. |
| "Execução #N retomada." | A retomada deu certo. |

## Mensagens da revisão

### Alertas no alto da revisão

| Alerta | O que significa | O que fazer |
| --- | --- | --- |
| **Esta execução parou antes da revisão** | A execução está em **Falhou** ou **Interrompida**. | Clique em **Ver a execução**. |
| **Os agentes ainda estão trabalhando** | A última fase não terminou. | Espere ou acompanhe na execução. |
| **O último pedido não saiu** | Um ajuste ou um confronto que você pediu falhou, ou a plataforma reiniciou durante ele. | Leia o motivo e peça de novo. |

Os motivos de **O último pedido não saiu** são:

| Mensagem | O que fazer |
| --- | --- |
| "O ajuste do ARTEFATO não saiu: TÍTULO. LINHAS" | Leia o título e as linhas, resolva a causa e peça o ajuste de novo. |
| "O modelo recusou o ajuste do ARTEFATO. Reformule o comentário e peça de novo." | Reescreva **O que ajustar**. |
| "O agente terminou sem entregar uma versão nova do ARTEFATO. Peça o ajuste de novo." | Peça de novo. |
| "O agente da fase N, X, foi excluído: o ajuste do ARTEFATO não saiu. Dispare o workflow de novo com outro agente nessa fase." | Edite o workflow e dispare de novo. |
| "A plataforma falhou ao rodar o ajuste (erro interno X). Peça o ajuste de novo." | Peça de novo. |
| "A plataforma reiniciou durante o ajuste. Peça o ajuste de novo." | Peça de novo. |
| "O modelo recusou o confronto das regras. Peça de novo." | Clique em **Confrontar as regras**. |
| "O confronto das regras não saiu: TÍTULO. LINHAS" | Resolva a causa e clique em **Confrontar as regras**. |
| "A plataforma falhou ao confrontar as regras (erro interno X). Peça o confronto de novo." | Clique em **Confrontar as regras**. |
| "A plataforma reiniciou durante o confronto das regras. Peça o confronto de novo." | Clique em **Confrontar as regras**. |

### Recusas de uma decisão

| Mensagem | O que fazer |
| --- | --- |
| "O ARTEFATO está na versão N, e você decidiu a versão M. Confira a versão nova antes de decidir." | Leia a versão nova e decida de novo. |
| "O ARTEFATO foi escrito antes do que você decidiu em P1. Atualize-o com as respostas antes de aceitar: a regra antiga pode continuar no texto." | Clique em **Atualizar com as respostas**. |
| "O ARTEFATO já leva em conta tudo o que você decidiu." | Nada a atualizar. Aceite o artefato. |
| "O ARTEFATO está aceito. Desfaça o aceite antes de pedir ajuste." | Clique em **Desfazer o aceite**. |
| "O último confronto espera o resto da revisão. FALTAS" | Termine as decisões que a mensagem lista. |
| "Não há confronto a fazer agora." | Nada. Não houve mudança desde o último confronto. |

### Campos obrigatórios

| Mensagem | Campo |
| --- | --- |
| "Escreva a resposta." | **Sua resposta**, em **Registrar resposta**. |
| "Diga por que não muda nada." | **Sua resposta**, em **Não há choque** e em **Não muda nada**. As duas ações usam a mesma frase. |
| "Escreva a correção." | **O que vale**, em **Registrar a correção**. |
| "Escreva o que ajustar." | **O que ajustar**, em **Enviar o ajuste**. |

### Notas do confronto das regras

A nota **O que o modelo deu por certo ou deixou de fora** mostra estas frases:

| Mensagem | O que significa |
| --- | --- |
| "1 achado descartado: o trecho citado não sustenta o que o modelo disse." No plural, "N achados descartados". | A plataforma conferiu cada trecho na fonte e descartou os que não estão lá. |
| "O confronto não leu a fonte X. … Confira essa fonte à mão." | A plataforma não leu a fonte. Isso vira uma crítica da plataforma. |
| "O confronto não leu ONDE, NOME: não coube. Confira à mão." | O texto não coube na leitura. Isso vira uma crítica da plataforma. |
| "Confira se há choque: o modelo entendeu que os trechos tratam de assuntos diferentes." | O item continua aberto. Se a leitura do modelo está certa, clique em **Não há choque**. |

Os textos da seção **Confronto das regras** são:

| Texto | Situação |
| --- | --- |
| "Comparando o card, as fontes, as suas respostas e os artefatos. Leva alguns minutos." | O confronto está rodando. |
| "O confronto do fim das fases não saiu. Peça de novo: sem ele, uma contradição entre as fontes pode passar sem aviso." | O primeiro confronto falhou. O botão aparece. |
| "O card, as fontes, as suas respostas e os artefatos foram comparados na versão atual." | Nada mudou desde o último confronto. |
| "Houve mudança depois da última comparação. Termine a revisão e compare de novo antes de entregar." | Cabe outro confronto. |
| "Houve mudança depois da última comparação, e ela não se repete mais. Confira você o que mudou antes de entregar." | Os dois confrontos já rodaram. Confira você. |

### Pendências da entrega

A seção **Entrega** diz "A entrega abre quando a revisão terminar. Falta:" e lista estas frases.

| Frase | O que fazer |
| --- | --- |
| "Responder P2 e P3." | Responda cada pergunta. |
| "Decidir a divergência D1." | Decida cada choque de regras. |
| "Decidir a crítica C1." | Decida cada crítica aberta. |
| "Levar P1 a quem sabe: você respondeu “não sei”." | Leve o item a quem sabe e registre a resposta. |
| "Atualizar o ARTEFATO com o que você decidiu em P1." | Clique em **Atualizar com as respostas**. |
| "Aceitar ARTEFATO." | Aceite cada artefato. |
| "A execução não entregou artefatos: não há o que entregar." | Dispare o workflow de novo com agentes que entreguem artefatos. |
| "Confrontar as regras: o confronto do fim das fases não saiu." | Clique em **Confrontar as regras**. |
| "Confrontar as regras de novo: houve mudança depois do último confronto." | Termine o resto e clique em **Confrontar as regras**. |

### Fora da revisão

Quando a execução não está na revisão, uma ação recebe uma destas frases:

| Frase | Estado |
| --- | --- |
| "A execução ainda está na fila. A revisão abre quando a última fase terminar." | **Na fila** |
| "Os agentes ainda estão trabalhando. A revisão abre quando a última fase terminar." | **Em andamento** |
| "Um agente está refazendo um artefato. Espere a nova versão chegar." | **Em ajuste** |
| "A plataforma está confrontando as regras. Espere o resultado." | **Confrontando as regras** |
| "A entrega está em curso. Espere ela terminar." | **Entregando** |
| "A execução parou antes da revisão. Dispare o workflow de novo." | **Falhou** |
| "A execução foi interrompida antes da revisão. Retome-a na tela da execução." | **Interrompida** |

## Mensagens da entrega

| Mensagem | O que fazer |
| --- | --- |
| "Falta gerar o PNG de: X. Abra o diagrama na revisão: o navegador desenha o PNG." | Abra a revisão e deixe o navegador desenhar o diagrama. |
| "Publique no Confluence primeiro: o comentário leva o link da página." | Clique em **Publicar**. |
| "Configure o Atlassian em Configurações para publicar no Confluence e no Jira." | Configure a Atlassian. |
| "O card CHAVE foi colado no disparo, sem a conexão com o Atlassian. Por isso a entrega desta execução é só o download: não há card no Jira para comentar nem página ligada a ele." | Baixe os arquivos. |
| "O Confluence não recebeu a entrega. MOTIVO" | Leia o motivo e clique em **Publicar** de novo. |
| "O Jira não recebeu o comentário. MOTIVO" | Leia o motivo e clique em **Comentar em CHAVE** de novo. |
| "A página saiu, mas o anexo X não: MOTIVO" | A página existe. Clique em **Publicar de novo** para tentar o anexo. |
| "A plataforma falhou ao montar DESTINO (erro interno X). Tente de novo." | Repita o destino. |
| "A plataforma reiniciou durante a entrega. Confira o que saiu e tente de novo o que falta." | Confira a seção **Entrega** e repita o destino que falta. |

Os avisos de sucesso são "Página publicada no Confluence.", "Comentário publicado em CHAVE." e "ARQUIVO montado com N arquivos."

### Motivos de falha no Confluence e no Jira

Estes motivos entram nas frases "O Confluence não recebeu a entrega." e "O Jira não recebeu o comentário." AÇÃO é o que a plataforma tentava fazer, como "procurar o espaço ARQ".

| Mensagem | O que fazer |
| --- | --- |
| "Sem conexão com SITE ao AÇÃO (TIPO). Tente de novo." | Confira a rede e tente de novo. |
| "O Atlassian recusou o e-mail ou o API token. Confira em Configurações, Atlassian." | Teste a conexão e troque o token. |
| "A conta EMAIL não tem permissão para AÇÃO." | Peça acesso ou use outra conta. |
| "O Confluence respondeu N ao AÇÃO", com o detalhe que o Confluence deu | Leia o detalhe. O mesmo vale para "O Jira respondeu N ao AÇÃO". |
| "O Confluence respondeu num formato que a plataforma não lê ao AÇÃO." | Tente de novo. Se persistir, avise quem administra a plataforma. |
| "O espaço X não existe no Confluence, ou a conta EMAIL não o enxerga." | Escolha outro espaço ou use uma conta que o enxergue. |

### Arquivos da entrega

| Arquivo | O que traz |
| --- | --- |
| `relatorio-curadoria-CHAVE.md` | O relatório de curadoria. |
| `adr-CHAVE.md` | O ADR, com as suas respostas. |
| `CHAVE-TIPO.mmd`, `.drawio` e `.png` | Um diagrama em texto Mermaid, para o draw.io e como imagem. O TIPO é `fluxo`, `c4` ou `sequencia`. |
| `CHAVE-artefatos.zip` | O pacote com todos os arquivos. A CHAVE vai em minúsculas. |

Se dois artefatos do mesmo tipo têm o mesmo nome, o segundo ganha `-2`, o terceiro `-3`.

## Mensagens da conversa

### Avisos da conversa

| Mensagem | Quando |
| --- | --- |
| "A conversa usa esta versão do agente até o fim." | A conversa está na versão atual do agente. |
| "O agente já está na versão N. Esta conversa segue na versão M …" | Você editou o agente depois de começar a conversa. Comece outra para usar a versão nova. |
| "O agente foi excluído. A conversa fica só para leitura." | Alguém excluiu o agente. |
| "Espere a resposta para enviar outra mensagem." | O agente ainda responde. |
| "Esperando outra resposta terminar: o Claude Code atende uma por vez." | A ponte atende uma resposta por vez. |

### Falhas de uma resposta

| Título | O que fazer |
| --- | --- |
| "A ponte não aceita as ferramentas do agente" | Suba a ponte de novo com `--porta-mcp 8766`. |
| "O Claude Code terminou sem responder" | Leia o motivo na linha abaixo. A mensagem avisa que o custo daquela chamada se perdeu. |
| "O gateway respondeu N" | Leia o que o gateway disse e confira o modelo. |
| "O modelo falhou" | Leia a linha abaixo e envie de novo. |
| "A configuração do modelo está incompleta" | Confira em **Configurações → Modelo**. |
| "O modelo não está configurado" | Escolha o modelo em **Configurações → Modelo** e teste a conexão. |
| "O modelo recusou responder" | Reformule a mensagem. |
| "O agente terminou sem responder" | Envie a mensagem de novo. |
| "A plataforma reiniciou antes da resposta" | Envie a mensagem de novo. |
| "A plataforma falhou ao gerar a resposta" | Envie a mensagem de novo. |

A falha da ponte, do gateway e do Claude Code também aparece como o resultado do [teste de conexão](#resultados-do-teste-de-conexão) correspondente.

### Recusas da conversa

| Mensagem | Quando |
| --- | --- |
| "Escreva a mensagem." | Você enviou uma mensagem vazia. |
| "Espere a resposta anterior terminar." | Você enviou outra mensagem com uma resposta em curso. |
| "Não achei a conversa N." | A conversa não existe. |
| "O agente X foi excluído. A conversa fica só para leitura. …" | Você tentou enviar a uma conversa de um agente excluído. Comece outra com um agente que existe. |

### Motivos de uma leitura que falhou

O rastro de uma resposta ou de uma execução mostra o que o agente pediu e não leu.

| Mensagem | O que fazer |
| --- | --- |
| "A conta Atlassian não está configurada nesta plataforma. Configure em Configurações, Atlassian, e teste a conexão." | Configure a Atlassian. |
| "O card CHAVE não existe no Jira, ou a conta EMAIL não tem acesso a ele." | Confira a chave e a conta. |
| "“X” não é uma chave de card. Use o projeto, um hífen e o número, como PSR-482." | Use a chave no formato `PSR-482`. |
| "A página N não existe no Confluence, ou a conta EMAIL não tem acesso a ela." | Confira o id da página e a conta. |
| "A página N está no espaço X, fora dos espaços que este agente pode ler (LISTA)." | Marque o espaço no cadastro do agente. |
| "Nenhum mandate vigente tem esses códigos." | Confira os códigos em **Construir → Mandates**. |
| "Não há mandates cadastrados nesta instalação." | Cadastre os mandates. |
| "Não há skill chamada X. As que você pode carregar: LISTA." | Nada a fazer. O agente pediu uma skill que não está no catálogo. |
| "A skill X é fixa e já está nas suas instruções." | Nada a fazer. A skill já vale. |

### Mensagens da leitura do Atlassian

| Mensagem | O que fazer |
| --- | --- |
| "Sem conexão com SITE (TIPO). Confira a rede e tente de novo." | Confira a rede. |
| "O Atlassian recusou o e-mail ou o API token. Teste a conexão em Configurações, Atlassian." | Teste a conexão e troque o token. |
| "A conta EMAIL não tem permissão para ler isso." | Peça acesso ou use outra conta. |
| "O Atlassian respondeu N. Tente de novo." | Tente de novo. |
| "O Atlassian respondeu num formato que a plataforma não lê." | Tente de novo. Se persistir, avise quem administra a plataforma. |

## Mensagens dos cadastros

### Recusas ao excluir

| Mensagem | O que fazer |
| --- | --- |
| "O agente “X” está no workflow Y. Tire o agente das fases desse workflow antes de excluir." | Edite o workflow e tire o agente das fases. |
| "A skill “X” é fixa no agente Y. Tire a skill desse agente antes de excluir." | Edite o agente e desmarque a skill. |

### Outras recusas

| Mensagem | Quando |
| --- | --- |
| "Já existe um agente com este nome." | O nome repete o de outro agente. O mesmo vale para skill e workflow. |
| "O agente 3 não existe mais. Recarregue a página." | O formulário usa um agente ou uma skill que alguém excluiu. O código muda com o item. |
| "Não achei o agente 3 nesta instalação." | O item que você pediu não existe. O código muda com o item. |

### Avisos de um cadastro

| Mensagem | Quando |
| --- | --- |
| "MAN-NN criado." | Você criou um mandate. |
| "MAN-NN ganhou a versão N." | Você salvou uma mudança num mandate. |
| "Nada mudou, então nenhuma versão nova foi criada." | Você salvou sem mudar nada. |
| "Workflow X salvo." | Você salvou um workflow. |

### Campos obrigatórios

| Mensagem | Campo |
| --- | --- |
| "Dê um título ao mandate." | **Título** do mandate. |
| "Escreva o texto do mandate." | **Texto** do mandate. |
| "Dê um nome à skill." | **Nome** da skill. |
| "Escreva a descrição: é por ela que o agente decide se a skill serve." | **Descrição** da skill. |
| "Escreva as instruções da skill." | **Instruções** da skill. |
| "Dê um nome ao agente." | **Nome** do agente. |
| "Escreva a descrição: é por ela que você escolhe o agente numa fase." | **Descrição** do agente. |
| "Escreva as instruções do agente." | **Instruções** do agente. |
| "Marque ao menos um espaço do Confluence, ou desligue a fonte." | **Fontes**, com o **Confluence** ligado. |
| "Use a chave do espaço, como ARQ." | A chave de um espaço do Confluence veio fora do formato. |
| "Dê um nome ao workflow." | **Nome** do workflow. |
| "Escreva a descrição do workflow." | **Descrição** do workflow. |
| "Adicione ao menos uma fase." | **Fases**. |
| "Use até 20 fases." | **Fases**. |
| "Dê um nome à fase." | **Nome da fase**. |
| "Escolha o agente desta fase." | **Agente**. |
| "Escreva a instrução da fase." | **Instrução**. |
| "Escreva o critério do portão." | **Critério do portão**. |
| "Use até N caracteres." | Qualquer campo que passou do limite. |

## Mensagens das configurações

| Mensagem | Campo |
| --- | --- |
| "Use o endereço que a ponte imprimiu, só com host e porta, como http://192.168.80.1:8765." | **URL da ponte** |
| "Cole o token que a ponte imprimiu ao subir." | **Token da ponte** |
| "A URL da ponte mudou. Cole o token de novo: o guardado só vai para a URL antiga." | **Token da ponte** |
| "A URL do gateway precisa começar com http:// ou https://." | **URL do gateway** |
| "A URL do gateway não pode trazer usuário e senha." | **URL do gateway** |
| "Tire o /v1 do fim da URL do gateway: a plataforma põe o /v1." | **URL do gateway** |
| "Informe a chave do gateway." | **Chave** |
| "A URL do gateway mudou. Informe a chave de novo: a guardada só vai para a URL antiga." | **Chave** |
| "Informe o nome deste nível no gateway." | **Mapa de modelos** |
| "O nome do modelo não tem espaço." | **Mapa de modelos** |
| "O site precisa ser https://<nome>.atlassian.net." | **Site** |
| "Informe o e-mail da sua conta Atlassian, como ana@empresa.com." | **E-mail** |
| "Cole o API token criado em id.atlassian.com." | **API token** |
| "O site mudou. Cole o API token de novo: o guardado só vai para o site antigo." | **API token** |
| "Tem um caractere que não vai num cabeçalho HTTP. Cole de novo." | **Token da ponte**, **Chave** ou **API token** |
| "Este texto tem um caractere inválido." | Qualquer texto livre |

## Mensagens dos pacotes

| Mensagem | O que fazer |
| --- | --- |
| "O pacote passa de 1 MB. Exporte menos agentes, skills e workflows por pacote." | Exporte em partes. |
| "Marque ao menos um agente, uma skill ou um workflow." | Marque algo antes de exportar. |
| "Este arquivo não é um pacote da plataforma de agentes: não é JSON." | Escolha o arquivo `pacote-agentes-AAAA-MM-DD.json`. |
| "Este arquivo não é um pacote da plataforma de agentes." | Escolha o arquivo certo. |
| "Este pacote usa a versão N do formato, e esta plataforma lê até a versão M. Atualize a plataforma para importar." | Atualize a plataforma de destino. |
| "Este pacote não diz uma versão do formato que a plataforma conheça." | Exporte o pacote de novo. |
| "Este pacote não é válido. DETALHE" | Leia o detalhe. O arquivo foi mudado ou está incompleto. |
| "O agente “X” fixa a skill “Y”, que não está no pacote." | Exporte de novo com a skill. |
| "O workflow “X” usa o agente “Y”, que não está no pacote." | Exporte de novo com o agente. |
| "O pacote tem mais de um agente chamado “X”." | O mesmo vale para skill e workflow. Corrija o arquivo ou exporte de novo. |
| "Escolha o que fazer com o TIPO “X”, que já existe aqui." | Escolha **Pular**, **Substituir** ou **Manter os dois** para o item. |

## Mensagens gerais

| Mensagem | O que significa | O que fazer |
| --- | --- | --- |
| "A plataforma não respondeu. Tente de novo." | O navegador não chegou à plataforma. | Confira se a plataforma está no ar e tente de novo. |
| "A plataforma não respondeu (status N). Tente de novo." | A plataforma respondeu com um erro que a tela não explica. O status 403 vem com o texto "Pedido de outra origem recusado." | Atualize a página e tente de novo. Se o status é 403, abra a plataforma pelo endereço dela e não por outra página. |
| "Confira os campos marcados." | Um campo tem um valor que a plataforma recusa. | Leia a mensagem sob cada campo marcado. |
| "Preencha este campo." | O campo está vazio. | Preencha. |
| "Escolha uma das opções." | O valor não é uma das opções. | Escolha na lista. |
| "O PNG passa de 8 MB." | O PNG de um diagrama é grande demais. | Peça ao agente um diagrama menor. |
| `Invalid host header` | Você abriu a plataforma por um nome que ela não atende. O navegador mostra esse texto, em inglês, com o status 400. | Abra `http://127.0.0.1:8000` ou `http://localhost:8000`. Para outro nome, defina `PLATAFORMA_HOSTS`. Veja [Instalar e subir](../../README.md#instalar-e-subir). |
