import type { components } from "../api/schema";

type S = components["schemas"];

export const SUITE_ID = "solution_architect-smoke";
export const OWNER = "arquitetura";
export const T0 = "2026-11-27T10:00:00Z";

/** O id que /me devolve para um subject. */
export const userId = (subject: string) => `u-${subject}`;
const NAMES: Partial<Record<string, string>> = { ana: "Ana Souza", bia: "Bia Lima" };
/** A pessoa como a API a devolve: o nome exibido vem da tabela `users`, não do subject. */
export const person = (subject: string) => ({ id: userId(subject), display_name: NAMES[subject] ?? subject });

/** sha256 de mentira: 64 dígitos hex que mudam com a semente. */
export function fakeHash(seed: number): string {
  return Array.from({ length: 64 }, (_, index) => ((seed * 7 + index * 5) % 16).toString(16)).join("");
}

export const mandates: S["Mandate"][] = [
  {
    id: "ARQ-014",
    version: 3,
    title: "A descrição explica contexto e motivação",
    text: "A issue precisa dizer por que a mudança é necessária.",
    severity: "mandatory",
    scope: { projects: ["PSR"], issue_types: ["Story"] },
    fields: ["description"],
    agents: ["solution_architect"],
    status: "approved",
    valid_from: "2026-01-01",
    valid_to: null,
    source: "Confluence: /display/ARQ/DoR",
    owner: "arquitetura",
    example: true,
  },
  {
    id: "ARQ-021",
    version: 2,
    title: "Critérios de aceite verificáveis",
    text: "A issue deve listar critérios observáveis para validar a entrega.",
    severity: "mandatory",
    scope: { projects: ["PSR"], issue_types: ["Story"] },
    fields: ["acceptance_criteria"],
    agents: ["solution_architect"],
    status: "approved",
    valid_from: "2026-01-01",
    valid_to: null,
    source: "Confluence: /display/ARQ/DoR",
    owner: "arquitetura",
    example: true,
  },
];

/** Regra de exemplo do Definition of Ready, ligada só a ele. */
export const dorMandate: S["Mandate"] = {
  id: "DOR-001",
  version: 1,
  title: "Critérios de aceite existem e são verificáveis",
  text: "Cada critério de aceite descreve um resultado observável, sem termo vago.",
  severity: "mandatory",
  scope: { projects: ["PSR"], issue_types: ["Story"] },
  fields: ["acceptance_criteria"],
  agents: ["definition_of_ready"],
  status: "approved",
  valid_from: "2026-01-01",
  valid_to: null,
  source: "Exemplo da fase 5",
  owner: "arquitetura",
  example: true,
};

/** A versão no banco, como `GET /mandates` devolve: carregada do YAML e aprovada. */
export function mandateRecord(mandate: S["Mandate"]): S["MandateRecord"] {
  const { id, version, status, ...body } = mandate;
  return {
    id,
    version,
    status,
    body,
    owners: [OWNER],
    created_by: OWNER,
    edited_by: OWNER,
    approved_by: status === "approved" ? OWNER : null,
    approved_at: status === "approved" ? T0 : null,
    superseded_by: null,
    review_note: null,
    provenance: { kind: "yaml", imported_by: OWNER, imported_at: T0 },
    created_at: T0,
    updated_at: T0,
  };
}

const PROPOSE_UPDATE = "jira.issue.propose_update@1";
const EVALUATION_NODES = [
  ["load_issue", "jira.issue.read@1"],
  ["select_mandates", "mandates.select@1"],
  ["evaluate", "mandates.evaluate@1"],
  ["validate", "mandates.consolidate@1"],
];

function generationNodes(kind: string): string[][] {
  return [
    ["load_context", "confluence.context.read@1"],
    ["draft", `artifact.generate.${kind}@1`],
    ["check_artifact", "artifact.check@1"],
    ["review_rules", "mandates.review_artifact@1"],
    ["open_proposal", "confluence.page.propose_publish@1"],
    ["await_approval", "core.approval@1"],
    ["publish", "confluence.page.publish@1"],
  ];
}

