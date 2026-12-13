// Vocabulário da interface (seção 27 da especificação): "execução" em vez de run, "regra"
// para Mandate. Cada tabela cobre o enum inteiro do contrato; um valor novo no openapi.json
// quebra o typecheck aqui.
import type {
  CaseStatus,
  Flow,
  CritiqueKind,
  CritiqueStatus,
  CritiqueTarget,
  InconclusiveReason,
  JiraCallbackError,
  JobKind,
  JiraStatus,
  MandateAction,
  MandateStatus,
  OnFail,
  Outcome,
  ProposalErrorCode,
  ProposalKind,
  ProposalStatus,
  ProvenanceKind,
  RunErrorCode,
  RunEventKind,
  RunStatus,
  Severity,
  SkillEffect,
  StepStatus,
  SuiteStatus,
  Verdict,
} from "../api/types";

export type Tone = "neutral" | "info" | "ok" | "warn" | "bad";
type Term = { label: string; tone: Tone };

export const VERDICT: Record<Verdict, Term> = {
  pass: { label: "Atende", tone: "ok" },
  fail: { label: "Não atende", tone: "bad" },
  inconclusive: { label: "Inconclusivo", tone: "warn" },
};
export const VERDICTS = Object.keys(VERDICT) as Verdict[];

const VERDICT_COUNT: Record<Verdict, [string, string]> = {
  pass: ["atende", "atendem"],
  fail: ["não atende", "não atendem"],
  inconclusive: ["inconclusivo", "inconclusivos"],
};

/** "3 atendem, 1 inconclusivo": a contagem dos achados por veredito, na ordem de VERDICTS. */
export function verdictCounts(statuses: Verdict[]): string {
  return VERDICTS.flatMap((verdict) => {
    const count = statuses.filter((status) => status === verdict).length;
    return count ? [`${count} ${VERDICT_COUNT[verdict][count === 1 ? 0 : 1]}`] : [];
  }).join(", ");
}

/** O que a execução faz. */
export const JOB_KIND: Record<JobKind, string> = {
  agent_run: "Avaliação",
  proposal: "Proposta de correção",
  suite_eval: "Teste de gabarito",
  generation: "Geração de artefato",
  workflow: "Fluxo de agentes",
  builder: "PR ou issue do Construtor",
};

/** O que a retenção apagou de cada tipo de execução e o que ficou no registro. */
export const RUN_PURGED: Record<JobKind, string> = {
  agent_run: "Saíram a cópia da issue lida do Jira, os achados e a linha do tempo. Ficam a situação, o modelo e o uso de tokens.",
  proposal: "Saiu a linha do tempo. Ficam a situação, o link da proposta, o modelo e o uso de tokens.",
  suite_eval: "Saiu a linha do tempo. Ficam a situação e o relatório do gabarito.",
  generation:
    "Saiu a linha do tempo, com o contexto lido do Confluence. Ficam a situação, o link da proposta, o modelo e o uso de tokens.",
  workflow: "Saiu a linha do tempo. Ficam a situação e os passos, cada um com a própria execução.",
  builder: "Saiu a linha do tempo. Ficam a situação e o pedido ao Construtor.",
};

/** Em que pé está algo que a tela acompanha: `active` muda sozinho (a tela consulta de novo),
 * `waiting` só muda quando uma pessoa decide, `final` não muda mais. */
export type Phase = "active" | "waiting" | "final";

export const RUN_STATUS: Record<RunStatus, Term & { phase: Phase }> = {
  queued: { label: "Na fila", tone: "neutral", phase: "active" },
  running: { label: "Em andamento", tone: "info", phase: "active" },
  waiting: { label: "Aguardando decisão", tone: "warn", phase: "waiting" },
  succeeded: { label: "Concluída", tone: "ok", phase: "final" },
  failed: { label: "Falhou", tone: "bad", phase: "final" },
  cancelled: { label: "Cancelada", tone: "neutral", phase: "final" },
};
export const RUN_STATUSES = Object.keys(RUN_STATUS) as RunStatus[];

export const RUN_EVENT: Record<RunEventKind, string> = {
  queued: "Entrou na fila",
  started: "Começou",
  node_finished: "Etapa concluída",
  waiting: "Aguardando decisão sobre a proposta",
  succeeded: "Concluída",
  failed: "Falhou",
  requeued: "Voltou para a fila",
  cancelled: "Cancelada",
};

