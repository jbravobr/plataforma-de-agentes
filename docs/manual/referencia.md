# Referência da tela

Os nomes que a web mostra, as situações de cada coisa e as mensagens de erro, com o que fazer. As tabelas seguem o vocabulário da web, em `web/src/domain/vocab.ts` e `web/src/domain/builder.ts`.

## Páginas

O menu tem quatro áreas. O grupo do alto não tem título.

| Área | Item do menu | Endereço | Título da página |
| --- | --- | --- | --- |
| Início (grupo do alto) | **Início** | `/` | Início |
| | **Executar agente** | `/executar` | Executar agente |
| | **Executar fluxo** | `/executar-workflow` | Executar fluxo |
| | **Execuções** | `/execucoes` | Minhas execuções |
| Construir | **Catálogo** | `/catalogo` | Catálogo |
| | **Construtor** | `/builder` | Construtor |
| Qualidade | **Propostas** | `/propostas` | Propostas |
| | **Regras** | `/regras` | Regras |
| | **Gabaritos** | `/gabaritos` | Gabaritos |
| Configurações | **Jira** | `/jira` | Conectar Jira |

## Nomes no código

A web, o código e os arquivos chamam algumas coisas de nomes diferentes. Este manual usa o nome da web.

| Nome na web | Nome no código e nos arquivos |
| --- | --- |
| Regra | `Mandate`, `mandates/` |
| Execução | `run`, `runs` |
| Gabarito | `suite` |
| Execução do gabarito | `eval` |
| Fluxo | `workflow`, `workflows/` |
| Habilidade | `Skill` |
| Construtor | `builder` |
| Responsável | `owner` |
| Código do conteúdo | `hash`, `payload_hash` |
| Diferenças | `diff` |

## Avisos e erros em qualquer tela

Um aviso vermelho de erro tem um título, a mensagem e, no fim, `Código do erro <código>, protocolo <id>`. Mande o código e o protocolo quando pedir ajuda. O aviso de uma execução que falhou traz só `Código <código>`. Nesse caso, mande o identificador da execução.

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
| Teste de gabarito | O agente roda sobre os casos aceitos de um gabarito. |
| Geração de artefato | Um agente gerador escreve o artefato e propõe publicá-lo. |
| Fluxo de agentes | Vários agentes rodam em sequência sobre a mesma issue. |
| PR ou issue do Construtor | A plataforma abre no GitHub o que o Construtor propôs. |

### Situação da execução

| Situação | Quer dizer | Muda sozinha |
| --- | --- | --- |
| Na fila | A execução espera o worker. | Sim |
| Em andamento | O agente está rodando. | Sim |
| Aguardando decisão | Uma proposta espera uma pessoa. | Não: muda quando alguém decide. |
| Concluída | A execução terminou. | Não |
| Falhou | A execução terminou com erro. O aviso diz o motivo. | Não |
| Cancelada | A execução foi cancelada, ou a proposta dela foi rejeitada ou venceu. | Não |

O botão **Cancelar execução** só aparece enquanto a execução está **Na fila** e não tem proposta. Num fluxo, ele só aparece antes da primeira tentativa.

### Eventos da linha do tempo

| Evento | Quer dizer |
| --- | --- |
| Entrou na fila | A plataforma aceitou o pedido. |
| Começou | O worker pegou a execução. |
| Etapa concluída | Uma etapa terminou. O nome da etapa vem depois. |
| Passo pulado | Num fluxo, a condição do passo não valeu. |
| Aguardando decisão sobre a proposta | A execução parou numa proposta. |
| Concluída | A execução terminou. |
| Falhou | A execução terminou com erro. |
| Voltou para a fila | O worker caiu, e a execução vai rodar de novo. |
| Cancelada | A execução foi cancelada. |

### Detalhes de um evento

Depois do nome do evento, a linha do tempo pode trazer detalhes.