/** O workflow linear que os agentes de agents/ declaram: cada nó leva ao seguinte e o último a END. */
function chain(nodes: string[][], permitted: string[] = []): Pick<S["AgentView"], "skills" | "workflow"> {
  const names = nodes.map(([name]) => name);
  return {
    skills: [...nodes.map(([, skill]) => skill), ...permitted],
    workflow: {
      entrypoint: names[0],
      nodes: nodes.map(([name, skill]) => ({ name, skill })),
      edges: names.map((source, index) => ({
        source,
        target: names[index + 1] ?? "END",
        router: null,
        outcome: null,
      })),
    },
  };
}

export const agents: S["AgentView"][] = [
  {
    id: "solution_architect",
    version: "1.0.0",
    name: "Arquiteto de Soluções",
    description: "Avalia uma issue do Jira contra as regras aplicáveis, sem escrever no Jira.",
    flow: "evaluation",
    input_schema: {},
    sections: [],
    proposals: true,
    suite: "solution_architect-smoke",
    ...chain(EVALUATION_NODES, [PROPOSE_UPDATE]),
  },
  {
    id: "definition_of_ready",
    version: "1.0.0",
    name: "Definition of Ready",
    description: "Avalia se a Story está pronta para entrar na sprint.",
    flow: "evaluation",
    input_schema: {},
    sections: [],
    proposals: true,
    suite: "definition_of_ready-smoke",
    ...chain(EVALUATION_NODES, [PROPOSE_UPDATE]),
  },
];

export function smokeSuite(): S["Suite"] {
  return {
    id: SUITE_ID,
    name: "Arquiteto de Soluções (smoke)",
    agent_id: "solution_architect",
    description: "Semente escrita à mão para provar o encanamento dos gabaritos.",
    owners: [OWNER],
    mandate_ids: ["ARQ-014", "ARQ-021"],
    thresholds: {
      max_false_fail_rate: 0.25,
      max_false_pass_rate: 0.25,
      max_inconclusive_rate: 0.25,
      max_invalid_evidence_rate: 0,
      min_cases: 10,
    },
    status: "active",
  };
}

export function snapshot(issueKey: string): S["IssueSnapshot"] {
  return {
    issue_key: issueKey,
    project: "PSR",
    issue_type: "Story",
    fetched_at: T0,
    fields: {
      summary: "Migrar o banco",
      description: "Contexto curto.\nPrecisamos   migrar o banco.",
      acceptance_criteria: null,
    },
  };
}

/** Proposta pendente de ana para a descrição de PSR-431. O valor proposto traz HTML como texto. */
export function proposal(overrides: Partial<S["FieldProposalDetail"]> & { id: string }): S["FieldProposalDetail"] {
  return {
    kind: "field_update",
    run_id: "run-p",
    source_run_id: "run-1",
    mandate_id: "ARQ-014",
    mandate_version: 3,
    payload: {
      issue_key: "PSR-431",
      field_id: "description",
      logical_field: "description",
      value: [
        "Contexto: o banco atual sai de suporte em março.",
        "Precisamos   migrar o banco.",
        "",
        "Motivação: <img src=x onerror=alert(1)> evita perder o suporte.",
      ].join("\n"),
    },
    field_name: "Descrição",
    payload_hash: fakeHash(1),
    base_hash: fakeHash(2),
    base_text: snapshot("PSR-431").fields.description ?? null,
    rationale: "A descrição não diz por que migrar; a proposta acrescenta o motivo.",
    status: "pending",
    error_code: null,
    requested_by: person("ana"),
    decided_by: null,
    decided_at: null,
    decision_note: null,
    approved_payload_hash: null,
    created_at: T0,
    expires_at: "2026-11-28T10:00:00Z",
    applied_at: null,
    mandate: mandates[0],
    events: [{ id: 1, proposal_id: overrides.id, at: T0, kind: "pending", actor: null, detail: {} }],
    ...overrides,
  };
}