/** O `node_finished` do passo de workflow que a condição pulou: o nó terminou, o passo não rodou. */
export const SKIPPED_STEP_EVENT = "Passo pulado";

export const NODE: Record<string, string> = {
  load_issue: "Leitura da issue",
  select_mandates: "Seleção das regras",
  evaluate: "Avaliação",
  validate: "Validação da evidência",
  load_base: "Leitura do valor atual do campo",
  draft: "Rascunho da proposta",
  check_draft: "Conferência da proposta",
  open_proposal: "Abertura da proposta",
  await_approval: "Espera pela decisão",
  write: "Escrita no Jira",
  load_context: "Leitura da issue e das páginas do Confluence",
  check_artifact: "Conferência do artefato",
  review_rules: "Revisão pelas regras",
  publish: "Publicação no Confluence",
};

/** O efeito de uma Skill fora da plataforma. */
export const SKILL_EFFECT: Record<SkillEffect, Term> = {
  read: { label: "Leitura", tone: "neutral" },
  propose: { label: "Proposta", tone: "info" },
  write: { label: "Escrita", tone: "warn" },
};

/** Como um passo do workflow está no run: `pending` ainda não começou; `not_run` não vai mais
 * rodar porque o workflow terminou antes dele. */
export const STEP_STATUS: Record<StepStatus, Term> = {
  pending: { label: "Ainda não começou", tone: "neutral" },
  running: { label: "Em andamento", tone: "info" },
  waiting: { label: "Aguardando decisão", tone: "warn" },
  succeeded: { label: "Concluído", tone: "ok" },
  failed: { label: "Falhou", tone: "bad" },
  not_applied: { label: "Proposta não aplicada", tone: "warn" },
  skipped: { label: "Pulado", tone: "neutral" },
  not_run: { label: "Não rodou", tone: "neutral" },
};

/** O que o workflow faz quando o passo não roda pela condição, falha ou não tem a proposta
 * aplicada. */
export const ON_FAIL: Record<OnFail, string> = {
  stop: "Para o fluxo",
  continue: "Segue para o próximo passo",
};

/** Os tipos de diagrama do agente de diagramas, com os títulos que a página publicada usa. */
export const DIAGRAM_KIND: Record<string, string> = {
  infra_cloud: "Infraestrutura na nuvem",
  infra_onprem: "Infraestrutura on-premises",
  c4_context: "C4 nível 1 (contexto)",
  c4_container: "C4 nível 2 (contêineres)",
  workflow: "Fluxo numerado",
  sequence: "Diagrama de sequência",
};

/** Rótulo de cada seção dos artefatos gerados (ADR, diagramas e plano de DR), como os achados
 * das regras citam. Seção fora da tabela aparece com o nome do contrato. */
export const ARTIFACT_FIELD: Record<string, string> = {
  ...DIAGRAM_KIND,
  titulo: "Título",
  contexto: "Contexto",
  direcionadores: "Direcionadores",
  opcoes: "Opções",
  decisao: "Decisão",
  consequencias: "Consequências",
  diagrama: "Diagrama",
  links: "Links",
  escopo: "Escopo",
  servicos: "Serviços",
  cenarios: "Cenários",
  failover: "Failover",
  failback: "Failback",
  papeis: "Papéis",
  comunicacao: "Comunicação",
  testes: "Testes",
  riscos: "Riscos",
};

/** Como a linha do tempo mostra cada detalhe de um evento; `null` esconde o detail que a tela
 * já mostra de outro jeito. Detalhe fora da tabela aparece como `nome: valor`. */
export const EVENT_DETAIL: Record<string, ((value: unknown) => string) | null> = {
  attempt: (value) => `tentativa ${String(value)}`,
  duration_ms: (value) => `${String(value)} ms`,
  error: (value) => `erro: ${String(value)}`,
  code: (value) => `código ${String(value)}`,
  step: (value) => `passo ${String(value)}`,
  reason: (value) => `motivo: ${String(value)}`,
  job: null,
  parent_run_id: null,
};

export function eventDetails(detail: Record<string, unknown>): string[] {
  return Object.entries(detail).flatMap(([key, value]) => {
    const format = EVENT_DETAIL[key];
    if (format === null) return [];
    return [format ? format(value) : `${key}: ${String(value)}`];
  });
}

/** Rótulo de cada opção dos agentes geradores e dos valores dela. Opção ou valor fora da
 * tabela aparece com o nome do contrato. */
