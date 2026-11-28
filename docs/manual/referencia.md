# Referência da tela

Os nomes que a web mostra, os status de cada coisa e as mensagens de erro, com o que fazer. As tabelas seguem o vocabulário da web, em `web/src/domain/vocab.ts` e `web/src/domain/builder.ts`.

## Páginas

| Item do menu | Endereço | Título da página |
| --- | --- | --- |
| **Painel** | `/` | Painel |
| **Executar agente** | `/executar` | Executar agente |
| **Executar workflow** | `/executar-workflow` | Executar workflow |
| **Execuções** | `/execucoes` | Minhas execuções |
| **Propostas** | `/propostas` | Propostas |
| **Gabaritos** | `/gabaritos` | Gabaritos |
| **Regras** | `/regras` | Regras |
| **Catálogo** | `/catalogo` | Catálogo |
| **Builder** | `/builder` | Builder |
| **Jira** | `/jira` | Conectar Jira |

## Avisos e erros em qualquer tela

Um aviso vermelho de erro tem um título, a mensagem e, no fim, `Código <código> · request_id <id>`. Mande o código e o `request_id` quando pedir ajuda.

Dois códigos têm o mesmo título em toda tela:

| Código | Título | O que fazer |
| --- | --- | --- |
| `budget_exceeded` | Orçamento diário esgotado | Espere o orçamento zerar à 0h UTC, ou use outro agente. Veja [Lidar com orçamento esgotado](guias/orcamento-e-conteudo-expirado.md#quando-o-orçamento-diário-acabou). |
| `payload_expired` | Conteúdo expirado pela retenção | Rode a avaliação de novo e repita a ação na execução nova. |

Alguns avisos trazem o link da tela que resolve o problema:

| Código | Link |
| --- | --- |
| `jira_not_connected` | **Conectar o Jira** |
| `jira_reconnect_required` | **Reconectar o Jira** |
| `jira_write_scope_missing` | **Reconectar o Jira** |
| `confluence_scope_missing` | **Reconectar o Jira** |

## Execuções

### Tipo da execução

| Tipo | O que a execução faz |
| --- | --- |
| Avaliação | Um agente de avaliação confere a issue contra as regras. |
| Proposta de correção | O agente propõe um texto novo para o campo de um achado. |
| Eval de gabarito | O agente roda sobre os casos aceitos de um gabarito. |
| Geração de artefato | Um agente gerador escreve o artefato e propõe publicá-lo. |
| Workflow de agentes | Vários agentes rodam em sequência sobre a mesma issue. |
| PR ou issue do Builder | A plataforma abre no GitHub o que o Builder propôs. |

### Status da execução

| Status | Quer dizer | Muda sozinho |
| --- | --- | --- |
| Na fila | A execução espera o worker. | Sim |
| Em andamento | O agente está rodando. | Sim |
| Aguardando decisão | Uma proposta espera uma pessoa. | Não: muda quando alguém decide. |
| Concluída | A execução terminou. | Não |
| Falhou | A execução terminou com erro. O aviso diz o motivo. | Não |
| Cancelada | A execução foi cancelada, ou a proposta dela foi rejeitada ou venceu. | Não |

O botão **Cancelar execução** só aparece enquanto a execução está **Na fila** e não tem proposta.

### Eventos da linha do tempo

| Evento | Quer dizer |
| --- | --- |
| Entrou na fila | A plataforma aceitou o pedido. |
| Começou | O worker pegou a execução. |
| Etapa concluída | Uma etapa terminou. O nome da etapa vem depois. |
| Passo pulado | Num workflow, a condição do passo não valeu. |
| Aguardando decisão sobre a proposta | A execução parou numa proposta. |
| Concluída | A execução terminou. |
| Falhou | A execução terminou com erro. |
| Voltou para a fila | O worker caiu, e a execução vai rodar de novo. |
| Cancelada | A execução foi cancelada. |

### Etapas

| Etapa | Em que execução |
| --- | --- |
| Leitura da issue | Avaliação |
| Seleção das regras | Avaliação |
| Avaliação | Avaliação |
| Validação da evidência | Avaliação |
| Leitura do valor atual do campo | Proposta de correção |
| Rascunho da proposta | Proposta de correção e geração |
| Conferência da proposta | Proposta de correção |
| Abertura da proposta | Proposta de correção e geração |
| Espera pela decisão | Proposta de correção e geração |
| Escrita no Jira | Proposta de correção |
| Leitura da issue e das páginas do Confluence | Geração |
| Conferência do artefato | Geração |
| Revisão pelas regras | Geração |
| Publicação no Confluence | Geração |

### Erros de execução

O aviso vermelho da execução que falhou tem um destes títulos, com o código abaixo.

| Título | Código | O que fazer |
| --- | --- | --- |
| Execução interrompida várias vezes | `worker_lost` | Peça a execução de novo. Se repetir, mande o identificador da execução ao suporte. |
| Issue não encontrada | `issue_not_found` | Confira a chave. Confira no Jira se você consegue abrir a issue. |
| Jira não conectado | `jira_not_connected` | Clique em **Conectar o Jira** e peça de novo. |
| Reconexão com o Jira necessária | `jira_reconnect_required` | Clique em **Reconectar o Jira** e peça de novo. |
| Erro do Jira | `jira_error` | Espere alguns minutos e peça de novo. |
| Erro do Confluence | `confluence_error` | Espere alguns minutos e peça de novo. |
| Erro do modelo de linguagem | `llm_error` | Peça de novo. Se repetir, avise o suporte. |
| O modelo recusou responder | `llm_refusal` | Confira se a issue tem texto que pareça uma instrução ao agente. Se não tiver, avise o suporte. |
| Resposta do modelo inválida | `invalid_llm_output` | Peça de novo. |
| Configuração incompleta | `config_error` | Avise quem opera a plataforma. |
| Regra do domínio | `domain_rule` | Leia a mensagem: ela diz que regra o pedido quebrou. |
| A definição mudou depois do início | `definition_changed` | Peça de novo. O agente ou o workflow mudou no deploy. |
| O orçamento diário do agente acabou no meio da execução | `budget_exceeded` | Peça de novo depois da 0h UTC. |
| Erro interno | `internal_error` | Mande o identificador da execução ao suporte. |

### Recusas ao executar um workflow

| Título do aviso | Código | O que fazer |
| --- | --- | --- |
| Conecte o Jira antes de executar: cada agente lê a issue com o seu acesso. | `jira_not_connected` | Conecte o Jira. |
| A sua conexão com o Jira precisa ser refeita antes de executar. | `jira_reconnect_required` | Reconecte o Jira. |
| A chave deste pedido já foi usada com outro conteúdo. Recarregue a página e peça de novo. | `idempotency_conflict` | Recarregue a página. |
| A API recusou o pedido. Confira as opções dos passos. | `validation_error` | Confira as caixas de opção dos passos. |
| Este workflow não existe mais no deploy. Recarregue a página. | `not_found` | Recarregue a página. |

A chave de issue fora do formato `PROJETO-número` aparece no próprio campo: **A API recusou a chave: use o formato PROJETO-número, como PSR-431.**

## Achados

### Veredito

| Veredito | Quer dizer |
| --- | --- |
| Atende | A issue cumpre a regra. |
| Não atende | A issue não cumpre a regra. |
| Inconclusivo | O agente não chegou a um veredito. O motivo vem ao lado. |

O **Veredito geral** é **Não atende** quando ao menos uma regra obrigatória não é atendida. Senão, é **Inconclusivo** quando ao menos uma regra obrigatória é inconclusiva. Senão, é **Atende**. Sem regra obrigatória que se aplique, é **Inconclusivo**.

### Severidade

| Severidade | Conta para o veredito geral |
| --- | --- |
| Obrigatória | Sim |
| Orientação | Não |

### Motivos de Inconclusivo

| Motivo | Quer dizer |
| --- | --- |
| campo não mapeado para esta issue | O campo que a regra lê não existe no projeto ou no tipo da issue. |
| a evidência citada não confere com a issue | O trecho citado pelo agente não está na issue. |
| resposta do modelo inválida | O modelo respondeu fora do formato. |
| o modelo recusou responder | O modelo não respondeu sobre a regra. |
| o modelo não respondeu sobre esta regra | O modelo respondeu sobre as outras regras, mas não sobre esta. |
| nenhuma regra se aplica à issue | Nenhuma regra obrigatória vale para o projeto e o tipo da issue. |
| o modelo não chegou a uma conclusão | O modelo disse que não dá para decidir. |

### Feedback do achado

| Tela | Quer dizer |
| --- | --- |
| Você concordou com este achado. | Você clicou em **Concordo**. |
| Você discordou deste achado (veredito correto: …). Caso proposto … no gabarito … | Você discordou. A issue virou um caso proposto no gabarito. |
| Proposta de correção: <status> · Ver a proposta | O último pedido de proposta do achado já abriu a proposta. |
| Pedido de proposta de correção: <status> · Ver a execução da proposta | O último pedido de proposta ainda prepara a proposta. |

## Workflows

### Status do passo

| Status | Quer dizer |
| --- | --- |
| Ainda não começou | O passo espera os anteriores. |
| Em andamento | O agente do passo está rodando. |
| Aguardando decisão | O passo abriu uma proposta que espera uma pessoa. |
| Concluído | O passo terminou. |
| Falhou | O passo terminou com erro. |
| Proposta não aplicada | A proposta do passo foi rejeitada, venceu, ficou desatualizada ou falhou. |
| Pulado | A condição do passo não valeu. O **Motivo** diz qual. |
| Não rodou | O workflow terminou antes do passo. |

### Colunas dos passos no catálogo

| Coluna | Valores |
| --- | --- |
| Roda quando | **Sempre**, ou a condição sobre um passo anterior, como `step.dor.overall in [pass]`. |
| Se não der certo | **Para o workflow** ou **Segue para o próximo passo**. Vale quando o passo é pulado, falha ou não tem a proposta aplicada. |
| Contexto de | Os passos anteriores cujo artefato o agente do passo recebe. |
| Opções | As opções que o workflow dá ao agente, ou **Padrão do agente**. |

## Geração de artefatos

### Tipos de diagrama

Infraestrutura na nuvem, Infraestrutura on-premises, C4 nível 1 (contexto), C4 nível 2 (contêineres), Workflow numerado e Diagrama de sequência.

### Páginas fora do contexto

| Motivo na seção Contexto lido | Quer dizer |
| --- | --- |
| você não lê a página no Confluence, ou ela não existe | A sua permissão não alcança a página, ou o link está quebrado. |
| o link não diz o id da página (link curto) | Troque o link curto pelo link completo da página. |
| o limite de texto do contexto acabou antes dela | As páginas anteriores já ocuparam o limite de texto. |
| o link é de outro site do Confluence, não do site conectado | O link aponta para outro site da Atlassian. |

Uma página usada também pode vir com **cortada pelo limite de texto**: só o começo dela entrou.

## Propostas

### Tipo da proposta

| Tipo | Onde escreve |
| --- | --- |
| Correção de campo | Um campo da issue no Jira. |
| Publicação no Confluence | Uma página no Confluence e um comentário com o link na issue. |

### Status da proposta

| Status no filtro | Na correção de campo | Na publicação no Confluence | Quer dizer |
| --- | --- | --- | --- |
| Aguardando decisão | Aguardando decisão | Aguardando decisão | Nada foi escrito. A proposta espera aprovação ou rejeição. |
| Aprovada | Aprovada | Aprovada | Aprovada. A escrita sai em seguida, com o acesso de quem aprovou. |
| Escrevendo | Escrevendo no Jira | Publicando no Confluence | A plataforma está escrevendo. |
| Aplicada | Aplicada no Jira | Publicada no Confluence | O Jira tem o valor aprovado, ou a página está publicada e a issue tem o comentário com o link. |
| Rejeitada | Rejeitada | Rejeitada | Nada foi escrito. |
| Vencida | Vencida | Vencida | A proposta venceu antes da escrita. Nada foi escrito. |
| Desatualizada | Desatualizada | Desatualizada | O campo ou a página mudou depois da proposta. Nada foi escrito. Peça outra proposta. |
| Falhou | Falhou | Falhou | A escrita não foi concluída. O aviso diz o motivo. |

Uma proposta vence 24 horas depois de aberta.

### Erros da proposta

| Código | Mensagem | O que fazer |
| --- | --- | --- |
| `payload_mismatch` | O conteúdo gravado não é o que foi aprovado; a plataforma não escreveu. | Peça outra proposta. |
| `jira_write_scope_missing` | A conexão de quem aprovou não tem o escopo de escrita. | Reconecte o Jira com permissão de escrita e peça outra proposta. |
| `jira_forbidden` | O Jira não deixa quem aprovou editar este campo. | Peça a aprovação a quem edita o campo no Jira. |
| `jira_rejected` | O Jira recusou o valor proposto. | Peça outra proposta ou edite o campo no Jira. |
| `jira_error` | O Jira falhou e o valor não foi escrito. | Peça outra proposta mais tarde. |
| `write_unconfirmed` | Não deu para confirmar a escrita. Confira a issue no Jira. Na publicação: confira a página no Confluence e o comentário na issue. | Abra a issue ou a página e confira o valor. |
| `confluence_error` | O Confluence falhou e a página não foi publicada. | Gere o artefato de novo mais tarde. |
| `confluence_forbidden` | O Confluence não deixa quem aprovou publicar neste espaço. | Peça a aprovação a quem publica no espaço. |
| `confluence_rejected` | O Confluence recusou a página proposta. | Gere o artefato de novo. |
| `run_ended` | A execução da proposta terminou antes da escrita; nada foi escrito. | Peça outra proposta na execução de origem, ou gere o artefato de novo. |

### Recusas da decisão

| Título do aviso | Código |
| --- | --- |
| A proposta mudou desde que esta tela a mostrou. Revise o diff atualizado antes de aprovar. | `payload_mismatch` |
| A proposta venceu e não pode mais ser aprovada. | `proposal_expired` |
| A sua conexão com o Jira não permite escrita. Reconecte o Jira para aprovar. | `jira_write_scope_missing` |
| A sua conexão com a Atlassian não permite publicar no Confluence. Reconecte o Jira para aprovar. | `confluence_scope_missing` |
| A proposta já foi decidida. Veja o status atualizado. | `invalid_transition` |

## Regras

### Status da versão

| Status | Quer dizer | Decisões oferecidas |
| --- | --- | --- |
| Rascunho | A versão está sendo escrita. | Enviar para revisão, Descartar rascunho, Editar rascunho |
| Em revisão | A versão espera um owner. | Aprovar, Pedir mudança |
| Aprovada | A versão vale a partir de **Válida desde**. | Aposentar, Criar nova versão |
| Aposentada | A versão saiu das avaliações. | Nenhuma |
| Descartada | O rascunho foi descartado. | Nenhuma |

### Quem decide

| Decisão | Quem vê o botão | O que a tela pede |
| --- | --- | --- |
| Enviar para revisão | Qualquer pessoa | Nada |
| Aprovar | Owners da regra. A plataforma recusa quem criou ou editou a versão. | Nada |
| Pedir mudança | Owners da regra | Uma nota |
| Aposentar | Owners da regra | Confirmação. Não tem volta. |
| Descartar rascunho | Owners e quem criou a versão | Confirmação |
| Editar rascunho | Owners e quem criou a versão | Nada |

### Campos da regra

Título, Texto, Severidade, Escopo, Campos lógicos, Agentes, Válida desde, Válida até, Fonte, Área responsável, Exemplo da especificação e Owners. Para enviar à revisão, a regra precisa de severidade, escopo, campos lógicos, agentes, vigência, fonte e área responsável.

### Origem

| Origem | Quer dizer |
| --- | --- |
| Importada de um prompt Rovo | A versão veio da importação. A aba **Origem** mostra a página e o prompt. |
| Carregada do catálogo em git (YAML) | A versão veio do arquivo da regra no repositório. |
| Criada na plataforma | A versão foi criada pela web. |

### Eventos do histórico

| Evento | Quer dizer |
| --- | --- |
| Rascunho criado | A versão nasceu, pela criação da regra, pela importação ou por **Criar nova versão**. |
| Rascunho editado | Alguém salvou o rascunho. |
| Em revisão | Alguém enviou a versão para revisão. |
| Mudança pedida, voltou para rascunho | Um owner pediu mudança. A nota vem ao lado. |
| Aprovada | Um owner aprovou a versão. |
| Aposentada | A versão saiu das avaliações. Quando uma versão nova é aprovada, a nota diz qual a substituiu. |
| Descartada | O rascunho foi descartado. |

### Recusas ao escrever na regra

| Título do aviso | Código |
| --- | --- |
| A versão mudou de status desde que esta tela a mostrou. Veja o status atualizado. | `invalid_transition` |
| Falta conteúdo para enviar à revisão. Severidade, escopo, campos lógicos, agentes, vigência, fonte e área responsável são obrigatórios. | `incomplete_mandate` |
| Um campo lógico da regra não é lido por um dos agentes marcados. | `unknown_field` |
| Um agente da regra não existe na plataforma. Edite o rascunho e marque só agentes da lista. | `unknown_agent` |
| Esta regra já tem uma versão aberta, em rascunho ou em revisão. Termine ou descarte essa versão antes. | `open_draft_exists` |
| Você criou ou editou esta versão. Outro owner da regra precisa aprovar. | `same_editor_cannot_approve` |
| A versão mudou desde que esta tela a mostrou. Leia o texto atualizado antes de aprovar. | `mandate_changed` |
| Só os owners da regra aprovam, pedem mudança, aposentam ou trocam os owners. | `not_owner` |

## Gabaritos

### Status do gabarito

| Status | Quer dizer |
| --- | --- |
| Rascunho | O gabarito está sendo montado e não roda. |
| Ativo | O gabarito roda. |
| Arquivado | O gabarito não roda nem recebe casos. |

### Status do caso

| Status | Quer dizer | Ações do owner |
| --- | --- | --- |
| Proposto | O caso espera o aceite. Ele não entra na métrica. | Aceitar caso, Rejeitar caso |
| Aceito | O caso entra no eval. | Aposentar caso |
| Aposentado | O caso saiu do eval. | Nenhuma |
| Rejeitado | O caso não entra. | Nenhuma |

Só casos propostos ou aceitos recebem rótulo.

### Origem do caso

| Origem | Quer dizer |
| --- | --- |
| Proposto à mão | Alguém usou **Propor um caso à mão**. |
| Discordância em uma execução | Alguém discordou de um achado. |
| Importado | O caso veio de um arquivo de gabarito. |

### Consenso por regra

| Consenso | Quer dizer |
| --- | --- |
| Acordo: <veredito> | Todos os rótulos em vigor dão o mesmo veredito. |
| Disputa | Os rótulos dão vereditos diferentes. O caso fica fora da métrica nessa regra. |
| Rotular de novo | Os rótulos são de uma versão da regra que não é a em vigor. |
| Sem rótulo | Ninguém rotulou a regra. |

### Tipos de crítica

| Tipo | Efeito quando o owner aceita |
| --- | --- |
| Rótulo errado | Com veredito proposto, cria um rótulo de quem resolve com esse veredito. |
| Snapshot insuficiente | Devolve o caso para proposto. |
| Regra ambígua | Só registra a crítica. |
| Caso irrelevante | Aposenta o caso. |
| Meta errada | Só registra a crítica. |
| Outro | Só registra a crítica. |

O alvo da crítica é o **Gabarito**, um **Caso**, um **Rótulo** ou uma **Regra**. A crítica fica **Aberta** até o owner resolver. Depois, fica **Aceita** ou **Rejeitada**, com a nota.

### Resultado de cada par de caso e regra no eval

| Resultado | Quer dizer |
| --- | --- |
| Correto | O agente deu o veredito esperado. |
| Reprovou indevidamente | O esperado era **Atende**, e o agente disse **Não atende**. |
| Aprovou indevidamente | O esperado era **Não atende**, e o agente disse **Atende**. |
| Inconclusivo | O agente disse **Inconclusivo**. |
| Evidência inválida | O trecho citado pelo agente não confere com o caso. |
| Fora da métrica | O consenso do caso nessa regra não é **Acordo**: é **Disputa**, **Rotular de novo** ou **Sem rótulo**. |

### Metas do gate

| Meta | Valor |
| --- | --- |
| Máx. de reprovação indevida | Fração de 0 a 1. |
| Máx. de aprovação indevida | Fração de 0 a 1. |
| Máx. de inconclusivos | Fração de 0 a 1. |
| Máx. de evidência inválida | Fração de 0 a 1. |
| Mín. de casos pontuados | Número de casos. |

O gate **Passou** quando todas as metas são cumpridas. Um gabarito novo começa com 0,1, 0,1, 0,2, 0 e 10.

## Conexão com o Jira

| Status | Quer dizer |
| --- | --- |
| Não conectado | Você ainda não conectou, ou desconectou. |
| Conectado | A conexão vale. **Escrita no Jira** e **Publicar no Confluence** dizem o que ela permite. |
| Precisa reconectar | O Jira recusou renovar o seu acesso. Reconecte. |

As mensagens da volta da Atlassian estão em [Conectar o Jira](guias/conectar-o-jira.md#se-a-conexão-não-for-concluída).

## Builder

### Status do pedido

| Status | Quer dizer |
| --- | --- |
| Rascunho | Revise a recomendação, a validação e o diff. Nada sai da plataforma antes da aprovação. |
| Aprovado | O worker vai criar a branch e abrir o PR ou a issue. |
| Abrindo no GitHub | O worker está criando a branch e abrindo o PR ou a issue. |
| Aberto no GitHub | O PR ou a issue está aberto. A revisão e o merge são de uma pessoa, no GitHub. |
| Base mudou | O branch base andou antes de a branch existir. Nada foi escrito. Mande uma mensagem para refazer o rascunho. |
| Falhou | O PR ou a issue não foi aberto. O motivo vem abaixo. |

### Recomendação

Criar um workflow, Alterar um workflow, Criar um agente, Alterar um agente, Falta uma Skill: abrir solicitação de implementação, e O Builder precisa de mais detalhes.

### Estado no GitHub

| Estado | Quer dizer |
| --- | --- |
| Aberto | O PR ou a issue está aberto. |
| Merged | O PR entrou no branch base. |
| Fechado sem merge | O PR ou a issue foi fechado sem entrar. |

### Motivos de falha

| Código | Motivo |
| --- | --- |
| `github_unavailable` | O worker não tem `GITHUB_TOKEN`. |
| `github_forbidden` | O GitHub recusou o token, sem permissão no repositório. |
| `github_error` | O GitHub respondeu com erro. |
| `github_transient` | O GitHub falhou de forma passageira, por rede ou 5xx, em todas as tentativas. |
| `github_rate_limited` | O GitHub limitou a taxa de requisições em todas as tentativas. |
| `branch_conflict` | A branch do pedido já existe com outro conteúdo. |
| `run_ended` | A execução que abria o PR terminou sem abrir. |

### Recusas

| Título do aviso | Código |
| --- | --- |
| Tire o segredo da mensagem: o Builder não guarda nem envia token, chave ou senha. | `secret_in_message` |
| O rascunho mudou desde que a página carregou. Recarregue e confira de novo antes de aprovar. | `diff_mismatch` |
| Este rascunho não pode ser aprovado. | `not_approvable` |
| O pedido já não aceita esta ação. Recarregue a página. | `invalid_transition` |
| Outra mensagem entrou na conversa. Recarregue a página. | `conversation_changed` |
| O Builder está indisponível neste ambiente. | `builder_unavailable` |

## Catálogo

| Efeito da Skill | Quer dizer |
| --- | --- |
| Leitura | A Skill só lê. |
| Proposta | A Skill abre uma proposta. |
| Escrita | A Skill escreve no Jira ou no Confluence, depois da aprovação. |

## Prazos e limites

Os valores são os da configuração atual do deploy, em `config/platform.toml`.

| O quê | Valor |
| --- | --- |
| Validade de uma proposta | 24 horas |
| Validade de um pedido de conexão com o Jira | 10 minutos |
| Conteúdo das execuções e das propostas | 90 dias depois do fim |
| Orçamento diário do Arquiteto de Soluções | US$ 20, provisório |
| Orçamento diário de cada um dos outros agentes | US$ 10, provisório |
| Orçamento diário do Builder | US$ 5, provisório |
| Hora em que o orçamento zera | 0h UTC |
| Casos por gabarito | 200 |