export function evaluation(issueKey: string): S["Evaluation"] {
  return {
    issue_key: issueKey,
    overall: "fail",
    overall_reason: null,
    findings: [
      {
        mandate_id: "ARQ-014",
        mandate_version: 3,
        status: "fail",
        rationale: "Diz o que fazer, mas não diz por quê.",
        evidence: [{ kind: "quote", field: "description", excerpt: "precisamos migrar o banco." }],
        reason: null,
      },
      {
        mandate_id: "ARQ-021",
        mandate_version: 2,
        status: "fail",
        rationale: "Critérios de aceite ausentes.",
        evidence: [{ kind: "absent", field: "acceptance_criteria" }],
        reason: null,
      },
    ],
    mandates_used: [
      ["ARQ-014", 3],
      ["ARQ-021", 2],
    ],
    model_alias: "avaliacao-padrao",
    prompt_version: "v1",
    snapshot_hash: "abc",
  };
}

const finding = (mandate_id: string, status: S["Finding"]["status"]): S["Finding"] => ({
  mandate_id,
  mandate_version: mandate_id === "ARQ-014" ? 3 : 2,
  status,
  rationale: "fake",
  evidence: [],
  reason: null,
});

/** Relatório de um eval com gate reprovado, uma regressão, uma pendência e um erro. */
export function evalReport(runId: string): S["EvalRun"] {
  const results: S["CaseResult"][] = [
    {
      case_id: "sa-01",
      mandate_id: "ARQ-014",
      expected: { kind: "agreed", verdict: "pass" },
      predicted: finding("ARQ-014", "pass"),
      outcome: "correct",
    },
    {
      case_id: "sa-11",
      mandate_id: "ARQ-014",
      expected: { kind: "agreed", verdict: "pass" },
      predicted: finding("ARQ-014", "fail"),
      outcome: "false_fail",
    },
    {
      case_id: "sa-12",
      mandate_id: "ARQ-021",
      expected: { kind: "disputed", votes: { seed: "pass", ana: "fail" } },
      predicted: finding("ARQ-021", "pass"),
      outcome: "excluded",
    },
    {
      case_id: "sa-13",
      mandate_id: "ARQ-021",
      expected: { kind: "stale", versions: [1] },
      predicted: finding("ARQ-021", "pass"),
      outcome: "excluded",
    },
  ];
  const stats = (total: number, falseFail: number): S["OutcomeStats"] => ({
    total,
    scored: total,
    counts: { correct: total - falseFail, false_fail: falseFail, false_pass: 0, inconclusive: 0, invalid_evidence: 0, excluded: 0 },
    rates: {
      correct: (total - falseFail) / total,
      false_fail: falseFail / total,
      false_pass: 0,
      inconclusive: 0,
      invalid_evidence: 0,
      excluded: 0,
    },
  });
  return {
    id: runId,
    suite_id: SUITE_ID,
    started_at: T0,
    model_alias: "fake",
    prompt_version: "v1",
    mandate_versions: { "ARQ-014": 3, "ARQ-021": 2 },
    git_sha: null,
    results,
    metrics: {
      suite: stats(2, 1),
      by_mandate: { "ARQ-014": stats(2, 1), "ARQ-021": stats(1, 0) },
      cases_scored: 2,
      gate: {
        passed: false,
        checks: [
          { name: "false_fail_rate", value: 0.5, operator: "<=", limit: 0.25, passed: false },
          { name: "false_pass_rate", value: 0, operator: "<=", limit: 0.25, passed: true },
          { name: "inconclusive_rate", value: 0, operator: "<=", limit: 0.25, passed: true },
          { name: "invalid_evidence_rate", value: 0, operator: "<=", limit: 0, passed: true },
          { name: "min_cases", value: 2, operator: ">=", limit: 10, passed: false },
        ],
      },
      regressions: [{ case_id: "sa-11", mandate_id: "ARQ-014", before: "correct", after: "false_fail" }],
    },
  };
}

/** Os três tipos do `input_schema` do backend que a tela de execução lê. */
const ISSUE_INPUT = {
  additionalProperties: false,
  properties: {
    issue_key: { maxLength: 50, pattern: "^[A-Z][A-Z0-9_]*-[1-9][0-9]*$", title: "Issue Key", type: "string" },
  },
  required: ["issue_key"],
  title: "IssueInput",
  type: "object",
};

/** Os agentes geradores como `GET /agents` os devolve, com o `input_schema` de verdade do
 * de diagramas (opção `diagram_kinds`, padrão C4 nível 1 e 2). */
