# Perguntas frequentes

Respostas sobre por que a plataforma funciona como funciona. Para os passos de cada tarefa, use os [guias](README.md#guias-por-tarefa).

## Por que a plataforma não escreve direto no Jira?

Porque o texto vem de um modelo de linguagem, e um modelo erra. Uma escrita errada no Jira muda o trabalho de um time inteiro. O agente só propõe, e uma pessoa decide vendo as diferenças. A aprovação vale para o conteúdo exato que a tela mostrou: se a proposta muda depois, a aprovação não serve para ela.

A mesma regra vale para o Confluence. Nenhuma página é publicada sem aprovação.

## Por que a proposta ficou Desatualizada se ninguém a rejeitou?

Porque alguém mudou o campo no Jira, ou a página no Confluence, depois que a proposta abriu. A plataforma escreve só se o valor ainda estiver como estava na proposta. Escrever por cima apagaria a edição da outra pessoa sem que ela soubesse. Peça uma proposta nova: ela parte do valor de agora.

## Posso aprovar a proposta que eu mesmo pedi?

Pode. A escrita sai com o acesso de quem aprova. Se outra pessoa aprova, a escrita sai com o acesso dela, e o Jira registra a mudança no nome dela.

## Por que não consigo aprovar uma regra que eu editei?

Porque toda versão de regra passa por duas pessoas. Quem escreveu tende a ler o que quis dizer, não o que escreveu. Outro responsável pela regra revisa e aprova. Se a regra só tem você como responsável, acrescente outro responsável antes de enviar para revisão.

## Por que a minha regra aprovada não aparece nas avaliações?

Confira, nesta ordem:

1. A versão está **Aprovada**, e a coluna **Em vigor** da lista de regras mostra essa versão.
2. A data de **Válida desde** já chegou, e **Válida até** ainda não passou.
3. O agente da avaliação está marcado em **Agentes**.
4. O projeto e o tipo da issue estão no **Escopo**, ou o escopo está vazio.

Os agentes leem as regras a cada execução. Uma aprovação vale na execução seguinte, sem reiniciar nada.

## Por que o veredito geral é Não atende se quase todas as regras foram atendidas?

Porque basta uma regra obrigatória não atendida. Uma issue que quebra uma regra obrigatória não está pronta, mesmo que cumpra as outras. As regras de **Orientação** aparecem nos achados, mas não mudam o veredito geral.

## Quem vê as minhas execuções?

Só você. Cada execução lê a issue com a sua permissão na Atlassian, e o que ela leu pode ter campos que outra pessoa não vê. Uma proposta abre para quem tem o link e lê a issue e as páginas dela.

A exceção é a discordância. Quando você discorda de um achado, a cópia da issue vira um caso no gabarito, e todos os arquitetos passam a vê-la. A tela avisa antes de você enviar.

## Por que discordar de um achado cria um caso no gabarito?

Porque a discordância é a melhor amostra de onde o agente erra. O caso entra como proposto, e um responsável pelo gabarito decide se ele mede algo útil. Aceito, o caso entra em toda execução seguinte do gabarito. Assim, um erro que você achou hoje vira um teste que pega o mesmo erro numa versão futura do agente.

## Por que um caso disputado fica fora da métrica?

Porque, sem acordo entre as pessoas, não há veredito esperado para comparar. Contar o caso faria a métrica premiar ou punir o agente por um palpite. O relatório lista o caso em **Pendências de curadoria** para alguém resolver a disputa.

## Por que o passo do fluxo foi pulado?

Porque a condição dele não valeu. No **Issue completa**, o passo arquitetura só roda quando a Definition of Ready dá **Atende**. Avaliar a arquitetura de uma issue que ainda não está pronta gasta o orçamento e gera ruído. O **Motivo** do passo diz qual condição faltou.

## Por que o catálogo não deixa editar um agente?

Porque agentes e fluxos são definição do produto, revisada como código. Uma mudança feita direto na web não teria revisão nem histórico. O [Construtor](guias/pedir-ao-construtor.md) escreve a mudança e abre o Pull Request, e uma pessoa revisa e faz o merge no GitHub.

## O Construtor pode fazer merge sozinho?

Não. A plataforma abre o PR e para. A revisão e o merge são de uma pessoa, no GitHub.

## Por que a execução antiga não mostra mais os achados?

Porque a retenção apaga a cópia da issue, os achados e a linha do tempo 90 dias depois do fim da execução. A cópia da issue pode ter informação sensível, e guardá-la para sempre aumenta o risco sem trazer valor. A situação, o modelo e o uso de tokens ficam. Rode o agente de novo para ter os achados de hoje.

## Por que um pedido foi recusado com Orçamento diário esgotado se pouca coisa rodou hoje?

Porque o orçamento conta também o que está pendente. Cada execução na fila, em andamento ou esperando decisão reserva uma parte do teto do agente. Uma execução de gabarito reserva uma parte por caso aceito. A reserva evita que muitos pedidos ao mesmo tempo passem juntos do teto. O orçamento zera à 0h UTC.

## Por que a avaliação usa a versão da regra que estava em vigor, e não a de agora?

Porque o achado diz respeito ao texto que o agente leu. O cartão do achado mostra a versão usada, como **Regra ARQ-021 v2**. Se a regra mudou depois, o cartão diz **em vigor agora** com a versão nova. Rode a avaliação de novo para usar a versão nova.
