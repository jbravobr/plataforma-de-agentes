// API falsa em memória para os testes: imita o contrato de web/openapi.json (formatos,
// códigos de erro, idempotência, permissões de owner) sem reimplementar o domínio inteiro.
import { http, HttpResponse, type HttpHandler } from "msw";
import type { components } from "../api/schema";
import * as fx from "./fixtures";

type S = components["schemas"];
type RunStatus = S["RunSummary"]["status"];
/** `page`: a URL que a aba mostrava quando a requisição saiu. */
type Recorded = { method: string; path: string; query: URLSearchParams; headers: Headers; body: unknown; page: string };
type FakeRun = { detail: S["RunDetail"]; requestedBy: string; events: S["RunEvent"][] };
/** De onde vem um run de proposta: o achado `mandateId` do run `sourceRunId`. */
type ProposalFor = { sourceRunId: string; mandateId: string };
type ProposalDetail = S["FieldProposalDetail"] | S["PageProposalDetail"];

const API = "*/api/v1";

type MandateStatus = S["MandateRecord"]["status"];
type MandateAction = "submit" | "approve" | "request-changes" | "retire" | "discard";
/** A tabela de transições do desenho da fase 4, com o nome da ação na rota. */
const MANDATE_MOVES: Record<MandateAction, Partial<Record<MandateStatus, MandateStatus>>> = {
  submit: { draft: "review" },
  "request-changes": { review: "draft" },
  approve: { review: "approved" },
  retire: { approved: "retired" },
  discard: { draft: "discarded" },
};
const OWNER_ONLY: MandateAction[] = ["approve", "request-changes", "retire"];
const OPEN: MandateStatus[] = ["draft", "review"];
const REQUIRED_BODY = ["severity", "scope", "fields", "agents", "valid_from", "source", "owner"] as const;
/** O padrão de `IssueKey` no openapi.json. */
const ISSUE_KEY = /^[A-Z][A-Z0-9_]*-[1-9][0-9]*$/;

export class FakeApi {
  /** Usuários que a API recusa com 401. */
  rejected = new Set<string>();
  /** Erros forçados por rota, consumidos na ordem: `${method} ${path}` → resposta. */
  failures = new Map<string, { status: number; code: string; message: string }[]>();
  jira: S["JiraConnectionStatus"] = {
    status: "not_connected",
    account_id: null,
    cloud_id: null,
    can_write: false,
    can_publish: false,
    updated_at: null,
  };
  requests: Recorded[] = [];
  /** Runs que o worker falso não move: ficam no status em que o teste os pôs. */
  frozen = new Set<string>();

  /** O registry de agentes, como `GET /agents` devolve. */
  agents: S["AgentView"][] = fx.agents.map((agent) => ({ ...agent }));
  skills: S["SkillCatalog"] = fx.skillCatalog;
  workflows: S["WorkflowView"][] = [fx.issueCompleta];
  suites = new Map<string, S["Suite"]>([[fx.SUITE_ID, fx.smokeSuite()]]);
  cases = new Map<string, S["Case"]>();
  labels: S["Label"][] = [];
  /** Como o servidor grava: sem case_id, que sai derivado em shown(). */
  critiques: Omit<S["Critique"], "case_id">[] = [];
  runs = new Map<string, FakeRun>();
  evalRuns = new Map<string, S["EvalRunDetail"]>();
  proposals = new Map<string, ProposalDetail>();
  /** Todas as versões de todas as regras, em ordem de id e versão. */
  mandateVersions: S["MandateRecord"][] = fx.mandates.map(fx.mandateRecord);
  mandateEvents: S["MandateEvent"][] = this.mandateVersions.map((record, index) => ({
    id: index + 1,
    mandate_id: record.id,
    version: record.version,
    at: fx.T0,
    kind: record.status,
    actor: fx.OWNER,
    note: "carga do YAML",
  }));
  /** Como tests/fixtures/jira_fields.toml. */
  knownFields: S["KnownField"][] = [
    { field: "acceptance_criteria", projects: ["PSR"] },
    { field: "description", projects: null },
    { field: "summary", projects: null },
  ];
  /** Como a escrita do worker falso termina depois da aprovação. */
  writeOutcome: Pick<S["FieldProposalDetail"], "status" | "error_code"> = { status: "applied", error_code: null };
  /** O que o nó load_context de uma geração registra no evento dele. */
  contextDetail: S["RunEvent"]["detail"] = { pages: "1001", truncated: "", skipped: "", chars: 120 };
  /** A página que a publicação escreve, quando a proposta de página chega a applied. */
  pageUrl = "http://confluence.local/wiki/spaces/ARQ/pages/7";
  /** O Builder: disponível ou não neste ambiente, os pedidos e o que o worker falso abre. */
  builderInfo: S["BuilderInfo"] = { available: true, repo: fx.REPO, base_branch: fx.BASE_BRANCH, reason: null };
  builderRequests = new Map<string, S["BuilderRequestView"]>();
  /** Pedidos que o worker falso deixa stale: o branch base andou. */
  builderStale = new Set<string>();
  private keys = new Map<string, string>();
  private seq = 0;

  private next(prefix: string): string {
    this.seq += 1;
    return `${prefix}-${this.seq}`;
  }

  private now(): string {
    return new Date(Date.parse(fx.T0) + this.seq * 1000).toISOString();
  }

  error(status: number, code: string, message: string) {
    this.seq += 1;
    return HttpResponse.json({ code, message, request_id: `req-${this.seq}` }, { status });
  }

  fail(route: string, status: number, code: string, message: string): void {
    this.failures.set(route, [...(this.failures.get(route) ?? []), { status, code, message }]);
  }

  addCase(item: Partial<S["Case"]> & { id: string }, labels: Omit<S["Label"], "case_id">[] = []): void {
    this.cases.set(item.id, {
      suite_id: fx.SUITE_ID,
      snapshot: fx.snapshot("PSR-501"),
      source: { kind: "manual", ref: null },
      tags: [],
      status: "accepted",
      created_by: "seed",
      created_at: fx.T0,
      ...item,
    });
    this.labels.push(...labels.map((label) => ({ ...label, case_id: item.id })));
  }

  requestsTo(method: string, path: string): Recorded[] {
    return this.requests.filter((request) => request.method === method && request.path === path);
  }

  private shown(critique: Omit<S["Critique"], "case_id">): S["Critique"] {
    const caseId = {
      case: critique.target_id,
      label: this.labels.find((label) => label.id === critique.target_id)?.case_id ?? null,
      suite: null,
      mandate: null,
    }[critique.target];
    return { ...critique, case_id: caseId };
  }

  private owner(suiteId: string, user: string): boolean {
    return this.suites.get(suiteId)?.owners.includes(user) ?? false;
  }

  private currentLabels(caseId: string, mandateId: string): S["Label"][] {
    const pair = this.labels.filter((label) => label.case_id === caseId && label.mandate_id === mandateId);
    const replaced = new Set(pair.map((label) => label.supersedes).filter(Boolean));
    const latest = new Map<string, S["Label"]>();
    for (const label of pair) if (!replaced.has(label.id)) latest.set(label.author, label);
    return [...latest.values()];
  }

  /** Como o servidor: só contam rótulos da versão em vigor; se todos os vigentes são de outra
   * versão, o caso pede rotular de novo. */
  private consensus(caseId: string, mandateId: string): S["CaseConsensus"]["mandates"][string] {
    const current = this.currentLabels(caseId, mandateId);
    const inForce = fx.mandates.find((mandate) => mandate.id === mandateId)?.version;
    const same = current.filter((label) => label.mandate_version === inForce);
    if (current.length && !same.length) {
      return { kind: "stale", versions: [...new Set(current.map((label) => label.mandate_version))].sort((a, b) => a - b) };
    }
    const votes = Object.fromEntries(same.map((label) => [label.author, label.verdict]));
    const verdicts = new Set(Object.values(votes));
    if (verdicts.size === 0) return { kind: "unlabeled" };
    if (verdicts.size === 1) return { kind: "agreed", verdict: [...verdicts][0] };
    return { kind: "disputed", votes };
  }