export const generators: S["AgentView"][] = [
  {
    id: "architecture_diagrams",
    version: "1.0.0",
    name: "Diagramas de arquitetura",
    description: "Gera diagramas de arquitetura em Mermaid e draw.io e propõe publicá-los no Confluence.",
    flow: "generation",
    input_schema: {
      $defs: {
        DiagramOptions: {
          additionalProperties: false,
          properties: {
            diagram_kinds: {
              default: ["c4_context", "c4_container"],
              description: "Os tipos de diagrama a gerar, um ou mais; sem esta opção, C4 nível 1 e 2.",
              items: {
                enum: ["infra_cloud", "infra_onprem", "c4_context", "c4_container", "workflow", "sequence"],
                type: "string",
              },
              minItems: 1,
              title: "Diagram Kinds",
              type: "array",
            },
          },
          title: "DiagramOptions",
          type: "object",
        },
      },
      ...ISSUE_INPUT,
      properties: {
        ...ISSUE_INPUT.properties,
        options: { $ref: "#/$defs/DiagramOptions", default: { diagram_kinds: ["c4_context", "c4_container"] } },
      },
      title: "DiagramsInput",
    },
    sections: ["infra_cloud", "infra_onprem", "c4_context", "c4_container", "workflow", "sequence"],
    proposals: false,
    suite: "architecture_diagrams-smoke",
    ...chain(generationNodes("diagrams")),
  },
  {
    id: "adr_writer",
    version: "1.0.0",
    name: "Redator de ADR",
    description: "Escreve um ADR no formato MADR e propõe publicá-lo no Confluence.",
    flow: "generation",
    input_schema: ISSUE_INPUT,
    sections: ["titulo", "contexto", "direcionadores", "opcoes", "decisao", "consequencias", "diagrama", "links"],
    proposals: false,
    suite: "adr_writer-smoke",
    ...chain(generationNodes("adr")),
  },
];

export const PAGE_TITLE = "[PSR-2] Diagramas de arquitetura — Migrar banco de pedidos";
export const C4_CONTEXT_MMD = [
  "C4Context",
  "  title Sistema de pedidos — contexto",
  '  Person(cliente, "Cliente", "Compra pela loja on-line")',
  '  System(pedidos, "Sistema de pedidos", "Recebe, cobra e fatura pedidos")',
  '  Rel(cliente, pedidos, "Faz pedidos", "HTTPS")',
].join("\n");
export const SEQUENCE_MMD = ["sequenceDiagram", "  actor cliente as Cliente", "  cliente->>api: POST /pedidos"].join("\n");

/** Regra de exemplo do agente de diagramas que reprova o artefato. */
export const diaMandate: S["Mandate"] = {
  id: "DIA-004",
  version: 1,
  title: "Infraestrutura on-premises diz o ambiente",
  text: "O diagrama de infraestrutura on-premises diz de que ambiente ele é.",
  severity: "guidance",
  scope: {},
  fields: ["infra_onprem"],
  agents: ["architecture_diagrams"],
  status: "approved",
  valid_from: "2026-01-01",
  valid_to: null,
  source: "Exemplo da G3 da fase 5.5",
  owner: "arquitetura",
  example: true,
};

/** Proposta pendente de ana para publicar a página dos diagramas de PSR-2, nova no
 * Confluence: dois diagramas (o de sequência sem SVG), uma regra que passa e uma que falha. */