| Detalhe | Quer dizer |
| --- | --- |
| tentativa N | A tentativa de execução em que o evento ocorreu. |
| N ms | O tempo que a etapa levou, em milissegundos. |
| passo X | O passo do fluxo a que o evento pertence. |
| error_code: … | O código de uma falha, o mesmo da tabela de [Erros de execução](#erros-de-execução). |
| motivo: … | Por que a chamada ao modelo de linguagem falhou. A tabela de [Motivos de uma falha do modelo de linguagem](#motivos-de-uma-falha-do-modelo-de-linguagem) explica cada um. |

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
| A definição mudou depois do início | `definition_changed` | Peça de novo. O agente ou o fluxo mudou na instalação. |
| O orçamento diário do agente acabou no meio da execução | `budget_exceeded` | Peça de novo depois da 0h UTC. |
| Erro interno | `internal_error` | Mande o identificador da execução ao suporte. |

### Motivos de uma falha do modelo de linguagem

Quando o código é `llm_error`, o evento **Falhou** da linha do tempo traz `motivo: …`. O `claude` é o programa Claude Code, que a plataforma chama para consultar o modelo. Cada motivo termina com `por isso o custo da chamada não foi informado`: a plataforma não recebe o custo de uma chamada que o `claude` não terminou, e esse custo não entra no gasto do agente. A tela não mostra o que o `claude` escreveu na saída de erro. Quando o `claude` sai sozinho, quem opera a plataforma encontra essa saída no log da execução que falhou.

| Motivo | Quer dizer | O que fazer |
| --- | --- | --- |
| `o claude travou: passou do prazo de N s e foi encerrado` | O `claude` ficou parado além do prazo de N segundos, e a plataforma o encerrou. | Peça de novo. Se repetir, mande o motivo e o identificador da execução ao suporte. |
| `o claude falhou: saiu com código N sem result` | O `claude` saiu sozinho, com o código N, antes de dar a resposta final. | Peça de novo. Se repetir, mande o motivo e o identificador da execução ao suporte. |
| `o claude foi encerrado antes do result` | Algo encerrou a chamada antes de ela terminar, sem que o prazo vencesse. | Peça de novo. |

### Recusas ao executar um fluxo

| Título do aviso | Código | O que fazer |
| --- | --- | --- |
| Conecte o Jira antes de executar: cada agente lê a issue com o seu acesso. | `jira_not_connected` | Conecte o Jira. |
| A sua conexão com o Jira precisa ser refeita antes de executar. | `jira_reconnect_required` | Reconecte o Jira. |
| A chave deste pedido já foi usada com outro conteúdo. Recarregue a página e peça de novo. | `idempotency_conflict` | Recarregue a página. |
| A API recusou o pedido. Confira as opções dos passos. | `validation_error` | Confira as caixas de opção dos passos. |
| Este fluxo não existe mais nesta instalação. Recarregue a página. | `not_found` | Recarregue a página. |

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
| Proposta de correção: <situação> · Ver a proposta | O último pedido de proposta do achado já abriu a proposta. |
| Pedido de proposta de correção: <situação> · Ver a execução da proposta | O último pedido de proposta ainda prepara a proposta. |

## Fluxos

### Situação do passo

| Situação | Quer dizer |
| --- | --- |
| Ainda não começou | O passo espera os anteriores. |
| Em andamento | O agente do passo está rodando. |
| Aguardando decisão | O passo abriu uma proposta que espera uma pessoa. |
| Concluído | O passo terminou. |
| Falhou | O passo terminou com erro. |
| Proposta não aplicada | A proposta do passo foi rejeitada, venceu, ficou desatualizada ou falhou. |
| Pulado | A condição do passo não valeu. O **Motivo** diz qual. |
| Não rodou | O fluxo terminou antes do passo. |

### Colunas dos passos no catálogo

| Coluna | Valores |
| --- | --- |
| Roda quando | **Sempre**, ou a condição sobre um passo anterior, como `step.dor.overall in [pass]`. |
| Se não der certo | **Para o fluxo** ou **Segue para o próximo passo**. Vale quando o passo é pulado, falha ou não tem a proposta aplicada. |
| Contexto de | Os passos anteriores cujo artefato o agente do passo recebe. |
| Opções | As opções que o fluxo dá ao agente, ou **Padrão do agente**. |

## Geração de artefatos

### Tipos de diagrama

Infraestrutura na nuvem, Infraestrutura on-premises, C4 nível 1 (contexto), C4 nível 2 (contêineres), Fluxo numerado e Diagrama de sequência.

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

### Situação da proposta

| Situação no filtro | Na correção de campo | Na publicação no Confluence | Quer dizer |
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
| A proposta mudou desde que esta tela a mostrou. Revise as diferenças atualizadas antes de aprovar. | `payload_mismatch` |
| A proposta venceu e não pode mais ser aprovada. | `proposal_expired` |
| A sua conexão com o Jira não permite escrita. Reconecte o Jira para aprovar. | `jira_write_scope_missing` |
| A sua conexão com a Atlassian não permite publicar no Confluence. Reconecte o Jira para aprovar. | `confluence_scope_missing` |
| A proposta já foi decidida. Veja a situação atualizada. | `invalid_transition` |

## Regras

### Situação da versão

| Situação | Quer dizer | Decisões oferecidas |
| --- | --- | --- |
| Rascunho | A versão está sendo escrita. | Enviar para revisão, Descartar rascunho, Editar rascunho |
| Em revisão | A versão espera um responsável. | Aprovar, Pedir mudança |
| Aprovada | A versão vale a partir de **Válida desde**. | Aposentar, Criar nova versão |
| Aposentada | A versão saiu das avaliações. | Nenhuma |
| Descartada | O rascunho foi descartado. | Nenhuma |

### Quem decide

| Decisão | Quem vê o botão | O que a tela pede |
| --- | --- | --- |
| Enviar para revisão | Qualquer pessoa | Nada |
| Aprovar | Responsáveis pela regra. A plataforma recusa quem criou ou editou a versão. | Nada |
| Pedir mudança | Responsáveis pela regra | Uma nota |
| Aposentar | Responsáveis pela regra | Confirmação. Não tem volta. |
| Descartar rascunho | Responsáveis e quem criou a versão | Confirmação |
| Editar rascunho | Responsáveis e quem criou a versão | Nada |

### Campos da regra

Título, Texto, Severidade, Escopo, Campos lógicos, Agentes, Válida desde, Válida até, Fonte, Área responsável, Exemplo da especificação e Responsáveis. Para enviar à revisão, a regra precisa de severidade, escopo, campos lógicos, agentes, vigência, fonte e área responsável.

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
| Mudança pedida, voltou para rascunho | Um responsável pediu mudança. A nota vem ao lado. |
| Aprovada | Um responsável aprovou a versão. |
| Aposentada | A versão saiu das avaliações. Quando uma versão nova é aprovada, a nota diz qual a substituiu. |
| Descartada | O rascunho foi descartado. |

### Recusas ao escrever na regra

| Título do aviso | Código |
| --- | --- |
| A versão mudou de situação desde que esta tela a mostrou. Veja a situação atualizada. | `invalid_transition` |
| Falta conteúdo para enviar à revisão. Severidade, escopo, campos lógicos, agentes, vigência, fonte e área responsável são obrigatórios. | `incomplete_mandate` |
| Um campo lógico da regra não é lido por um dos agentes marcados: no de avaliação, ele precisa estar mapeado no Jira para os projetos do escopo; no gerador, precisa ser uma seção do artefato dele. | `unknown_field` |
| Um agente da regra não existe na plataforma. Edite o rascunho e marque só agentes da lista. | `unknown_agent` |
| Esta regra já tem uma versão aberta, em rascunho ou em revisão. Termine ou descarte essa versão antes. | `open_draft_exists` |
| Você criou ou editou esta versão. Outro responsável pela regra precisa aprovar. | `same_editor_cannot_approve` |
| A versão mudou desde que esta tela a mostrou. Leia o texto atualizado antes de aprovar. | `mandate_changed` |
| Só os responsáveis pela regra aprovam, pedem mudança, aposentam ou trocam os responsáveis. Editar e descartar o rascunho: responsáveis e quem criou a versão. | `not_owner` |

## Gabaritos

### Situação do gabarito

| Situação | Quer dizer |
| --- | --- |
| Rascunho | O gabarito está sendo montado e não roda. |
| Ativo | O gabarito roda. |
| Arquivado | O gabarito não roda nem recebe casos. |

### Situação do caso

| Situação | Quer dizer | Ações do responsável |
| --- | --- | --- |
| Proposto | O caso espera o aceite. Ele não entra na métrica. | Aceitar caso, Rejeitar caso |
| Aceito | O caso entra na execução do gabarito. | Aposentar caso |
| Aposentado | O caso saiu da execução do gabarito. | Nenhuma |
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

| Tipo | Efeito quando o responsável aceita |
| --- | --- |
| Rótulo errado | Com veredito proposto, cria um rótulo de quem resolve com esse veredito. |
| Snapshot insuficiente | Devolve o caso para proposto. |
| Regra ambígua | Só registra a crítica. |
| Caso irrelevante | Aposenta o caso. |
| Meta errada | Só registra a crítica. |
| Outro | Só registra a crítica. |

O alvo da crítica é o **Gabarito**, um **Caso**, um **Rótulo** ou uma **Regra**. A crítica fica **Aberta** até o responsável resolver. Depois, fica **Aceita** ou **Rejeitada**, com a nota.

### Resultado de cada par de caso e regra na execução do gabarito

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

| Situação | Quer dizer |
| --- | --- |
| Não conectado | Você ainda não conectou, ou desconectou. |
| Conectado | A conexão vale. **Escrita no Jira** e **Publicar no Confluence** dizem o que ela permite. |
| Precisa reconectar | O Jira recusou renovar o seu acesso. Reconecte. |

As mensagens da volta da Atlassian estão em [Conectar o Jira](guias/conectar-o-jira.md#se-a-conexão-não-for-concluída).

## Construtor

### Situação do pedido

| Situação | Quer dizer |
| --- | --- |
| Rascunho | Revise a recomendação, a validação e as diferenças. Nada sai da plataforma antes da aprovação. |
| Aprovado | O worker vai criar a branch e abrir o PR ou a issue. |
| Abrindo no GitHub | O worker está criando a branch e abrindo o PR ou a issue. |
| Aberto no GitHub | O PR ou a issue está aberto. A revisão e o merge são de uma pessoa, no GitHub. |
| Base mudou | O branch base andou antes de a branch existir. Nada foi escrito. Mande uma mensagem para refazer o rascunho. |
| Falhou | O PR ou a issue não foi aberto. O motivo vem abaixo. |

### Recomendação

Criar um fluxo, Alterar um fluxo, Criar um agente, Alterar um agente, Falta uma habilidade: abrir solicitação de implementação, e O Construtor precisa de mais detalhes.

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
| Tire o segredo da mensagem: o Construtor não guarda nem envia token, chave ou senha. | `secret_in_message` |
| O rascunho mudou desde que a página carregou. Recarregue e confira de novo antes de aprovar. | `diff_mismatch` |
| Este rascunho não pode ser aprovado. | `not_approvable` |
| O pedido já não aceita esta ação. Recarregue a página. | `invalid_transition` |
| Outra mensagem entrou na conversa. Recarregue a página. | `conversation_changed` |
| O Construtor está indisponível neste ambiente. | `builder_unavailable` |

## Catálogo

| Efeito da habilidade | Quer dizer |
| --- | --- |
| Leitura | A habilidade só lê. |
| Proposta | A habilidade abre uma proposta. |
| Escrita | A habilidade escreve no Jira ou no Confluence, depois da aprovação. |

## Prazos e limites

Os valores são os da configuração atual da instalação, em `config/platform.toml`.

| O quê | Valor |
| --- | --- |
| Validade de uma proposta | 24 horas |
| Validade de um pedido de conexão com o Jira | 10 minutos |
| Conteúdo das execuções e das propostas | 90 dias depois do fim |
| Orçamento diário do Arquiteto de Soluções | US$ 20, provisório |
| Orçamento diário de cada um dos outros agentes | US$ 10, provisório |
| Orçamento diário do Construtor | US$ 5, provisório |
| Hora em que o orçamento zera | 0h UTC |
| Casos por gabarito | 200 |