  private addLabel(caseId: string, mandateId: string, verdict: S["Label"]["verdict"], rationale: string, author: string, supersedes?: string) {
    const mine = this.currentLabels(caseId, mandateId).find((label) => label.author === author);
    const label: S["Label"] = {
      id: this.next("label"),
      case_id: caseId,
      mandate_id: mandateId,
      mandate_version: mandateId === "ARQ-014" ? 3 : 2,
      verdict,
      rationale,
      author,
      created_at: this.now(),
      supersedes: supersedes ?? mine?.id ?? null,
    };
    this.labels.push(label);
    return label;
  }

  private newRun(id: string, requestedBy: string, detail: Partial<S["RunDetail"]>): FakeRun {
    const run: FakeRun = {
      requestedBy,
      events: [{ id: 1, run_id: id, at: this.now(), kind: "queued", node: null, detail: {} }],
      detail: {
        id,
        kind: "agent_run",
        source_run_id: null,
        mandate_id: null,
        agent_id: "solution_architect",
        workflow_id: null,
        parent_run_id: null,
        step_id: null,
        issue_key: "PSR-431",
        status: "queued",
        overall: null,
        error: null,
        created_at: this.now(),
        finished_at: null,
        payload_purged_at: null,
        attempts: 0,
        evaluation: null,
        snapshot: null,
        model_alias: null,
        prompt_version: null,
        usage: null,
        started_at: null,
        feedback: [],
        proposal_id: null,
        proposals: [],
        steps: null,
        ...detail,
      },
    };
    this.runs.set(id, run);
    return run;
  }

  /** Avaliação já concluída de `user`, com os achados do fixture (ou os dados). */
  addFinishedRun(id: string, user: string, findings?: S["Finding"][], agentId = "solution_architect"): void {
    const evaluation = fx.evaluation("PSR-431");
    if (findings) evaluation.findings = findings;
    const run = this.newRun(id, user, {
      agent_id: agentId,
      status: "succeeded",
      overall: evaluation.overall,
      evaluation,
      snapshot: fx.snapshot("PSR-431"),
      finished_at: this.now(),
    });
    this.runEvent(run, "succeeded");
  }

  /** Run de workflow de `user` em `status`, com os passos dados (os que faltam ficam
   * pending) e o que mais o teste disser. */
  addWorkflowRun(
    id: string,
    user: string,
    steps: Partial<S["StepProgress"]>[],
    detail: Partial<S["RunDetail"]> = {},
  ): void {
    const workflow = this.workflows[0];
    this.newRun(id, user, {
      kind: "workflow",
      agent_id: null,
      workflow_id: workflow.id,
      steps: workflow.steps.map((step, index) => ({
        id: step.id,
        agent_id: step.agent_id,
        status: "pending",
        ...steps[index],
      })),
      ...detail,
    });
  }

  /** Passo de workflow: o run filho que o passo `stepId` do workflow `parentId` criou. */
  addStepRun(id: string, user: string, parentId: string, stepId: string, detail: Partial<S["RunDetail"]> = {}): void {
    const step = this.runs.get(parentId)!.detail.steps!.find((item) => item.id === stepId)!;
    this.newRun(id, user, {
      agent_id: step.agent_id,
      parent_run_id: parentId,
      step_id: stepId,
      status: "running",
      attempts: 1,
      ...detail,
    });
  }

  /** Run de proposta que já abriu a proposta, com ela em `status` (e o run como a decisão o deixa). */
  addProposalRun(
    id: string,
    user: string,
    proposalFor: ProposalFor,
    status: S["FieldProposalDetail"]["status"],
  ): void {
    const proposalId = `prop-${id}`;
    const runStatus: RunStatus =
      status === "pending" ? "waiting" : status === "rejected" ? "cancelled" : status === "approved" ? "queued" : "succeeded";
    this.newRun(id, user, { ...this.proposalJob(proposalFor), status: runStatus, proposal_id: proposalId });
    this.proposals.set(
      proposalId,
      fx.proposal({
        id: proposalId,
        run_id: id,
        source_run_id: proposalFor.sourceRunId,
        mandate_id: proposalFor.mandateId,
        status,
        requested_by: fx.person(user),
      }),
    );
  }

  /** A varredura da retenção, como src/plataforma/retention.py: o run perde a cópia da issue, a
   * avaliação e os eventos; ficam o status, os passos, o modelo e o uso. */
  expireRun(id: string): void {
    const run = this.runs.get(id)!;
    run.events = [];
    run.detail = { ...run.detail, snapshot: null, evaluation: null, overall: null, payload_purged_at: this.now() };
  }

  /** A proposta perde o texto-base e, na de página, os anexos; ficam o payload e os hashes. */
  expireProposal(id: string): void {
    const proposal = this.proposals.get(id)!;
    const purged = { base_text: null, payload_purged_at: this.now() };
    this.proposals.set(
      id,
      proposal.kind === "page_publish" ? { ...proposal, ...purged, attachments: [] } : { ...proposal, ...purged },
    );
  }

  private expired(run: FakeRun): Response | null {
    const at = run.detail.payload_purged_at;
    if (!at) return null;
    return this.error(409, "payload_expired", `o conteúdo da execução ${run.detail.id} expirou pela retenção em ${at.slice(0, 10)}`);
  }

  /** Os pedidos de proposta feitos a partir dos achados de `sourceRunId`, como o RunDetail lista. */
  private proposalsOf(sourceRunId: string): S["FindingProposal"][] {
    return [...this.runs.values()].flatMap(({ detail }) =>
      detail.kind === "proposal" && detail.source_run_id === sourceRunId
        ? [
            {
              run_id: detail.id,
              mandate_id: detail.mandate_id!,
              run_status: detail.status,
              proposal_id: detail.proposal_id,
              status: detail.proposal_id ? (this.proposals.get(detail.proposal_id)?.status ?? null) : null,
            },
          ]
        : [],
    );
  }

  private proposalJob({ sourceRunId, mandateId }: ProposalFor): Partial<S["RunDetail"]> {
    return { kind: "proposal", source_run_id: sourceRunId, mandate_id: mandateId };
  }

  private runEvent(run: FakeRun, kind: S["RunEvent"]["kind"], node: string | null = null): void {
    run.events.push({ id: run.events.length + 1, run_id: run.detail.id, at: this.now(), kind, node, detail: {} });
  }

  /** Run de proposta: na fila, rodando, e esperando decisão com a proposta aberta. */
  private advanceProposalRun(run: FakeRun): void {
    if (run.detail.status === "queued") {
      this.runEvent(run, "started");
      this.runEvent(run, "node_finished", "load_base");
      run.detail = { ...run.detail, status: "running", started_at: this.now(), attempts: 1 };
    } else if (run.detail.status === "running") {
      const id = this.next("prop");
      this.proposals.set(
        id,
        fx.proposal({
          id,
          run_id: run.detail.id,
          source_run_id: run.detail.source_run_id!,
          mandate_id: run.detail.mandate_id!,
          requested_by: fx.person(run.requestedBy),
          created_at: this.now(),
        }),
      );
      this.runEvent(run, "node_finished", "open_proposal");
      this.runEvent(run, "waiting");
      run.detail = { ...run.detail, status: "waiting", proposal_id: id };
    }
  }