export function pageProposal(overrides: Partial<S["PageProposalDetail"]> & { id: string }): S["PageProposalDetail"] {
  const attachments: S["Attachment"][] = [
    { name: "PSR-2-c4_context.mmd", media_type: "text/plain", content: C4_CONTEXT_MMD },
    { name: "PSR-2-c4_context.drawio", media_type: "application/vnd.jgraph.mxfile", content: "<mxfile><diagram/></mxfile>" },
    { name: "PSR-2-c4_context.svg", media_type: "image/svg+xml", content: '<svg xmlns="http://www.w3.org/2000/svg"/>' },
    { name: "PSR-2-sequence.mmd", media_type: "text/plain", content: SEQUENCE_MMD },
    { name: "PSR-2-sequence.drawio", media_type: "application/vnd.jgraph.mxfile", content: "<mxfile><diagram/></mxfile>" },
  ];
  return {
    kind: "page_publish",
    run_id: "run-g",
    payload: {
      issue_key: "PSR-2",
      artifact_id: "architecture_diagrams:PSR-2:diagramas",
      space_key: "ARQ",
      parent_id: "426096",
      title: PAGE_TITLE,
      body: "<h2>C4 nível 1 (contexto)</h2><p>Sistema de pedidos</p>",
      attachments: attachments.map((attachment, index) => ({
        name: attachment.name,
        media_type: attachment.media_type,
        sha256: fakeHash(10 + index),
      })),
      base_version: null,
      sources: [{ page_id: "1001", title: "Visão de pedidos", url: "https://org.atlassian.net/wiki/spaces/ARQ/pages/1001" }],
    },
    payload_hash: fakeHash(3),
    base_text: null,
    rationale: "Diagramas de arquitetura: Diagramas de arquitetura gerado a partir da issue e de 1 página(s) do Confluence",
    status: "pending",
    error_code: null,
    requested_by: person("ana"),
    decided_by: null,
    decided_at: null,
    decision_note: null,
    approved_payload_hash: null,
    created_at: T0,
    expires_at: "2026-11-28T10:00:00Z",
    applied_at: null,
    attachments,
    findings: [
      {
        mandate_id: "DIA-001",
        mandate_version: 1,
        status: "pass",
        rationale: "O C4 nível 1 mostra quem usa o sistema.",
        evidence: [{ kind: "quote", field: "c4_context", excerpt: "Cliente" }],
        reason: null,
      },
      {
        mandate_id: "DIA-004",
        mandate_version: 1,
        status: "fail",
        rationale: "O diagrama on-premises não diz o ambiente.",
        evidence: [{ kind: "absent", field: "infra_onprem" }],
        reason: null,
      },
    ],
    page_url: null,
    new_text: "Diagramas gerados a partir da issue PSR-2.\nC4 nível 1 (contexto): Sistema de pedidos",
    mandates: [{ ...diaMandate, id: "DIA-001", title: "C4 nível 1 mostra quem usa o sistema", fields: ["c4_context"] }, diaMandate],
    events: [{ id: 1, proposal_id: overrides.id, at: T0, kind: "pending", actor: null, detail: {} }],
    ...overrides,
  };
}

/** O Planejador de DR como `GET /agents` o devolve; só os testes de workflow o usam. */
export const drPlanner: S["AgentView"] = {
  id: "dr_planner",
  version: "1.0.0",
  name: "Planejador de DR",
  description: "Escreve o plano de desastre e recuperação e propõe publicá-lo no Confluence.",
  flow: "generation",
  input_schema: ISSUE_INPUT,
  sections: ["rto_rpo", "runbooks"],
  proposals: false,
  suite: "dr_planner-smoke",
  ...chain(generationNodes("dr")),
};

/** Uma parte do catálogo de `GET /skills`, com os valores do registro: leitura, proposta e
 * escrita. */
export const skillCatalog: S["SkillCatalog"] = {
  skills: [
    ["confluence.page.propose_publish@1", "propose", false, ["read:confluence-content.all"], "Abre a proposta de publicar o artefato como página no destino do agente."],
    ["confluence.page.publish@1", "write", true, ["write:page:confluence", "write:jira-work"], "Publica a página aprovada e comenta o link na issue, com o acesso de quem aprovou."],
    ["core.approval@1", "read", false, [], "Pausa a execução até uma pessoa aprovar a proposta aberta antes."],
    ["jira.issue.read@1", "read", false, ["read:jira-work"], "Lê a issue do Jira com o acesso de quem pediu."],
    ["mandates.evaluate@1", "read", false, [], "Pergunta ao avaliador do agente se a issue cumpre as regras aplicáveis."],
  ].map(([id, effect, approval, scopes, purpose]) => ({
    id: id as string,
    purpose: purpose as string,
    owner: "plataforma",
    effect: effect as S["SkillView"]["effect"],
    scopes: scopes as string[],
    requires_approval: approval as boolean,
    input: [],
    output: [],
  })),
  routers: [
    {
      id: "mandates.route_overall@1",
      purpose: "Escolhe o caminho pelo veredito geral.",
      owner: "plataforma",
      input: [],
      outcomes: ["pass", "fail", "inconclusive"],
    },
  ],
};