export const AGENT_OPTION: Record<string, { label: string; values: Record<string, string> }> = {
  diagram_kinds: { label: "Tipos de diagrama", values: DIAGRAM_KIND },
};

/** O que o formulário de execução diz sobre o que o agente faz. */
export const FLOW: Record<Flow, string> = {
  evaluation: "A avaliação só lê a issue; nada é escrito no Jira.",
  generation:
    "A geração lê a issue e as páginas do Confluence ligadas a ela. Nada é publicado sem a aprovação de uma pessoa.",
};

/** Por que uma página ligada à issue ficou fora do contexto da geração. */
export const SKIP_REASON: Record<string, string> = {
  unreadable: "você não lê a página no Confluence, ou ela não existe",
  unresolved: "o link não diz o id da página (link curto)",
  context_full: "o limite de texto do contexto acabou antes dela",
  foreign_site: "o link é de outro site do Confluence, não do site conectado",
};

export const RUN_ERROR: Record<RunErrorCode, string> = {
  worker_lost: "Execução interrompida várias vezes",
  issue_not_found: "Issue não encontrada",
  jira_not_connected: "Jira não conectado",
  jira_reconnect_required: "Reconexão com o Jira necessária",
  jira_error: "Erro do Jira",
  confluence_error: "Erro do Confluence",
  llm_error: "Erro do modelo de linguagem",
  llm_refusal: "O modelo recusou responder",
  invalid_llm_output: "Resposta do modelo inválida",
  config_error: "Configuração incompleta",
  domain_rule: "Regra do domínio",
  definition_changed: "A definição mudou depois do início",
  budget_exceeded: "O orçamento diário do agente acabou no meio da execução",
  internal_error: "Erro interno",
};

/** Códigos de erro que a pessoa resolve em outra tela. */
export const ERROR_ACTION: Partial<Record<string, { to: string; label: string }>> = {
  jira_not_connected: { to: "/jira", label: "Conectar o Jira" },
  jira_reconnect_required: { to: "/jira", label: "Reconectar o Jira" },
  jira_write_scope_missing: { to: "/jira", label: "Reconectar o Jira" },
  confluence_scope_missing: { to: "/jira", label: "Reconectar o Jira" },
};

/** Códigos que dizem a mesma coisa em qualquer tela: o título troca o da tela e a explicação
 * vem depois da mensagem da API. */
export const ERROR_TERM: Partial<Record<string, { title: string; explain?: string }>> = {
  budget_exceeded: {
    title: "Orçamento diário esgotado",
    explain: "O teto de gasto vale por dia em UTC e zera à 0h UTC. O que já está na fila continua.",
  },
  payload_expired: { title: "Conteúdo expirado pela retenção" },
};

/** Por que a API recusou o pedido de execução, no título do aviso. */
export const RUN_REFUSED: Partial<Record<string, string>> = {
  jira_not_connected: "Conecte o Jira antes de executar: cada agente lê a issue com o seu acesso.",
  jira_reconnect_required: "A sua conexão com o Jira precisa ser refeita antes de executar.",
  idempotency_conflict:
    "A chave deste pedido já foi usada com outro conteúdo. Recarregue a página e peça de novo.",
  validation_error: "A API recusou o pedido. Confira as opções dos passos.",
  not_found: "Este fluxo não existe mais nesta instalação. Recarregue a página.",
};

/** Status da proposta: tom e fase valem para os dois tipos. `pending` espera uma pessoa; depois
 * da aprovação o worker escreve sozinho (`active`) até um status final. O rótulo daqui é o do
 * filtro; a tela de cada proposta usa `proposalStatus`, que diz onde ela escreve. */
export const PROPOSAL_STATUS: Record<ProposalStatus, Term & { phase: Phase }> = {
  pending: { label: "Aguardando decisão", tone: "warn", phase: "waiting" },
  approved: { label: "Aprovada", tone: "info", phase: "active" },
  writing: { label: "Escrevendo", tone: "info", phase: "active" },
  applied: { label: "Aplicada", tone: "ok", phase: "final" },
  rejected: { label: "Rejeitada", tone: "neutral", phase: "final" },
  expired: { label: "Vencida", tone: "neutral", phase: "final" },
  stale: { label: "Desatualizada", tone: "warn", phase: "final" },
  failed: { label: "Falhou", tone: "bad", phase: "final" },
};
export const PROPOSAL_STATUSES = Object.keys(PROPOSAL_STATUS) as ProposalStatus[];