  /** Run de geração: na fila, lendo o contexto, e esperando decisão com a proposta de página. */
  private advanceGenerationRun(run: FakeRun): void {
    if (run.detail.status === "queued") {
      this.runEvent(run, "started");
      run.events.push({
        id: run.events.length + 1,
        run_id: run.detail.id,
        at: this.now(),
        kind: "node_finished",
        node: "load_context",
        detail: this.contextDetail,
      });
      run.detail = { ...run.detail, status: "running", started_at: this.now(), attempts: 1 };
    } else if (run.detail.status === "running") {
      const id = this.next("prop");
      this.proposals.set(
        id,
        fx.pageProposal({ id, run_id: run.detail.id, requested_by: fx.person(run.requestedBy), created_at: this.now() }),
      );
      for (const node of ["draft", "check_artifact", "review_rules", "open_proposal"]) this.runEvent(run, "node_finished", node);
      this.runEvent(run, "waiting");
      run.detail = { ...run.detail, status: "waiting", proposal_id: id };
    }
  }

  /** Run de workflow: o worker falso só o tira da fila e começa o primeiro passo; os testes
   * que olham os passos montam o run com addWorkflowRun. */
  private advanceWorkflowRun(run: FakeRun): void {
    if (run.detail.status !== "queued") return;
    this.runEvent(run, "started");
    const [first, ...rest] = run.detail.steps ?? [];
    run.detail = {
      ...run.detail,
      status: "running",
      started_at: this.now(),
      attempts: run.detail.attempts + 1,
      steps: first ? [{ ...first, status: "running" }, ...rest] : [],
    };
  }

  /** Depois da aprovação, o worker falso escreve: aprovada, escrevendo, `writeOutcome`. */
  private advanceProposal(id: string): void {
    const proposal = this.proposals.get(id);
    if (proposal?.status !== "approved" && proposal?.status !== "writing") return;
    const writing = proposal.status === "approved";
    const status = writing ? "writing" : this.writeOutcome.status;
    const published = proposal.kind === "page_publish" && status === "applied" ? { page_url: this.pageUrl } : {};
    this.proposals.set(id, {
      ...proposal,
      ...published,
      status,
      error_code: writing ? null : this.writeOutcome.error_code,
      applied_at: status === "applied" ? this.now() : null,
      events: [...proposal.events, this.proposalEvent(proposal, status, null)],
    });
  }

  private proposalEvent(
    proposal: ProposalDetail,
    kind: S["ProposalEventView"]["kind"],
    actor: S["Person"] | null,
  ): S["ProposalEventView"] {
    return { id: proposal.events.length + 1, proposal_id: proposal.id, at: this.now(), kind, actor, detail: {} };
  }

  // -- regras ---------------------------------------------------------------------

  private versionsOf(id: string): S["MandateRecord"][] {
    return this.mandateVersions.filter((record) => record.id === id).sort((a, b) => a.version - b.version);
  }

  /** Owners e quem criou a versão: quem edita e descarta o rascunho. */
  private keeps(record: S["MandateRecord"], user: string): boolean {
    return record.owners.includes(user) || record.created_by === user;
  }

  /** Quem criou a versão e quem tem evento `edited` nela: ninguém deles a aprova. */
  private authors(record: S["MandateRecord"]): Set<string> {
    const edits = this.mandateEvents.filter(
      (event) => event.mandate_id === record.id && event.version === record.version && event.kind === "edited",
    );
    return new Set([record.created_by, record.edited_by, ...edits.map((event) => event.actor)]);
  }

  private saveVersionAndEvent(
    record: S["MandateRecord"],
    actor: string,
    note: string | null = null,
    kind: S["MandateEvent"]["kind"] = record.status,
  ): void {
    const others = this.mandateVersions.filter((item) => !(item.id === record.id && item.version === record.version));
    this.mandateVersions = [...others, record].sort((a, b) => a.id.localeCompare(b.id) || a.version - b.version);
    this.mandateEvents.push({
      id: this.mandateEvents.length + 1,
      mandate_id: record.id,
      version: record.version,
      at: this.now(),
      kind,
      actor,
      note,
    });
  }

  private newVersion(
    id: string,
    version: number,
    actor: string,
    body: S["MandateRecord"]["body"],
    owners: string[],
    provenance: S["MandateRecord"]["provenance"],
  ): S["MandateRecord"] {
    this.seq += 1;
    return {
      id,
      version,
      status: "draft",
      body,
      owners,
      created_by: actor,
      edited_by: actor,
      approved_by: null,
      approved_at: null,
      superseded_by: null,
      review_note: null,
      provenance,
      created_at: this.now(),
      updated_at: this.now(),
    };
  }

  /** O que o submit exige: corpo completo, campos lógicos mapeados para o escopo e agentes do
   * registry. */
  private incomplete(record: S["MandateRecord"]): { code: string; message: string } | null {
    const missing = REQUIRED_BODY.filter((key) => {
      const value = record.body[key];
      return value === null || value === undefined || (Array.isArray(value) && value.length === 0);
    });
    if (missing.length) {
      return { code: "incomplete_mandate", message: `${record.id} v${record.version} incompleto: ${missing.join(", ")}` };
    }
    const projects = record.body.scope?.projects ?? null;
    const mapped = (field: string) => {
      const known = this.knownFields.find((item) => item.field === field);
      return !!known && (known.projects === null || projects === null || known.projects.some((p) => projects.includes(p)));
    };
    const reads = (agentId: string, field: string) => {
      const agent = this.agents.find((item) => item.id === agentId);
      return agent?.flow === "generation" ? agent.sections.includes(field) : mapped(field);
    };
    const unknown = (record.body.fields ?? []).filter(
      (field) => !(record.body.agents ?? []).every((agentId) => reads(agentId, field)),
    );
    if (unknown.length) {
      return {
        code: "unknown_field",
        message: `campo(s) lógico(s) sem mapeamento em jira_fields.toml para o escopo: ${unknown.join(", ")}`,
      };
    }
    const strangers = (record.body.agents ?? []).filter((id) => !this.agents.some((agent) => agent.id === id));
    if (strangers.length) {
      return { code: "unknown_agent", message: `${record.id}: agente(s) fora de agents/: ${strangers.join(", ")}` };
    }
    return null;
  }

  /** O assistente falso: a mensagem mais recente da pessoa que ele reconhece decide o rascunho. */
  private builderDraft(id: string, messages: S["Message"][]): S["DraftView"] {
    const asked = messages.filter((m) => m.role === "person").map((m) => m.text.toLowerCase()).reverse();
    const known = asked.find((text) => /workflow|slack|quebrad/.test(text)) ?? "";
    if (known.includes("slack")) return fx.builderIssueDraft();
    if (known.includes("quebrad")) return fx.builderBrokenDraft(id);
    if (known.includes("workflow")) return fx.builderDraft(id);
    return fx.builderClarify();
  }

  private builderAnswer(id: string, messages: S["Message"][], text: string): Pick<S["BuilderRequestView"], "messages" | "draft"> {
    const asked = [...messages, { role: "person" as const, text, at: this.now() }];
    const draft = this.builderDraft(id, asked);
    const answer = draft.message ?? "A resposta do assistente foi recusada e descartada.";
    return { draft, messages: [...asked, { role: "builder", text: answer, at: this.now() }] };
  }

  /** O worker falso: o pedido aprovado vira aberto (ou stale) na leitura seguinte. */
  private advanceBuilder(request: S["BuilderRequestView"]): void {
    if (request.status !== "approved" || this.frozen.has(request.id)) return;
    if (this.builderStale.has(request.id)) {
      Object.assign(request, { status: "stale" });
      return;
    }
    const issue = request.draft?.target === "issue";
    const number = this.builderRequests.size + 40;
    const link: S["GitHubLink"] = {
      kind: issue ? "issue" : "pull_request",
      number,
      url: `https://github.com/${fx.REPO}/${issue ? "issues" : "pull"}/${number}`,
      state: "open",
      checked_at: this.now(),
    };
    Object.assign(request, { status: "opened", link });
  }

