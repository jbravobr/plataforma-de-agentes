# Curar gabaritos e executar o gabarito

Um gabarito é um conjunto de casos com o veredito esperado para cada regra. O código chama o gabarito de `suite`. A execução do gabarito roda o agente sobre os casos aceitos e compara o que ele disse com o esperado. O código chama essa execução de `eval`. O resultado diz se o agente passa nas metas do gabarito.

Os papéis são dois:

- Qualquer arquiteto propõe casos, rotula casos, abre críticas e executa um gabarito ativo.
- Os responsáveis pelo gabarito configuram o gabarito, aceitam, rejeitam e aposentam casos e resolvem críticas.

Nas imagens, `arquitetura` é responsável pelo gabarito de exemplo "Arquiteto de Soluções (smoke)", e `ana` é outra arquiteta. Os casos `sa-01` a `sa-16` vêm da semente de exemplo.

## Ver o que espera por você

Se você é responsável por um gabarito, a página **Início** mostra duas seções:

- **Críticas abertas nos meus gabaritos**.
- **Casos propostos aguardando meu aceite**.

![Seções Críticas abertas nos meus gabaritos, com uma crítica Rótulo errado em Arquiteto de Soluções (smoke) aberta por ana, e Casos propostos aguardando meu aceite, com o caso da PSR-701 em Arquiteto de Soluções (smoke) proposto por ana.](../imagens/gabaritos-01-painel-do-owner.png)

Clique num item para abri-lo.

## Abrir um gabarito

1. Clique em **Gabaritos** no menu.
2. Clique no nome do gabarito.

![Página Gabaritos com o botão Novo gabarito e a tabela com o gabarito Arquiteto de Soluções (smoke), Ativo, agente Arquiteto de Soluções, regras ARQ-014 e ARQ-021 e Responsáveis arquitetura.](../imagens/gabaritos-02-lista.png)

A lista **Gabaritos** tem as colunas **Gabarito**, **Situação**, **Agente**, **Regras** e **Responsáveis**. A coluna **Responsáveis** lista quem cuida do gabarito, e o texto **você é responsável** aparece sob o nome do gabarito que você cuida.

A página do gabarito mostra os **Responsáveis**, as regras cobertas, as metas do gate e a contagem de casos por situação. As abas são **Casos**, **Críticas**, **Execuções do gabarito** e **Concordância**.

![Página do gabarito Arquiteto de Soluções (smoke) com o botão Editar configuração, os dados Responsáveis, Regras, Metas do gate e Casos, as abas e os filtros Situação e Tag da aba Casos.](../imagens/gabaritos-03-gabarito.png)

## Aceitar um caso proposto

Faça isto como responsável. O caso proposto só entra na execução do gabarito depois do aceite.

1. Abra o caso pela página **Início** ou pela aba **Casos**.
2. Leia o **Snapshot da issue**: a cópia dos campos que o agente leu.
3. Leia **Rótulos e consenso por regra**. Cada regra mostra o consenso e o rótulo de cada pessoa.

   ![Caso proposto da PSR-701 com os botões Aceitar caso e Rejeitar caso destacados, a Origem Discordância em uma execução, o Snapshot da issue com Critérios de aceite, Descrição e Resumo, e os rótulos: ARQ-014 com Acordo Atende pelo rótulo de ana, e ARQ-021 Sem rótulo.](../imagens/gabaritos-04-caso-proposto.png)

4. Rotule cada regra que falta. Na seção **Rotular**, escolha a **Regra**, marque o **Veredito esperado**, escreva a **Justificativa** e clique em **Gravar rótulo**.

   ![Formulário Rotular com a Regra ARQ-014, o Veredito esperado Atende marcado, a Justificativa preenchida e o botão Gravar rótulo.](../imagens/gabaritos-05-rotular.png)

5. Clique em **Aceitar caso**.

A situação do caso passa a **Aceito**.

