import type { components } from "../api/schema";

type S = components["schemas"];

export const SUITE_ID = "solution_architect-smoke";
export const OWNER = "arquitetura";
export const T0 = "2026-11-27T10:00:00Z";

export const mandates: S["Mandate"][] = [
  {
    id: "ARQ-014",
    version: 3,
    title: "A descrição explica contexto e motivação",
    text: "A issue precisa dizer por que a mudança é necessária.",
    severity: "mandatory",
    scope: { projects: ["PSR"], issue_types: ["Story"] },
    fields: ["description"],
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
    status: "approved",
    valid_from: "2026-01-01",
    valid_to: null,
    source: "Confluence: /display/ARQ/DoR",
    owner: "arquitetura",
    example: true,
  },
];

export const agents: S["AgentView"][] = [
  {
    id: "solution_architect",
    name: "Arquiteto de Soluções",
    description: "Avalia uma issue do Jira contra os Mandates aplicáveis, sem escrever no Jira.",
    input_schema: {},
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