export const PROPOSAL_ERROR: Record<ProposalErrorCode, string> = {
  payload_mismatch: "O conteúdo gravado não é o que foi aprovado; a plataforma não escreveu.",
  jira_write_scope_missing: "A conexão de quem aprovou não tem o escopo de escrita.",
  jira_forbidden: "O Jira não deixa quem aprovou editar este campo.",
  jira_rejected: "O Jira recusou o valor proposto.",
  jira_error: "O Jira falhou e o valor não foi escrito.",
  write_unconfirmed: "Não deu para confirmar a escrita. Confira a issue no Jira.",
  confluence_error: "O Confluence falhou e a página não foi publicada.",
  confluence_forbidden: "O Confluence não deixa quem aprovou publicar neste espaço.",
  confluence_rejected: "O Confluence recusou a página proposta.",
  run_ended:
    "A execução da proposta terminou antes da escrita; nada foi escrito no Jira. Peça outra proposta na execução de origem.",
};

type KindTerms = {
  label: string;
  /** Rótulo (quando difere do de PROPOSAL_STATUS) e explicação de cada status. */
  status: Record<ProposalStatus, { label?: string; explain: string }>;
  /** Erros com outro texto neste tipo; os demais vêm de PROPOSAL_ERROR. */
  errors: Partial<Record<ProposalErrorCode, string>>;
  /** O que aprovar faz, ao lado do hash. */
  consequence: string;
  /** Por que a conexão de quem vê não aprova, e com que permissão reconectar. */
  missingScope: string;
  reconnectFor: string;
  /** O que a retenção apagou da proposta e o que ficou. */
  purged: string;
};

/** O que cada tipo de proposta diz: onde escreve, o que cada status quer dizer ali e o que
 * aprovar exige. */
export const PROPOSAL_KIND: Record<ProposalKind, KindTerms> = {
  field_update: {
    label: "Correção de campo",
    status: {
      pending: { explain: "Nada foi escrito no Jira. Revise as diferenças e aprove ou rejeite." },
      approved: { explain: "Aprovada. A escrita no Jira sai em seguida, com o acesso de quem aprovou." },
      writing: { label: "Escrevendo no Jira", explain: "Escrevendo no Jira…" },
      applied: { label: "Aplicada no Jira", explain: "O Jira tem o valor aprovado." },
      rejected: { explain: "Rejeitada. Nada foi escrito no Jira." },
      expired: { explain: "A proposta venceu antes da escrita. Nada foi escrito no Jira." },
      stale: {
        explain:
          "O campo mudou no Jira depois da proposta, então nada foi escrito. Rode a avaliação de novo e peça outra proposta.",
      },
      failed: { explain: "A escrita no Jira não foi concluída." },
    },
    errors: {},
    consequence:
      "A plataforma escreve no Jira com o seu acesso e só se o campo ainda estiver como estava na proposta.",
    missingScope: "A sua conexão com o Jira só permite leitura, então você não pode aprovar.",
    reconnectFor: "com permissão de escrita",
    purged:
      "Saiu o texto que o campo tinha quando a proposta foi aberta, por isso não há mais diferenças. Ficam o valor proposto, o código do conteúdo e a decisão.",
  },
  page_publish: {
    label: "Publicação no Confluence",
    status: {
      pending: {
        explain: "Nada foi publicado. Revise a página, os diagramas e os achados das regras, e aprove ou rejeite.",
      },
      approved: { explain: "Aprovada. A publicação no Confluence sai em seguida, com o acesso de quem aprovou." },
      writing: {
        label: "Publicando no Confluence",
        explain: "Publicando a página no Confluence e comentando o link na issue…",
      },
      applied: {
        label: "Publicada no Confluence",
        explain: "A página está no Confluence e a issue tem um comentário com o link.",
      },
      rejected: { explain: "Rejeitada. Nada foi publicado no Confluence." },
      expired: { explain: "A proposta venceu antes da publicação. Nada foi publicado no Confluence." },
      stale: {
        explain:
          "A página mudou no Confluence depois da proposta, então nada foi publicado e a edição feita lá ficou. Gere o artefato de novo para propor sobre a versão atual.",
      },
      failed: { explain: "A publicação no Confluence não foi concluída." },
    },
    errors: {
      write_unconfirmed: "Não deu para confirmar a publicação. Confira a página no Confluence e o comentário na issue.",
      run_ended: "A execução da geração terminou antes da publicação; nada foi publicado. Gere o artefato de novo.",
    },
    consequence:
      "A plataforma publica a página no Confluence e comenta o link na issue com o seu acesso, e só se a página ainda estiver como estava na proposta.",
    missingScope: "A sua conexão com a Atlassian não permite publicar no Confluence, então você não pode aprovar.",
    reconnectFor: "com permissão de publicar no Confluence",
    purged:
      "Saíram o texto que a página tinha quando a proposta foi aberta e os anexos. Ficam o texto proposto, os achados das regras, o código do conteúdo e a decisão.",
  },
};