![Caso com a situação Aceito destacada e os rótulos de arquitetura e de ana para ARQ-014 e de arquitetura para ARQ-021.](../imagens/gabaritos-06-caso-aceito.png)

Rotular de novo substitui o seu rótulo anterior. Os rótulos das outras pessoas ficam.

Se o caso não serve, clique em **Rejeitar caso**. Um caso aceito que deixou de servir é aposentado com **Aposentar caso**.

## Resolver uma disputa

Quando duas pessoas dão vereditos diferentes para a mesma regra, o consenso fica em **Disputa**. O caso disputado fica fora da métrica até a disputa acabar.

![Rótulos e consenso por regra: ARQ-014 com Acordo Atende e dois rótulos; ARQ-021 com o selo Disputa destacado, arquitetura Atende e ana Não atende.](../imagens/gabaritos-07-disputa.png)

Para acabar com a disputa, as pessoas conversam, e uma delas rotula de novo com o veredito combinado.

O consenso **Rotular de novo** aparece quando os rótulos são de uma versão antiga da regra. Rotule de novo com a versão em vigor.

## Propor um caso à mão

1. Na aba **Casos**, abra **Propor um caso à mão**.
2. Preencha **Issue**, **Tipo da issue** e os campos que o agente lê: **Resumo**, **Descrição** e **Critérios de aceite**.
3. Em **Tags**, digite as tags separadas por vírgula, se quiser.
4. Clique em **Propor caso**.