  private advanceRun(id: string): void {
    const run = this.runs.get(id);
    if (!run || this.frozen.has(id)) return;
    if (run.detail.kind === "proposal") return this.advanceProposalRun(run);
    if (run.detail.kind === "generation") return this.advanceGenerationRun(run);
    if (run.detail.kind === "workflow") return this.advanceWorkflowRun(run);
    const order: RunStatus[] = ["queued", "running", "succeeded"];
    const at = order.indexOf(run.detail.status);
    if (at < 0 || at === order.length - 1) return;
    const status = order[at + 1];
    const event = (kind: S["RunEvent"]["kind"], node: string | null = null) => this.runEvent(run, kind, node);
    if (status === "running") {
      event("started");
      event("node_finished", "load_issue");
      run.detail = { ...run.detail, status, started_at: this.now(), attempts: 1 };
    } else {
      event("node_finished", "evaluate");
      event("succeeded");
      const evaluation = fx.evaluation(run.detail.issue_key);
      run.detail = {
        ...run.detail,
        status,
        overall: evaluation.overall,
        evaluation,
        snapshot: fx.snapshot(run.detail.issue_key),
        model_alias: "avaliacao-padrao",
        prompt_version: "v1",
        usage: { input_tokens: 1200, output_tokens: 300 },
        finished_at: this.now(),
      };
    }
  }

  private advanceEval(id: string): void {
    const run = this.evalRuns.get(id);
    if (!run) return;
    if (run.status === "queued") this.evalRuns.set(id, { ...run, status: "running", started_at: this.now() });
    if (run.status === "running") {
      const report = fx.evalReport(id);
      this.evalRuns.set(id, {
        ...run,
        status: "succeeded",
        finished_at: this.now(),
        gate_passed: report.metrics.gate.passed,
        cases_scored: report.metrics.cases_scored,
        report,
        pending: report.results.filter((result) => result.outcome === "excluded"),
        errors: report.results.filter((result) => !["correct", "excluded"].includes(result.outcome)),
      });
    }
  }