export function proposalStatus(kind: ProposalKind, status: ProposalStatus): Term & { phase: Phase; explain: string } {
  return { ...PROPOSAL_STATUS[status], ...PROPOSAL_KIND[kind].status[status] };
}

export function proposalError(kind: ProposalKind, code: ProposalErrorCode): string {
  return PROPOSAL_KIND[kind].errors[code] ?? PROPOSAL_ERROR[code];
}

/** Por que a API recusou a decisão (409), no título do aviso. */
export const DECISION_CONFLICT: Partial<Record<string, string>> = {
  payload_mismatch: "A proposta mudou desde que esta tela a mostrou. Revise as diferenças atualizadas antes de aprovar.",
  proposal_expired: "A proposta venceu e não pode mais ser aprovada.",
  jira_write_scope_missing: "A sua conexão com o Jira não permite escrita. Reconecte o Jira para aprovar.",
  confluence_scope_missing:
    "A sua conexão com a Atlassian não permite publicar no Confluence. Reconecte o Jira para aprovar.",
  invalid_transition: "A proposta já foi decidida. Veja a situação atualizada.",
};

export const REASON: Record<InconclusiveReason, string> = {
  field_unmapped: "campo não mapeado para esta issue",
  invalid_evidence: "a evidência citada não confere com a issue",
  invalid_llm_output: "resposta do modelo inválida",
  llm_refusal: "o modelo recusou responder",
  missing_finding: "o modelo não respondeu sobre esta regra",
  no_applicable_mandates: "nenhuma regra se aplica à issue",
  model_inconclusive: "o modelo não chegou a uma conclusão",
};

export const SEVERITY: Record<Severity, string> = {
  mandatory: "Obrigatória",
  guidance: "Orientação",
};

export const MANDATE_STATUS: Record<MandateStatus, Term> = {
  draft: { label: "Rascunho", tone: "neutral" },
  review: { label: "Em revisão", tone: "info" },
  approved: { label: "Aprovada", tone: "ok" },
  retired: { label: "Aposentada", tone: "neutral" },
  discarded: { label: "Descartada", tone: "neutral" },
};
export const MANDATE_STATUSES = Object.keys(MANDATE_STATUS) as MandateStatus[];

/** Decisões oferecidas em cada status da versão. O backend revalida a transição e o papel. */
export const MANDATE_ACTIONS: Record<MandateStatus, MandateAction[]> = {
  draft: ["submit", "discard"],
  review: ["approve", "request-changes"],
  approved: ["retire"],
  retired: [],
  discarded: [],
};

/** `who`: quem vê o botão — qualquer pessoa, só owners, ou owners e quem criou a versão.
 * `ask`: o que a decisão pede antes de ir (nota obrigatória ou confirmação, para o que não tem
 * volta). */
export const MANDATE_ACTION: Record<
  MandateAction,
  { label: string; who: "anyone" | "owner" | "keeper"; ask: "none" | "note" | "confirm"; confirm?: string }
> = {
  submit: { label: "Enviar para revisão", who: "anyone", ask: "none" },
  approve: { label: "Aprovar", who: "owner", ask: "none" },
  "request-changes": { label: "Pedir mudança", who: "owner", ask: "note" },
  retire: {
    label: "Aposentar",
    who: "owner",
    ask: "confirm",
    confirm: "A versão aprovada sai das avaliações a partir de agora. Aposentar não tem volta.",
  },
  discard: {
    label: "Descartar rascunho",
    who: "keeper",
    ask: "confirm",
    confirm: "O rascunho fica no histórico como descartado e não pode mais ser editado.",
  },
};