/** workflows/issue_completa.toml como `GET /workflows` o devolve. */
export const issueCompleta: S["WorkflowView"] = {
  id: "issue_completa",
  version: "1.0.0",
  name: "Issue completa",
  description: "Da issue ao plano de DR: DoR, arquitetura, ADR, diagramas e plano de DR.",
  input: "issue",
  steps: [
    { id: "dor", agent_id: "definition_of_ready", options: {}, when: "always", on_fail: "stop", inputs: [] },
    {
      id: "arquitetura",
      agent_id: "solution_architect",
      options: {},
      when: "step.dor.overall in [pass]",
      on_fail: "stop",
      inputs: [],
    },
    { id: "adr", agent_id: "adr_writer", options: {}, when: "always", on_fail: "stop", inputs: [] },
    {
      id: "diagramas",
      agent_id: "architecture_diagrams",
      options: { diagram_kinds: ["c4_context", "c4_container"] },
      when: "always",
      on_fail: "continue",
      inputs: ["adr"],
    },
    { id: "dr", agent_id: "dr_planner", options: {}, when: "always", on_fail: "stop", inputs: ["adr", "diagramas"] },
  ],
};

// -- Builder ------------------------------------------------------------------

export const REPO = "org/plataforma";
export const BASE_BRANCH = "fase-5_6/workflows";
export const BASE_SHA = "4f1c2b".padEnd(40, "0");

const DEMO_TOML = [
  "[workflow]",
  'id = "adr_diagramas"',
  'version = "1.0.0"',
  'name = "ADR e diagramas"',
  "",
  "[[steps]]",
  'id = "adr"',
  'agent = "adr_writer"',
  "",
  "[[steps]]",
  'id = "diagramas"',
  'agent = "architecture_diagrams"',
  'inputs = ["adr"]',
];

/** O rascunho do pedido da demo: um workflow novo, sem problema, com o PR a abrir. */
export function builderDraft(requestId: string): S["DraftView"] {
  const content = DEMO_TOML.join("\n") + "\n";
  return {
    recommendation: "create_workflow",
    message: "Recomendo criar um workflow `adr_diagramas` com os passos adr, diagramas.",
    title: "feat(workflows): workflow adr_diagramas (ADR e diagramas)",
    files: [{ path: "workflows/adr_diagramas.toml", content }],
    missing_skill: null,
    refused: [],
    problems: [],
    base_sha: BASE_SHA,
    diff: ["--- /dev/null", "+++ b/workflows/adr_diagramas.toml", "@@ -0,0 +1,13 @@", ...DEMO_TOML.map((line) => `+${line}`)].join("\n") + "\n",
    target: "pull_request",
    branch: `builder/${requestId}`,
    payload_hash: fakeHash(31),
  };
}

/** Workflow que cita um agente que não existe: o diff aparece, a aprovação não. */
export function builderBrokenDraft(requestId: string): S["DraftView"] {
  return {
    ...builderDraft(requestId),
    problems: ["workflows/adr_diagramas.toml: steps[1].agent: 'nao_existe' não é um agente de agents/"],
    payload_hash: null,
    target: null,
    branch: null,
  };
}

export function builderIssueDraft(): S["DraftView"] {
  return {
    recommendation: "missing_skill",
    message: "Nenhuma Skill do catálogo posta no Slack. Recomendo abrir a solicitação de implementação.",
    title: "Solicitação de implementação: Skill slack.message.post@1",
    files: [],
    missing_skill: {
      id: "slack.message.post@1",
      purpose: "Postar uma mensagem num canal do Slack.",
      effect: "write",
      contract: "Lê o canal e o texto da mensagem; devolve o link da mensagem postada.",
    },
    refused: [],
    problems: [],
    base_sha: BASE_SHA,
    diff: "",
    target: "issue",
    branch: null,
    payload_hash: fakeHash(32),
  };
}

export function builderClarify(): S["DraftView"] {
  return {
    recommendation: "clarify",
    message: "Não entendi o que mudar. Diga que artefatos o workflow gera.",
    title: "Pedido ao Construtor",
    files: [],
    missing_skill: null,
    refused: [],
    problems: [],
    base_sha: BASE_SHA,
    diff: "",
    target: null,
    branch: null,
    payload_hash: null,
  };
}