  handlers(): HttpHandler[] {
    type Ctx = { request: Request; params: Record<string, string | readonly string[] | undefined>; user: string; body: unknown };
    type Handle = (ctx: Ctx) => Response | Promise<Response>;
    const route = (method: "get" | "post" | "patch" | "delete", path: string, handle: Handle, open = false) =>
      http[method](`${API}${path}`, async ({ request, params }) => {
        const text = method === "get" ? "" : await request.clone().text();
        const body = text ? JSON.parse(text) : undefined;
        const url = new URL(request.url);
        const page = window.location.pathname + window.location.search;
        this.requests.push({ method: method.toUpperCase(), path: url.pathname, query: url.searchParams, headers: request.headers, body, page });
        const forced = this.failures.get(`${method.toUpperCase()} ${url.pathname}`)?.shift();
        if (forced) return this.error(forced.status, forced.code, forced.message);
        const user = request.headers.get("X-Dev-User") ?? "";
        if (!open && (!user || this.rejected.has(user))) {
          return this.error(401, "unauthenticated", "modo dev: envie o header X-Dev-User com o seu usuário");
        }
        return handle({ request, params: params as Ctx["params"], user, body });
      });
    const p = (ctx: Ctx, name: string) => String(ctx.params[name]);
    const q = (ctx: Ctx, name: string) => new URL(ctx.request.url).searchParams.get(name);
    const summary = (run: S["RunDetail"]): S["RunSummary"] => ({
      id: run.id,
      kind: run.kind,
      source_run_id: run.source_run_id,
      mandate_id: run.mandate_id,
      agent_id: run.agent_id,
      workflow_id: run.workflow_id,
      parent_run_id: run.parent_run_id,
      step_id: run.step_id,
      issue_key: run.issue_key,
      status: run.status,
      overall: run.overall,
      error: run.error,
      created_at: run.created_at,
      finished_at: run.finished_at,
      payload_purged_at: run.payload_purged_at,
    });
    const caseSummary = (item: S["Case"]): S["CaseSummary"] => ({
      id: item.id,
      suite_id: item.suite_id,
      issue_key: item.snapshot.issue_key,
      status: item.status,
      tags: item.tags ?? [],
      source: item.source,
      created_by: item.created_by,
      created_at: item.created_at,
    });
    const transitions: Record<string, Partial<Record<S["Case"]["status"], S["Case"]["status"]>>> = {
      accept: { proposed: "accepted" },
      reject: { proposed: "rejected" },
      retire: { accepted: "retired" },
    };

    return [
      route("get", "/auth/config", () => HttpResponse.json({ mode: "dev", oidc: null }), true),
      route("get", "/me", ({ user }) =>
        HttpResponse.json({ ...fx.person(user), subject: user, email: null, created_at: fx.T0 }),
      ),
      route("get", "/agents", () => HttpResponse.json(this.agents)),
      route("get", "/skills", () => HttpResponse.json(this.skills)),
      route("get", "/workflows", () => HttpResponse.json(this.workflows)),
      route("get", "/builder", () => HttpResponse.json(this.builderInfo)),
      route("get", "/builder/requests", ({ user }) =>
        HttpResponse.json(
          [...this.builderRequests.values()]
            .filter((request) => request.requested_by.id === fx.userId(user))
            .reverse()
            .map((request) => ({
              id: request.id,
              status: request.status,
              title: request.draft?.title ?? request.messages[0].text,
              link: request.link,
              created_at: request.created_at,
              updated_at: request.updated_at,
            })),
        ),
      ),
      route("post", "/builder/requests", (ctx) => {
        if (!this.builderInfo.available) return this.error(503, "builder_unavailable", `o Builder está indisponível: ${this.builderInfo.reason}`);
        const body = ctx.body as S["StartBuilder"];
        const keyed = `${ctx.user}:builder:${body.idempotency_key}`;
        const existing = this.keys.get(keyed);
        if (existing) return HttpResponse.json(this.builderRequests.get(existing), { status: 200 });
        const id = this.next("bld");
        const at = this.now();
        const request: S["BuilderRequestView"] = {
          id,
          status: "draft",
          requested_by: fx.person(ctx.user),
          ...this.builderAnswer(id, [], body.message),
          approved_by: null,
          approved_at: null,
          approved_hash: null,
          link: null,
          error_code: null,
          created_at: at,
          updated_at: at,
        };
        this.keys.set(keyed, id);
        this.builderRequests.set(id, request);
        return HttpResponse.json(request, { status: 201 });
      }),
      route("get", "/builder/requests/:requestId", (ctx) => {
        const request = this.builderRequests.get(p(ctx, "requestId"));
        if (!request || request.requested_by.id !== fx.userId(ctx.user)) return this.error(404, "not_found", "pedido não encontrado");
        this.advanceBuilder(request);
        return HttpResponse.json(request);
      }),
      route("post", "/builder/requests/:requestId/messages", (ctx) => {
        const request = this.builderRequests.get(p(ctx, "requestId"));
        if (!request || request.requested_by.id !== fx.userId(ctx.user)) return this.error(404, "not_found", "pedido não encontrado");
        if (request.status !== "draft" && request.status !== "stale") {
          return this.error(409, "invalid_transition", `pedido ao Builder em ${request.status} não aceita revise`);
        }
        const body = ctx.body as S["SayToBuilder"];
        Object.assign(request, { status: "draft", ...this.builderAnswer(request.id, request.messages, body.message), updated_at: this.now() });
        this.builderStale.delete(request.id);
        return HttpResponse.json(request);
      }),
      route("post", "/builder/requests/:requestId/approve", (ctx) => {
        const request = this.builderRequests.get(p(ctx, "requestId"));
        if (!request || request.requested_by.id !== fx.userId(ctx.user)) return this.error(404, "not_found", "pedido não encontrado");
        if (request.status !== "draft") return this.error(409, "invalid_transition", `pedido ao Builder em ${request.status} não aceita approve`);
        const shown = (ctx.body as S["ApproveBuilder"]).payload_hash;
        if (!request.draft?.payload_hash) return this.error(409, "not_approvable", "o rascunho não é aprovável");
        if (shown !== request.draft.payload_hash) return this.error(409, "diff_mismatch", "o rascunho mudou desde que foi exibido");
        Object.assign(request, {
          status: "approved",
          approved_by: fx.person(ctx.user),
          approved_at: this.now(),
          approved_hash: shown,
          updated_at: this.now(),
        });
        return HttpResponse.json(request);
      }),
      route("post", "/workflows/:workflowId/runs", (ctx) => {
        const workflowId = p(ctx, "workflowId");
        const workflow = this.workflows.find((item) => item.id === workflowId);
        if (!workflow) return this.error(404, "not_found", `workflow ${workflowId} não encontrado`);
        const body = ctx.body as S["CreateWorkflowRun"];
        if (!ISSUE_KEY.test(body.input.issue_key)) {
          return this.error(
            422,
            "validation_error",
            `body.input.issue_key: String should match pattern '${ISSUE_KEY.source}'`,
          );
        }
        const unknown = Object.keys(body.input.options_by_step ?? {}).filter(
          (stepId) => !workflow.steps.some((step) => step.id === stepId),
        );
        if (unknown.length) {
          return this.error(422, "validation_error", `o workflow ${workflowId} não tem o passo ${unknown.join(", ")}`);
        }
        const key = `${ctx.user}:workflow:${body.idempotency_key}`;
        const existing = this.keys.get(key);
        if (existing) {
          return HttpResponse.json({ run_id: existing, status: this.runs.get(existing)!.detail.status }, { status: 200 });
        }
        const id = `run-${this.runs.size + 1}`;
        this.keys.set(key, id);
        this.addWorkflowRun(id, ctx.user, [], { issue_key: body.input.issue_key });
        return HttpResponse.json({ run_id: id, status: "queued" }, { status: 202 });
      }),
      route("get", "/mandates", (ctx) => {
        const status = q(ctx, "status");
        const needle = (q(ctx, "q") ?? "").toLowerCase();
        const inForce = q(ctx, "in_force") === "true";
        const agent = q(ctx, "agent");
        const last = new Map<string, S["MandateRecord"]>();
        for (const record of this.mandateVersions) {
          if (!inForce || record.status === "approved") last.set(record.id, record);
        }
        return HttpResponse.json(
          [...last.values()].filter(
            (record) =>
              (!status || record.status === status) &&
              (!agent || (record.body.agents ?? []).includes(agent)) &&
              `${record.id} ${record.body.title}`.toLowerCase().includes(needle),
          ),
        );
      }),

      route("get", "/jira/fields", () => HttpResponse.json(this.knownFields)),
      route("get", "/mandates/:mandateId", (ctx) => {
        const id = p(ctx, "mandateId");
        const versions = this.versionsOf(id);
        if (!versions.length) return this.error(404, "not_found", `Mandate ${id} não encontrado`);
        return HttpResponse.json({ id, versions, events: this.mandateEvents.filter((event) => event.mandate_id === id) });
      }),
      route("get", "/mandates/:mandateId/diff", (ctx) => {
        const versions = this.versionsOf(p(ctx, "mandateId"));
        const pick = (name: string) => versions.find((record) => record.version === Number(q(ctx, name)));
        const [before, after] = [pick("from"), pick("to")];
        if (!before || !after) return this.error(404, "not_found", "versão não encontrada");
        const flat = (record: S["MandateRecord"]): Record<string, unknown> => ({ ...record.body, owners: record.owners });
        const [old, now] = [flat(before), flat(after)];
        return HttpResponse.json(
          Object.keys(old)
            .filter((field) => JSON.stringify(old[field] ?? null) !== JSON.stringify(now[field] ?? null))
            .map((field) => ({ field, before: old[field] ?? null, after: now[field] ?? null })),
        );
      }),
      route("post", "/mandates", (ctx) => {
        const { id, owners = [], ...body } = ctx.body as S["MandateCreate"];
        if (this.versionsOf(id).length) {
          return this.error(409, "domain_rule", `Mandate ${id} já existe; edite com um novo rascunho`);
        }
        const record = this.newVersion(id, 1, ctx.user, body, [...new Set([ctx.user, ...owners])], {
          kind: "manual",
          imported_by: ctx.user,
          imported_at: this.now(),
        });
        this.saveVersionAndEvent(record, ctx.user);
        return HttpResponse.json(record, { status: 201 });
      }),
      route("post", "/mandates/import", (ctx) => {
        const agent = q(ctx, "agent") ?? "solution_architect";
        if (!this.agents.some((item) => item.id === agent)) return this.error(404, "not_found", `agente ${agent} não encontrado`);
        const before = { versions: this.mandateVersions, events: [...this.mandateEvents] };
        const loaded: S["Loaded"][] = [];
        for (const prompt of ctx.body as S["RovoPrompt"][]) {
          const samePage = this.mandateVersions.filter(
            (record) => record.provenance.kind === "rovo" && record.provenance.confluence_url === prompt.confluence_url,
          );
          const seen = samePage.filter((record) => record.provenance.prompt === prompt.prompt).at(-1);
          if (seen) {
            loaded.push({ mandate_id: seen.id, version: seen.version, result: "unchanged" });
            continue;
          }
          const numbers = this.mandateVersions.flatMap((record) => /^ROVO-(\d+)$/.exec(record.id)?.[1] ?? []).map(Number);
          const id = prompt.id ?? samePage.at(-1)?.id ?? `ROVO-${Math.max(0, ...numbers) + 1}`;
          const versions = this.versionsOf(id);
          const open = versions.find((record) => OPEN.includes(record.status));
          if (open) {
            this.mandateVersions = before.versions;
            this.mandateEvents = before.events;
            return this.error(409, "open_draft_exists", `${id} já tem a v${open.version} em ${open.status}`);
          }
          const latest = versions.at(-1);
          const text = { title: prompt.page_title, text: prompt.prompt, source: prompt.confluence_url };
          const record = this.newVersion(
            id,
            (latest?.version ?? 0) + 1,
            ctx.user,
            latest ? { ...latest.body, ...text } : { ...text, agents: [agent], example: false },
            latest?.owners ?? [ctx.user],
            {
              kind: "rovo",
              confluence_url: prompt.confluence_url,
              page_title: prompt.page_title,
              prompt: prompt.prompt,
              prompt_hash: null,
              captured_at: prompt.captured_at,
              imported_by: ctx.user,
              imported_at: this.now(),
            },
          );
          this.saveVersionAndEvent(record, ctx.user, "importado do Rovo");
          loaded.push({ mandate_id: id, version: record.version, result: "created" });
        }
        return HttpResponse.json(loaded);
      }),
      route("post", "/mandates/:mandateId/draft", (ctx) => {
        const id = p(ctx, "mandateId");
        const versions = this.versionsOf(id);
        if (!versions.length) return this.error(404, "not_found", `Mandate ${id} não encontrado`);
        const open = versions.find((record) => OPEN.includes(record.status));
        if (open) return this.error(409, "open_draft_exists", `${id} já tem a v${open.version} em ${open.status}`);
        const base = versions.filter((record) => record.status === "approved" || record.status === "retired").at(-1);
        if (!base) return this.error(409, "domain_rule", `${id} não tem versão aprovada ou aposentada`);
        const record = this.newVersion(id, versions.at(-1)!.version + 1, ctx.user, base.body, base.owners, base.provenance);
        this.saveVersionAndEvent(record, ctx.user);
        return HttpResponse.json(record, { status: 201 });
      }),
      route("patch", "/mandates/:mandateId/versions/:version", (ctx) => {
        const id = p(ctx, "mandateId");
        const record = this.versionsOf(id).find((item) => item.version === Number(p(ctx, "version")));
        if (!record) return this.error(404, "not_found", "versão não encontrada");
        if (record.status !== "draft") {
          return this.error(409, "invalid_transition", `${id} v${record.version} está ${record.status}; só rascunho aceita edição`);
        }
        if (!this.keeps(record, ctx.user)) {
          return this.error(409, "not_owner", `${ctx.user} não é owner de ${id} nem criou a v${record.version}`);
        }
        const { owners, ...changes } = ctx.body as S["MandatePatch"];
        if (owners && !record.owners.includes(ctx.user)) return this.error(409, "not_owner", `${ctx.user} não é owner de ${id}`);
        this.seq += 1;
        const edited: S["MandateRecord"] = {
          ...record,
          body: { ...record.body, ...changes } as S["MandateRecord"]["body"],
          owners: owners ?? record.owners,
          edited_by: ctx.user,
          updated_at: this.now(),
        };
        this.saveVersionAndEvent(edited, ctx.user, null, "edited");
        return HttpResponse.json(edited);
      }),
      route("post", "/mandates/:mandateId/versions/:version/:action", (ctx) => {
        const id = p(ctx, "mandateId");
        const action = p(ctx, "action") as MandateAction;
        const versions = this.versionsOf(id);
        const record = versions.find((item) => item.version === Number(p(ctx, "version")));
        if (!record) return this.error(404, "not_found", "versão não encontrada");
        const status = MANDATE_MOVES[action]?.[record.status];
        if (!status) return this.error(409, "invalid_transition", `Mandate em ${record.status} não aceita ${action}`);
        if (OWNER_ONLY.includes(action) && !record.owners.includes(ctx.user)) {
          return this.error(409, "not_owner", `${ctx.user} não é owner de ${id} (owners: ${record.owners.join(", ")})`);
        }
        if (action === "discard" && !this.keeps(record, ctx.user)) {
          return this.error(409, "not_owner", `${ctx.user} não é owner de ${id} nem criou a v${record.version}`);
        }
        if (action === "approve" && this.authors(record).has(ctx.user)) {
          return this.error(409, "same_editor_cannot_approve", `${ctx.user} escreveu parte de ${id} v${record.version}`);
        }
        if (action === "approve" && (ctx.body as S["Decision"] | undefined)?.updated_at !== record.updated_at) {
          return this.error(409, "mandate_changed", `${id} v${record.version} mudou desde que foi exibida`);
        }
        if (action === "submit") {
          const problem = this.incomplete(record);
          if (problem) return this.error(409, problem.code, problem.message);
        }
        const note = (ctx.body as S["Decision"] | undefined)?.note ?? null;
        this.seq += 1;
        if (action === "approve") {
          for (const old of versions.filter((item) => item.status === "approved")) {
            this.saveVersionAndEvent(
              { ...old, status: "retired", superseded_by: record.version, updated_at: this.now() },
              ctx.user,
              `substituída pela v${record.version}`,
            );
          }
        }
        const decided: S["MandateRecord"] = {
          ...record,
          status,
          updated_at: this.now(),
          ...(action === "approve" ? { approved_by: ctx.user, approved_at: this.now() } : {}),
          ...(action === "approve" || action === "request-changes" ? { review_note: note } : {}),
        };
        this.saveVersionAndEvent(decided, ctx.user, note);
        return HttpResponse.json(decided);
      }),

      route("post", "/agents/:agentId/runs", (ctx) => {
        const agentId = p(ctx, "agentId");
        const agent = this.agents.find((item) => item.id === agentId);
        if (!agent) return this.error(404, "not_found", `agente ${agentId} não encontrado`);
        const body = ctx.body as S["CreateRun"];
        const key = `${ctx.user}:${body.idempotency_key}`;
        const existing = this.keys.get(key);
        if (existing) {
          return HttpResponse.json({ run_id: existing, status: this.runs.get(existing)!.detail.status }, { status: 200 });
        }
        const id = `run-${this.runs.size + 1}`;
        this.keys.set(key, id);
        const kind = agent.flow === "generation" ? "generation" : "agent_run";
        this.newRun(id, ctx.user, { kind, agent_id: agentId, issue_key: body.input.issue_key });
        return HttpResponse.json({ run_id: id, status: "queued" }, { status: 202 });
      }),
      route("post", "/runs/:runId/findings/:mandateId/proposals", (ctx) => {
        const source = this.runs.get(p(ctx, "runId"));
        if (!source || source.requestedBy !== ctx.user) return this.error(404, "not_found", "execução não encontrada");
        if (!this.agents.find((agent) => agent.id === source.detail.agent_id)?.proposals) {
          return this.error(409, "domain_rule", `o agente ${source.detail.agent_id} não propõe correção`);
        }
        const expired = this.expired(source);
        if (expired) return expired;
        const mandateId = p(ctx, "mandateId");
        const finding = source.detail.evaluation?.findings.find((item) => item.mandate_id === mandateId);
        if (!finding) return this.error(404, "not_found", `achado ${mandateId} não encontrado`);
        if (source.detail.status !== "succeeded" || finding.status !== "fail") {
          return this.error(409, "domain_rule", "só achado fail de execução concluída recebe proposta");
        }
        const key = `${ctx.user}:proposal:${(ctx.body as S["CreateProposal"]).idempotency_key}`;
        const live = this.proposalsOf(source.detail.id).find(
          (item) => item.mandate_id === mandateId && !["succeeded", "failed", "cancelled"].includes(item.run_status),
        );
        const existing = this.keys.get(key) ?? live?.run_id;
        if (existing) return HttpResponse.json({ run_id: existing, status: this.runs.get(existing)!.detail.status });
        const id = `run-${this.runs.size + 1}`;
        this.keys.set(key, id);
        this.newRun(id, ctx.user, {
          ...this.proposalJob({ sourceRunId: source.detail.id, mandateId }),
          agent_id: source.detail.agent_id,
          issue_key: source.detail.issue_key,
        });
        return HttpResponse.json({ run_id: id, status: "queued" }, { status: 202 });
      }),
      route("get", "/runs", (ctx) => {
        const status = q(ctx, "status");
        const items = [...this.runs.values()]
          .filter((run) => run.requestedBy === ctx.user && (!status || run.detail.status === status))
          .map((run) => summary(run.detail));
        return HttpResponse.json({ items, next_cursor: null });
      }),
      route("get", "/runs/:runId", (ctx) => {
        const run = this.runs.get(p(ctx, "runId"));
        if (!run || run.requestedBy !== ctx.user) return this.error(404, "not_found", "execução não encontrada");
        const current = run.detail;
        this.advanceRun(current.id);
        return HttpResponse.json({ ...current, proposals: this.proposalsOf(current.id) });
      }),
      route("get", "/runs/:runId/events", (ctx) => {
        const run = this.runs.get(p(ctx, "runId"));
        if (!run) return this.error(404, "not_found", "execução não encontrada");
        return HttpResponse.json(run.events);
      }),
      route("post", "/runs/:runId/cancel", (ctx) => {
        const run = this.runs.get(p(ctx, "runId"));
        if (!run) return this.error(404, "not_found", "execução não encontrada");
        if (run.detail.status !== "queued") return this.error(409, "domain_rule", "só execução na fila é cancelada");
        if (run.detail.kind === "workflow" && run.detail.attempts > 0) {
          return this.error(409, "domain_rule", "o workflow já começou e termina pelos passos");
        }
        run.detail = { ...run.detail, status: "cancelled", finished_at: this.now() };
        return HttpResponse.json({ run_id: run.detail.id, status: "cancelled" });
      }),
      route("post", "/runs/:runId/findings/:mandateId/feedback", (ctx) => {
        const run = this.runs.get(p(ctx, "runId"));
        if (!run) return this.error(404, "not_found", "execução não encontrada");
        const expired = this.expired(run);
        if (expired) return expired;
        const mandateId = p(ctx, "mandateId");
        const body = ctx.body as S["FeedbackRequest"];
        if (run.detail.feedback.some((item) => item.mandate_id === mandateId)) {
          return this.error(409, "feedback_exists", `você já deu feedback sobre ${mandateId} nesta execução`);
        }
        let caseId: string | null = null;
        if (!body.agree && body.suite_id) {
          caseId = this.next("case");
          this.addCase({
            id: caseId,
            suite_id: body.suite_id,
            snapshot: run.detail.snapshot!,
            source: { kind: "run_feedback", ref: run.detail.id },
            status: "proposed",
            created_by: ctx.user,
            created_at: this.now(),
          });
          this.addLabel(caseId, mandateId, body.verdict!, body.comment, ctx.user);
        }
        const feedback: S["FindingFeedback"] = {
          id: this.next("feedback"),
          run_id: run.detail.id,
          mandate_id: mandateId,
          user_id: "u-1",
          agree: body.agree,
          verdict: body.verdict ?? null,
          comment: body.comment,
          suite_id: body.suite_id ?? null,
          case_id: caseId,
          created_at: this.now(),
        };
        run.detail = { ...run.detail, feedback: [...run.detail.feedback, feedback] };
        return HttpResponse.json(feedback, { status: 201 });
      }),

      route("get", "/suites", () => HttpResponse.json([...this.suites.values()])),
      route("post", "/suites", (ctx) => {
        const body = ctx.body as S["SuiteCreate"];
        if (this.suites.has(body.id)) return this.error(409, "domain_rule", `suite ${body.id} já existe`);
        const ofAgent = this.mandateVersions.filter(
          (record) => record.status === "approved" && (record.body.agents ?? []).includes(body.agent_id),
        );
        const outside = body.mandate_ids.filter((id) => !ofAgent.some((record) => record.id === id));
        if (outside.length) {
          return this.error(
            409,
            "domain_rule",
            `Mandate(s) sem versão aprovada e vigente para o agente ${body.agent_id}: ${outside.join(", ")}`,
          );
        }
        const suite: S["Suite"] = { ...body, status: "draft" };
        this.suites.set(suite.id, suite);
        return HttpResponse.json(suite, { status: 201 });
      }),
      route("get", "/suites/:suiteId", (ctx) => {
        const suite = this.suites.get(p(ctx, "suiteId"));
        if (!suite) return this.error(404, "not_found", "suite não encontrada");
        const counts = { proposed: 0, accepted: 0, retired: 0, rejected: 0 };
        for (const item of this.cases.values()) if (item.suite_id === suite.id) counts[item.status] += 1;
        return HttpResponse.json({ suite, case_counts: counts });
      }),
      route("patch", "/suites/:suiteId", (ctx) => {
        const suite = this.suites.get(p(ctx, "suiteId"));
        if (!suite) return this.error(404, "not_found", "suite não encontrada");
        if (!this.owner(suite.id, ctx.user)) {
          return this.error(403, "permission_denied", `${ctx.user} não é owner da suite ${suite.id}`);
        }
        const patch = ctx.body as S["SuitePatch"];
        const updated: S["Suite"] = {
          ...suite,
          ...Object.fromEntries(Object.entries(patch).filter(([key, value]) => value !== null && key !== "thresholds")),
          thresholds: { ...suite.thresholds, ...(patch.thresholds as S["Thresholds"]) },
        };
        this.suites.set(suite.id, updated);
        return HttpResponse.json(updated);
      }),
      route("get", "/suites/:suiteId/cases", (ctx) => {
        const status = q(ctx, "status");
        const items = [...this.cases.values()]
          .filter((item) => item.suite_id === p(ctx, "suiteId") && (!status || item.status === status))
          .map(caseSummary);
        return HttpResponse.json({ items, next_cursor: null });
      }),
      route("get", "/cases/:caseId", (ctx) => {
        const item = this.cases.get(p(ctx, "caseId"));
        if (!item) return this.error(404, "not_found", "caso não encontrado");
        return HttpResponse.json({ case: item, labels: this.labels.filter((label) => label.case_id === item.id) });
      }),
      route("get", "/cases/:caseId/consensus", (ctx) => {
        const item = this.cases.get(p(ctx, "caseId"));
        if (!item) return this.error(404, "not_found", "caso não encontrado");
        const suite = this.suites.get(item.suite_id)!;
        const mandates = Object.fromEntries(suite.mandate_ids.map((id) => [id, this.consensus(item.id, id)]));
        return HttpResponse.json({ case_id: item.id, mandates });
      }),
      ...(["accept", "reject", "retire"] as const).map((event) =>
        route("post", `/cases/:caseId/${event}`, (ctx) => {
          const item = this.cases.get(p(ctx, "caseId"));
          if (!item) return this.error(404, "not_found", "caso não encontrado");
          if (!this.owner(item.suite_id, ctx.user)) {
            return this.error(403, "permission_denied", `${ctx.user} não é owner da suite ${item.suite_id}`);
          }
          const target = transitions[event][item.status];
          if (!target) return this.error(409, "domain_rule", `caso em ${item.status} não aceita ${event}`);
          const updated = { ...item, status: target };
          this.cases.set(item.id, updated);
          return HttpResponse.json(updated);
        }),
      ),
      route("post", "/cases/:caseId/labels", (ctx) => {
        const item = this.cases.get(p(ctx, "caseId"));
        if (!item) return this.error(404, "not_found", "caso não encontrado");
        const body = ctx.body as S["LabelCreate"];
        return HttpResponse.json(this.addLabel(item.id, body.mandate_id, body.verdict, body.rationale, ctx.user), {
          status: 201,
        });
      }),

      route("get", "/suites/:suiteId/critiques", (ctx) => {
        const status = q(ctx, "status");
        return HttpResponse.json(
          this.critiques
            .filter((item) => item.suite_id === p(ctx, "suiteId") && (!status || item.status === status))
            .map((item) => this.shown(item)),
        );
      }),
      route("get", "/critiques/:critiqueId", (ctx) => {
        const critique = this.critiques.find((item) => item.id === p(ctx, "critiqueId"));
        return critique ? HttpResponse.json(this.shown(critique)) : this.error(404, "not_found", "crítica não encontrada");
      }),
      route("post", "/critiques", (ctx) => {
        const body = ctx.body as S["CritiqueCreate"];
        const caseOf = (labelId: string) => this.labels.find((label) => label.id === labelId)?.case_id ?? "";
        const suiteId = {
          suite: body.target_id,
          case: this.cases.get(body.target_id)?.suite_id,
          label: this.cases.get(caseOf(body.target_id))?.suite_id,
          mandate: body.suite_id,
        }[body.target];
        if (!suiteId) return this.error(404, "not_found", "alvo não encontrado");
        const critique: Omit<S["Critique"], "case_id"> = {
          id: this.next("crit"),
          suite_id: suiteId,
          target: body.target,
          target_id: body.target_id,
          kind: body.kind,
          body: body.body,
          proposed_verdict: body.proposed_verdict ?? null,
          author: ctx.user,
          status: "open",
          resolution_note: null,
          resolved_by: null,
          created_at: this.now(),
          resolved_at: null,
        };
        this.critiques.push(critique);
        return HttpResponse.json(this.shown(critique), { status: 201 });
      }),
      route("post", "/critiques/:critiqueId/resolve", (ctx) => {
        const index = this.critiques.findIndex((item) => item.id === p(ctx, "critiqueId"));
        if (index < 0) return this.error(404, "not_found", "crítica não encontrada");
        const critique = this.critiques[index];
        if (!this.owner(critique.suite_id, ctx.user)) {
          return this.error(403, "permission_denied", `${ctx.user} não é owner da suite ${critique.suite_id}`);
        }
        const body = ctx.body as S["CritiqueResolve"];
        if (body.accept && critique.kind === "label_wrong" && critique.proposed_verdict && critique.target === "label") {
          const label = this.labels.find((item) => item.id === critique.target_id)!;
          this.addLabel(label.case_id, label.mandate_id, critique.proposed_verdict, `crítica aceita: ${body.note}`, ctx.user, label.id);
        }
        const resolved: Omit<S["Critique"], "case_id"> = {
          ...critique,
          status: body.accept ? "accepted" : "rejected",
          resolution_note: body.note,
          resolved_by: ctx.user,
          resolved_at: this.now(),
        };
        this.critiques[index] = resolved;
        return HttpResponse.json(this.shown(resolved));
      }),
      route("get", "/suites/:suiteId/agreement", (ctx) =>
        HttpResponse.json({
          suite_id: p(ctx, "suiteId"),
          mandates: this.suites.get(p(ctx, "suiteId"))!.mandate_ids.map((id) => ({
            mandate_id: id,
            cases_with_multiple_authors: 0,
            agreement_rate: null,
            disputed: [],
          })),
        }),
      ),

      route("post", "/suites/:suiteId/eval-runs", (ctx) => {
        const body = ctx.body as S["EvalRunRequest"];
        const key = `${ctx.user}:eval:${body.idempotency_key}`;
        const existing = this.keys.get(key);
        if (existing) return HttpResponse.json({ run_id: existing, status: this.evalRuns.get(existing)!.status });
        const id = `eval-${this.evalRuns.size + 1}`;
        this.keys.set(key, id);
        this.evalRuns.set(id, {
          id,
          suite_id: p(ctx, "suiteId"),
          status: "queued",
          error: null,
          created_at: this.now(),
          finished_at: null,
          gate_passed: null,
          cases_scored: null,
          started_at: null,
          report: null,
          pending: [],
          errors: [],
        });
        return HttpResponse.json({ run_id: id, status: "queued" }, { status: 202 });
      }),
      route("get", "/suites/:suiteId/eval-runs", (ctx) =>
        HttpResponse.json(
          [...this.evalRuns.values()]
            .filter((run) => run.suite_id === p(ctx, "suiteId"))
            .map((run) => ({
              id: run.id,
              suite_id: run.suite_id,
              status: run.status,
              error: run.error,
              created_at: run.created_at,
              finished_at: run.finished_at,
              gate_passed: run.gate_passed,
              cases_scored: run.cases_scored,
            })),
        ),
      ),
      route("get", "/eval-runs/:runId", (ctx) => {
        const run = this.evalRuns.get(p(ctx, "runId"));
        if (!run) return this.error(404, "not_found", "execução de gabarito não encontrada");
        this.advanceEval(run.id);
        return HttpResponse.json(run);
      }),

      route("get", "/jira/connection", () => HttpResponse.json(this.jira)),
      route("post", "/jira/callback", () => {
        this.jira = { status: "connected", account_id: null, cloud_id: "cloud-1", can_write: true, can_publish: true, updated_at: this.now() };
        return HttpResponse.json(this.jira);
      }),
      route("get", "/jira/connect", () =>
        HttpResponse.json({ authorization_url: "https://auth.atlassian.com/authorize?state=s" }),
      ),

      route("get", "/proposals", (ctx) => {
        const me = fx.userId(ctx.user);
        const status = q(ctx, "status");
        const mine = [...this.proposals.values()]
          .filter(
            (item) => (item.requested_by.id === me || item.decided_by?.id === me) && (!status || item.status === status),
          )
          .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id));
        const start = Number(q(ctx, "cursor") ?? 0);
        const end = start + Number(q(ctx, "limit") ?? 50);
        return HttpResponse.json({
          items: mine.slice(start, end).map((item) => ({
            id: item.id,
            run_id: item.run_id,
            kind: item.kind,
            issue_key: item.payload.issue_key,
            ...(item.kind === "field_update"
              ? { mandate_id: item.mandate_id, logical_field: item.payload.logical_field, field_name: item.field_name, title: null }
              : { mandate_id: null, logical_field: null, field_name: null, title: item.payload.title }),
            status: item.status,
            error_code: item.error_code,
            requested_by: item.requested_by,
            decided_by: item.decided_by,
            created_at: item.created_at,
            expires_at: item.expires_at,
          })),
          next_cursor: end < mine.length ? String(end) : null,
        });
      }),
      route("get", "/proposals/:proposalId", (ctx) => {
        const proposal = this.proposals.get(p(ctx, "proposalId"));
        if (!proposal) return this.error(404, "not_found", "proposta não encontrada");
        this.advanceProposal(proposal.id);
        return HttpResponse.json(proposal);
      }),
      route("post", "/proposals/:proposalId/approve", (ctx) => {
        const proposal = this.proposals.get(p(ctx, "proposalId"));
        if (!proposal) return this.error(404, "not_found", "proposta não encontrada");
        const connected = this.jira.status !== "not_connected";
        if (connected && proposal.kind === "field_update" && !this.jira.can_write) {
          return this.error(409, "jira_write_scope_missing", "reconecte o Jira para permitir escrita");
        }
        if (connected && proposal.kind === "page_publish" && !this.jira.can_publish) {
          return this.error(409, "confluence_scope_missing", "reconecte para permitir publicar no Confluence");
        }
        const me = fx.person(ctx.user);
        if (proposal.status === "pending" && Date.parse(proposal.expires_at) <= Date.parse(this.now())) {
          this.proposals.set(proposal.id, {
            ...proposal,
            status: "expired",
            events: [...proposal.events, this.proposalEvent(proposal, "expired", null)],
          });
        }
        const current = this.proposals.get(proposal.id)!;
        if (current.status === "expired") {
          return this.error(409, "proposal_expired", `a proposta venceu em ${current.expires_at}`);
        }
        if (current.status !== "pending") return this.error(409, "invalid_transition", `proposta em ${current.status}`);
        const shown = (ctx.body as S["ApproveProposal"]).payload_hash;
        if (shown !== current.payload_hash) {
          return this.error(409, "payload_mismatch", "o payload mudou desde que a proposta foi exibida");
        }
        const approved: ProposalDetail = {
          ...current,
          status: "approved",
          decided_by: me,
          decided_at: this.now(),
          approved_payload_hash: shown,
          events: [...current.events, this.proposalEvent(current, "approved", me)],
        };
        this.proposals.set(current.id, approved);
        return HttpResponse.json(approved);
      }),
      route("post", "/proposals/:proposalId/reject", (ctx) => {
        const proposal = this.proposals.get(p(ctx, "proposalId"));
        if (!proposal) return this.error(404, "not_found", "proposta não encontrada");
        if (proposal.status !== "pending") return this.error(409, "invalid_transition", `proposta em ${proposal.status}`);
        const me = fx.person(ctx.user);
        const rejected: ProposalDetail = {
          ...proposal,
          status: "rejected",
          decided_by: me,
          decided_at: this.now(),
          decision_note: (ctx.body as S["RejectProposal"]).note,
          events: [...proposal.events, this.proposalEvent(proposal, "rejected", me)],
        };
        this.proposals.set(proposal.id, rejected);
        return HttpResponse.json(rejected);
      }),
    ];
  }
}
