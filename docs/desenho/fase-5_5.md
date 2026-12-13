# Desenho — Fase 5.5: agentes geradores (diagramas, ADR, plano de DR)

Este desenho usa os nomes que a interface mostra. O código chama a regra de `Mandate`, a execução de `run`, o gabarito de `suite`, o fluxo de `workflow` e o responsável de `owner`. A tabela completa está em [Nomes no código](../manual/referencia.md#nomes-no-código).

Objetivo: além de avaliar, a plataforma GERA artefatos de arquitetura a partir de uma issue e das páginas do Confluence ligadas a ela: diagramas (infra cloud, infra on-prem, C4 nível 1 e 2, fluxo numerado, sequência), ADR e plano de desastre e recuperação (DR). Uma pessoa revisa e aprova; a plataforma publica no Confluence e comenta o link na issue do Jira. Pedido do usuário em 2026-11-27, antes da fase 6.

Decisões do usuário: destino Confluence + link no Jira; diagramas em Mermaid E draw.io; entrada = issue + páginas do Confluence ligadas.

Base: fase 5 (`fase-5/segundo-agente`, commit `fe6996e`): agentes por TOML, registry, factory com `FLOWS`, regras por agente, propostas com aprovação presa ao código do conteúdo e escrita reconciliada.

## Decisões fixas

- Novo template de fluxo `flow = "generation"` (o `Literal` ganha um valor; a tabela `FLOWS` ganha uma entrada). Grafo:
  ```
  load_context -> draft -> check_artifact -> review_rules -> open_proposal -> await_approval -> publish -> END
  ```
  - `load_context`: issue (como hoje) + páginas do Confluence ligadas: remote links da issue (`/rest/api/3/issue/{key}/remotelink` com aplicação Confluence) e URLs `.../wiki/...` no texto. Lidas com o acesso de quem pediu; página que a pessoa não lê é ignorada e registrada. Conteúdo convertido para texto (storage format → texto), com limite de tamanho por página e total (config), registrado na execução o que entrou e o que foi cortado.
  - `draft`: o gerador do agente (LLM, ou fake determinístico no modo local) produz o artefato ESTRUTURADO do tipo do agente (abaixo), validado por Pydantic com uma tentativa de reparo, como o avaliador.
  - `check_artifact`: validação determinística (estrutura, referências, numeração, campos obrigatórios). Falha → execução `failed` `domain_rule` com o motivo, sem proposta.
  - `review_rules`: o artefato renderizado em texto é avaliado contra as regras ligadas ao agente (mesmo avaliador e mesmas regras de evidência da fase 1, com campos lógicos = seções do artefato). Os achados vão junto na proposta: quem aprova vê o que as regras acharam. Achado `fail` não bloqueia; aparece em destaque.
  - `open_proposal`/`await_approval`: a entidade `Proposal` ganha `kind: Literal["field_update","page_publish"]`. Mesmo ciclo de vida, mesma aprovação presa a `payload_hash`, mesma expiração, mesma varredura.
  - `publish`: escrita com reconciliação, com o token de quem aprovou (abaixo).
- Artefatos estruturados (fonte de verdade; os formatos de saída são derivados por código, nunca escritos pelo modelo):
  - `DiagramModel`: `kind: Literal["infra_cloud","infra_onprem","c4_context","c4_container","workflow","sequence"]`, nós (id, rótulo, tipo, tecnologia, provedor/ícone para infra), grupos/fronteiras aninhados (região, VPC, sub-rede, datacenter, rack, fronteira de sistema C4), arestas (origem, destino, rótulo, protocolo, número de passo), e para sequência: participantes e mensagens ordenadas (síncrona, assíncrona, retorno), com blocos `alt`/`loop` opcionais. Regras de validação: ids únicos, toda aresta aponta para nó existente, fluxo com passos numerados 1..n sem buraco, C4 nível 1 só pessoas e sistemas, nível 2 contêineres dentro de UMA fronteira de sistema.
  - Renderizadores puros: `to_mermaid(model) -> str` (flowchart, `C4Context`/`C4Container`, `sequenceDiagram`, `architecture-beta` ou flowchart com subgraphs para infra) e `to_drawio(model) -> str` (XML `mxfile` com layout determinístico em camadas, estilos C4 e de ícones de nuvem do draw.io). Testes: XML bem formado e reabrível, todo nó e aresta do modelo aparece nos dois formatos, mesma entrada → mesma saída byte a byte.
  - SVG para a página: renderizar o Mermaid com `@mermaid-js/mermaid-cli` (Chromium headless, que a máquina já tem para o Playwright). Protótipo primeiro; se não for viável no worker, a página leva o código Mermaid em bloco de código e os anexos, sem imagem. Registrar o resultado.
  - `AdrDocument`: formato MADR: título, status (proposto), data, contexto e problema, direcionadores da decisão, opções consideradas (≥ 2, cada uma com prós e contras), decisão e justificativa, consequências (positivas e negativas), links (issue, páginas de origem). Pode incluir um `DiagramModel`.
  - `DrPlan`: escopo e serviços cobertos; por serviço: criticidade (tier), RTO, RPO, dependências, estratégia (backup/restore, pilot light, warm standby, multi-site ativo), onde ficam os backups e a retenção; cenários de desastre cobertos; runbook de failover e de failback com passos numerados, responsável e critério de sucesso por passo; papéis e comunicação; plano de teste (tipo e frequência); riscos e lacunas. Inclui um `DiagramModel` de infra de DR. Validação: todo serviço tem RTO e RPO; RPO ≤ intervalo de backup é conferido quando ambos existem; passos numerados sem buraco e com responsável.
- Três agentes novos em `agents/` (TOML, `flow = "generation"`, `proposals = true`), cada um com regras de exemplo (`example: true`) e gabarito próprio:
  - `architecture_diagrams`: entrada extra `diagram_kinds` (um ou mais dos seis tipos); gera um `DiagramModel` por tipo pedido.
  - `adr_writer`: gera `AdrDocument`.
  - `dr_planner`: gera `DrPlan`.
  - O esquema de entrada do TOML ganha `input = "issue_with_options"` quando o agente aceita opções (ex.: `diagram_kinds`); fechado em `Literal`.
- Confluence:
  - Mesmo app OAuth 3LO da Atlassian, escopos de Confluence somados aos do Jira (leitura de página, escrita de página, anexo, propriedade de conteúdo; confirmar os nomes na documentação oficial e preferir escopos granulares). A conexão grava os escopos; `can_publish` em `GET /jira/connection` (ou rota irmã) como `can_write` da fase 3. Conexão antiga sem os escopos → reconectar.
  - Destino configurado em `config/platform.toml` por agente: `space_key` e página-pai (`parent_title` ou id). Título determinístico: `[<ISSUE>] <tipo> — <título>` (ex.: `[PSR-2] ADR — Migrar banco de pedidos`).
  - Publicação com reconciliação (Confluence tem versão de página; é a "base"):
    1. Procura a página pela propriedade de conteúdo `plataforma.artifact` (= id lógico do artefato: agente + issue + tipo), não pelo título.
    2. Não existe → cria a página (corpo em storage format), grava a propriedade, sobe anexos (`.mmd`, `.drawio`, `.svg`).
    3. Existe e `version.number` == base gravada na proposta → atualiza com versão +1 e troca os anexos.
    4. Existe e a versão mudou desde a proposta → `stale`, sem escrever.
    5. Retomada depois de worker morto: se a página já tem o `payload_hash` desta proposta numa propriedade `plataforma.payload_hash` → `applied` sem nova escrita.
    6. Depois da página: comentário na issue do Jira com o link, com marcador `plataforma:<artifact_id>`; se já existe comentário com o marcador, edita em vez de criar.
  - Modo local (`JIRA_ACCESS=snapshot`): um `ConfluenceLocal` grava as páginas como arquivos em `var/confluence-local/` com versão, para demo e testes, como o overlay do Jira.
- Diferenças na aprovação: para `page_publish`, a tela mostra a página atual (se existe) e a nova em texto, os diagramas renderizados lado a lado (Mermaid no navegador) e as diferenças do código Mermaid; os achados das regras ficam acima dos botões.
- Gabarito de agente gerador: casos = (snapshot da issue, páginas de contexto em texto, opções) + rótulos por regra sobre o artefato que o agente gerar. Com o fake, prova o encanamento; a qualidade real é medida com o modelo na 1B. As validações determinísticas de `check_artifact` têm testes próprios, independentes do gabarito.

## Unidades e ordem

- G1 (backend, núcleo): flow `generation` no registry/factory; `Proposal.kind = page_publish` (migração); cliente Confluence (leitura de página por id/URL, storage → texto, criação/atualização com versão, propriedades, anexos) e `ConfluenceLocal`; carregador de contexto (remote links + URLs); publicação com reconciliação + comentário no Jira; escopos e `can_publish`; gerador fake genérico. Testes com `httpx.MockTransport`. Paralela com G2.
- G2 (backend, puro): `DiagramModel` + validação + `to_mermaid` + `to_drawio` + protótipo de SVG via mermaid-cli. Sem banco, sem rede. Paralela com G1.
- G3 (depois de G1+G2): os três agentes (TOML, `AdrDocument`, `DrPlan`, prompts dos geradores LLM, fakes, regras de exemplo, sementes dos gabaritos, ponta a ponta em modo local).
- G4 (web, depois de G3): pedir geração (agente, issue, tipos de diagrama), ver o artefato (Mermaid renderizado com a lib `mermaid`, download `.drawio`/`.mmd`/`.svg`), tela de aprovação de publicação com diferenças e achados; demo.
- G5 (depende do usuário): prova no Confluence real do site de teste.

## Critérios de sucesso (gate)

- Todos os gates atuais verdes (pytest, ruff, agents check, web).
- Testes que provam: cada validação de `DiagramModel`, `AdrDocument` e `DrPlan` recusa o caso inválido; Mermaid e draw.io contêm todos os elementos do modelo e são determinísticos; draw.io XML válido; nenhum artefato chega ao Confluence sem aprovação; payload alterado depois da aprovação não publica; página alterada no Confluence depois da proposta → `stale`; worker morto depois de publicar não publica de novo nem duplica o comentário no Jira; a publicação usa o token de quem aprovou; página ligada que a pessoa não lê não entra no contexto.
- Demo local no navegador: gerar os seis tipos de diagrama para uma issue, ver Mermaid renderizado e baixar o `.drawio`; gerar um ADR e um plano de DR; aprovar e ver a página publicada (local) e o comentário na issue.
- G5: o mesmo fluxo publica no Confluence do site de teste.