/** Por que a API recusou uma escrita na regra (409), no título do aviso. */
export const MANDATE_CONFLICT: Partial<Record<string, string>> = {
  invalid_transition: "A versão mudou de situação desde que esta tela a mostrou. Veja a situação atualizada.",
  incomplete_mandate:
    "Falta conteúdo para enviar à revisão. Severidade, escopo, campos lógicos, agentes, vigência, fonte e área responsável são obrigatórios.",
  unknown_field:
    "Um campo lógico da regra não é lido por um dos agentes marcados: no de avaliação, ele precisa estar mapeado no Jira para os projetos do escopo; no gerador, precisa ser uma seção do artefato dele.",
  unknown_agent: "Um agente da regra não existe na plataforma. Edite o rascunho e marque só agentes da lista.",
  open_draft_exists: "Esta regra já tem uma versão aberta, em rascunho ou em revisão. Termine ou descarte essa versão antes.",
  same_editor_cannot_approve: "Você criou ou editou esta versão. Outro responsável pela regra precisa aprovar.",
  mandate_changed: "A versão mudou desde que esta tela a mostrou. Leia o texto atualizado antes de aprovar.",
  not_owner:
    "Só os responsáveis pela regra aprovam, pedem mudança, aposentam ou trocam os responsáveis. Editar e descartar o rascunho: responsáveis e quem criou a versão.",
};

export const PROVENANCE_KIND: Record<ProvenanceKind, string> = {
  rovo: "Importada de um prompt Rovo",
  yaml: "Carregada do catálogo em git (YAML)",
  manual: "Criada na plataforma",
};

/** Nome de cada campo do conteúdo da regra, na ordem do formulário e do diff. */
export const MANDATE_FIELD: Record<string, string> = {
  title: "Título",
  text: "Texto",
  severity: "Severidade",
  scope: "Escopo",
  fields: "Campos lógicos",
  agents: "Agentes",
  valid_from: "Válida desde",
  valid_to: "Válida até",
  source: "Fonte",
  owner: "Área responsável",
  example: "Exemplo da especificação",
  owners: "Responsáveis",
};

export const SUITE_STATUS: Record<SuiteStatus, Term> = {
  draft: { label: "Rascunho", tone: "neutral" },
  active: { label: "Ativo", tone: "ok" },
  archived: { label: "Arquivado", tone: "neutral" },
};
export const SUITE_STATUSES = Object.keys(SUITE_STATUS) as SuiteStatus[];

export const CASE_STATUS: Record<CaseStatus, Term> = {
  proposed: { label: "Proposto", tone: "info" },
  accepted: { label: "Aceito", tone: "ok" },
  retired: { label: "Aposentado", tone: "neutral" },
  rejected: { label: "Rejeitado", tone: "bad" },
};
export const CASE_STATUSES = Object.keys(CASE_STATUS) as CaseStatus[];

export type CaseAction = "accept" | "reject" | "retire";

/** Ações de owner oferecidas em cada status do caso. O backend revalida a transição. */
export const CASE_ACTIONS: Record<CaseStatus, CaseAction[]> = {
  proposed: ["accept", "reject"],
  accepted: ["retire"],
  retired: [],
  rejected: [],
};

export const CASE_ACTION_LABEL: Record<CaseAction, string> = {
  accept: "Aceitar caso",
  reject: "Rejeitar caso",
  retire: "Aposentar caso",
};

/** Só casos propostos ou aceitos recebem rótulo. */
export const LABELABLE: Record<CaseStatus, boolean> = {
  proposed: true,
  accepted: true,
  retired: false,
  rejected: false,
};

export const CASE_SOURCE: Record<"manual" | "run_feedback" | "import", string> = {
  manual: "Proposto à mão",
  run_feedback: "Discordância em uma execução",
  import: "Importado",
};

export const CRITIQUE_KIND: Record<CritiqueKind, { label: string; onAccept: string }> = {
  label_wrong: {
    label: "Rótulo errado",
    onAccept: "Com veredito proposto, aceitar cria um rótulo de quem resolve com esse veredito.",
  },
  snapshot_insufficient: {
    label: "Snapshot insuficiente",
    onAccept: "Aceitar devolve o caso para proposto.",
  },
  mandate_ambiguous: { label: "Regra ambígua", onAccept: "Aceitar só registra a crítica." },
  case_irrelevant: { label: "Caso irrelevante", onAccept: "Aceitar aposenta o caso." },
  threshold_wrong: { label: "Meta errada", onAccept: "Aceitar só registra a crítica." },
  other: { label: "Outro", onAccept: "Aceitar só registra a crítica." },
};
export const CRITIQUE_KINDS = Object.keys(CRITIQUE_KIND) as CritiqueKind[];