O caso nasce proposto. A [discordância de um achado](avaliar-uma-issue-e-dar-feedback.md#discordar-de-um-achado) também cria um caso proposto.

## Abrir uma crítica

Critique quando um caso, um rótulo, uma regra ou o próprio gabarito está errado.

1. Abra o lugar da crítica:
   - Para criticar um caso ou um rótulo, abra o caso e clique em **Criticar este caso ou um rótulo**.
   - Para criticar o gabarito ou uma regra, abra a aba **Críticas** e clique em **Criticar o gabarito ou uma regra**.
2. Em **Alvo**, escolha o que você critica.
3. Em **Tipo**, escolha o tipo. A dica abaixo do campo diz o que acontece se o responsável aceitar.
4. No tipo **Rótulo errado**, marque o **Veredito proposto**, se tiver um.
5. Escreva a **Crítica** e clique em **Abrir crítica**.

![Formulário Abrir crítica com o Alvo Rótulo de seed para ARQ-021 (Não atende), o Tipo Rótulo errado com a dica do efeito, o Veredito proposto Inconclusivo e o texto da crítica.](../imagens/gabaritos-08-abrir-critica.png)

## Resolver uma crítica

Faça isto como responsável.

1. Abra a crítica pela página **Início** ou pela aba **Críticas**.
2. Leia o alvo, o veredito proposto e a crítica.
3. Em **Decisão**, marque **Aceitar** ou **Rejeitar**. O texto acima diz o efeito de aceitar.
4. Escreva a **Nota**. Ela é obrigatória.
5. Clique em **Resolver crítica**.

![Crítica Rótulo errado no gabarito Arquiteto de Soluções (smoke): Alvo rótulo do caso sa-03, Aberta por ana, Veredito proposto Inconclusivo, o texto da crítica e o formulário Resolver com Rejeitar marcado e a Nota preenchida.](../imagens/gabaritos-09-resolver-critica.png)

O efeito de aceitar depende do tipo. A [referência](../referencia.md#tipos-de-crítica) lista cada um.

## Executar o gabarito

1. Abra a aba **Execuções do gabarito**.
2. Clique em **Executar o gabarito**. O botão só aparece em gabarito **Ativo**.
3. Espere o relatório. A página da execução do gabarito se atualiza sozinha.

![Aba Execuções do gabarito com o botão Executar o gabarito e a tabela com a execução: Pedida em, Situação Concluída, Gate Passou e 17 casos pontuados.](../imagens/gabaritos-13-execucoes-do-gabarito.png)

## Ler o relatório

O relatório começa pelo **Gate**: **Passou** quando todas as metas são cumpridas. A tabela compara cada meta com o resultado.

![Topo do relatório: Execução de gabarito, Situação Concluída, Gate Passou e a tabela com Máx. de reprovação indevida 6,1% para limite de 25%, Máx. de aprovação indevida, Máx. de inconclusivos, Máx. de evidência inválida e Mín. de casos pontuados 17 para mínimo de 10, todos ok.](../imagens/gabaritos-11-gate.png)

Abaixo do gate, o relatório tem quatro seções:

- **Resultado por regra**: quantos pares de caso e regra deram cada resultado, como **Correto**, **Reprovou indevidamente** e **Aprovou indevidamente**.
- **Regressões**: os casos que acertavam na execução anterior e passaram a errar.
- **Pendências de curadoria**: os casos disputados ou sem rótulo, que ficaram fora da métrica.
- **Erros por caso**: cada caso que o agente errou, com o esperado, o que o agente disse e o resultado.

![Seções Regressões, com Nenhum caso que acertava na execução anterior passou a errar; Pendências de curadoria, com o caso disputado na regra ARQ-021; e Erros por caso, com quatro erros entre Reprovou indevidamente e Aprovou indevidamente.](../imagens/gabaritos-12-pendencias-e-erros.png)

Clique no caso para abrir e conferir os rótulos. Se o rótulo estiver errado, abra uma crítica. Se o agente estiver errado, o caso cumpriu o papel dele.

O relatório inteiro fica assim:

![Relatório completo da execução do gabarito, do gate aos erros por caso.](../imagens/gabaritos-10-relatorio.png)

Na imagem, o agente é o avaliador de exemplo. Os números não medem a qualidade do agente com o modelo.

## Ver a concordância entre arquitetos

A aba **Concordância** mostra, por regra, quantos casos aceitos têm rótulos de duas ou mais pessoas, a taxa de concordância e os casos disputados.

![Aba Concordância entre arquitetos: ARQ-014 com 1 caso com 2+ autores e 100%, e ARQ-021 com 1 caso, 0% e o caso disputado.](../imagens/gabaritos-14-concordancia.png)

Uma taxa baixa diz que a regra está ambígua ou que os rótulos precisam de conversa.

## Criar um gabarito

1. Na página **Gabaritos**, clique em **Novo gabarito**.
2. Preencha **Identificador**, em letras minúsculas, números, `-` e `_`. O id não muda depois.
3. Em **Agente**, escolha o agente que o gabarito mede.
4. Preencha **Nome** e **Descrição**.
5. Em **Responsáveis**, mantenha o seu usuário e acrescente os outros, separados por vírgula.
6. Em **Regras cobertas**, marque as regras. A lista mostra as regras em vigor do agente escolhido.
7. Ajuste as **Metas do gate**. As taxas são frações de 0 a 1.
8. Clique em **Criar gabarito**.

![Formulário Novo gabarito com Identificador definition_of_ready-time-a, Agente Definition of Ready, Nome, Descrição, Responsáveis arquitetura, as regras DOR-001 a DOR-004 marcadas e as Metas do gate 0,1, 0,1, 0,2, 0 e 10.](../imagens/gabaritos-15-novo.png)

O gabarito nasce como **Rascunho** e não roda.

![Gabarito Definition of Ready do time A com a situação Rascunho, o botão Editar configuração destacado e a aba Execuções do gabarito com o aviso Só gabarito ativo roda. Este está rascunho.](../imagens/gabaritos-16-rascunho-nao-roda.png)

Para ativar:

1. Clique em **Editar configuração**.
2. Em **Situação**, escolha **Ativo**.
3. Clique em **Salvar configuração**.

Um gabarito guarda até 200 casos propostos ou aceitos.