export const CRITIQUE_STATUS: Record<CritiqueStatus, Term> = {
  open: { label: "Aberta", tone: "warn" },
  accepted: { label: "Aceita", tone: "ok" },
  rejected: { label: "Rejeitada", tone: "neutral" },
};
export const CRITIQUE_STATUSES = Object.keys(CRITIQUE_STATUS) as CritiqueStatus[];

export const CRITIQUE_TARGET: Record<CritiqueTarget, string> = {
  suite: "Gabarito",
  case: "Caso",
  label: "Rótulo",
  mandate: "Regra",
};

export const OUTCOME: Record<Outcome, Term> = {
  correct: { label: "Correto", tone: "ok" },
  false_fail: { label: "Reprovou indevidamente", tone: "bad" },
  false_pass: { label: "Aprovou indevidamente", tone: "bad" },
  inconclusive: { label: "Inconclusivo", tone: "warn" },
  invalid_evidence: { label: "Evidência inválida", tone: "bad" },
  excluded: { label: "Fora da métrica", tone: "neutral" },
};
export const OUTCOMES = Object.keys(OUTCOME) as Outcome[];

/** Metas do gabarito, na ordem da tela, com o nome do check de gate correspondente. */
export const THRESHOLDS = [
  { key: "max_false_fail_rate", check: "false_fail_rate", label: "Máx. de reprovação indevida", kind: "rate" },
  { key: "max_false_pass_rate", check: "false_pass_rate", label: "Máx. de aprovação indevida", kind: "rate" },
  { key: "max_inconclusive_rate", check: "inconclusive_rate", label: "Máx. de inconclusivos", kind: "rate" },
  {
    key: "max_invalid_evidence_rate",
    check: "invalid_evidence_rate",
    label: "Máx. de evidência inválida",
    kind: "rate",
  },
  { key: "min_cases", check: "min_cases", label: "Mín. de casos pontuados", kind: "count" },
] as const;

export const GATE_CHECK: Record<string, string> = Object.fromEntries(
  THRESHOLDS.map((item) => [item.check, item.label]),
);

export const JIRA_STATUS: Record<JiraStatus, Term> = {
  not_connected: { label: "Não conectado", tone: "neutral" },
  connected: { label: "Conectado", tone: "ok" },
  needs_reconnect: { label: "Precisa reconectar", tone: "warn" },
};

type JiraReturn = { tone: Tone; message: string };

/** Resultado da conexão, que /jira/retorno passa para `/jira?status=connected` ou
 * `/jira?error=<código>`. */
export const JIRA_RETURN: Record<"connected" | JiraCallbackError, JiraReturn> = {
  connected: { tone: "ok", message: "Jira conectado. As próximas execuções leem as issues com a sua permissão." },
  invalid_state: {
    tone: "bad",
    message: "O pedido de conexão venceu ou já foi usado. Clique em Conectar o Jira para começar de novo.",
  },
  access_denied: { tone: "warn", message: "Você recusou o acesso na Atlassian. Nada foi gravado." },
  jira_site_not_allowed: {
    tone: "bad",
    message: "A sua conta Atlassian não tem acesso ao site do Jira da organização.",
  },
  jira_oauth_failed: {
    tone: "bad",
    message: "A Atlassian recusou a troca do código ou não respondeu. Tente conectar de novo.",
  },
};

/** Lê o resultado da volta da Atlassian na query string. Código desconhecido não some calado. */
export function jiraReturn(params: URLSearchParams): (JiraReturn & { code: string }) | null {
  const code = params.get("error") ?? params.get("status");
  if (code === null) return null;
  const known = Object.hasOwn(JIRA_RETURN, code) ? JIRA_RETURN[code as keyof typeof JIRA_RETURN] : null;
  return { code, ...(known ?? { tone: "bad", message: "A conexão com o Jira não foi concluída." }) };
}

export const FIELD: Record<string, string> = {
  summary: "Resumo",
  description: "Descrição",
  acceptance_criteria: "Critérios de aceite",
};

export function fieldLabel(field: string): string {
  return FIELD[field] ?? field;
}
