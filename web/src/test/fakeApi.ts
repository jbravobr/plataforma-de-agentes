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

const API = "*/api/v1";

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
    updated_at: null,
  };
  requests: Recorded[] = [];

  suites = new Map<string, S["Suite"]>([[fx.SUITE_ID, fx.smokeSuite()]]);
  cases = new Map<string, S["Case"]>();
  labels: S["Label"][] = [];
  /** Como o servidor grava: sem case_id, que sai derivado em shown(). */
  critiques: Omit<S["Critique"], "case_id">[] = [];
  runs = new Map<string, FakeRun>();
  evalRuns = new Map<string, S["EvalRunDetail"]>();
  proposals = new Map<string, S["ProposalDetail"]>();
  /** Todas as versões de todas as regras, em ordem de id e versão. */
  mandateVersions: S["MandateRecord"][] = fx.mandates.map(fx.mandateRecord);
  /** Como a escrita do worker falso termina depois da aprovação. */
  writeOutcome: Pick<S["ProposalDetail"], "status" | "error_code"> = { status: "applied", error_code: null };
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
        issue_key: "PSR-431",
        status: "queued",
        overall: null,
        error: null,
        created_at: this.now(),
        finished_at: null,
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
        ...detail,
      },
    };
    this.runs.set(id, run);
    return run;
  }

  /** Avaliação já concluída de `user`, com os achados do fixture (ou os dados). */
  addFinishedRun(id: string, user: string, findings?: S["Finding"][]): void {
    const evaluation = fx.evaluation("PSR-431");
    if (findings) evaluation.findings = findings;
    const run = this.newRun(id, user, {
      status: "succeeded",
      overall: evaluation.overall,
      evaluation,
      snapshot: fx.snapshot("PSR-431"),
      finished_at: this.now(),
    });
    this.runEvent(run, "succeeded");
  }

  /** Run de proposta que já abriu a proposta, com ela em `status` (e o run como a decisão o deixa). */
  addProposalRun(
    id: string,
    user: string,
    proposalFor: ProposalFor,
    status: S["ProposalDetail"]["status"],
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

  /** Depois da aprovação, o worker falso escreve: aprovada, escrevendo, `writeOutcome`. */
  private advanceProposal(id: string): void {
    const proposal = this.proposals.get(id);
    if (proposal?.status !== "approved" && proposal?.status !== "writing") return;
    const writing = proposal.status === "approved";
    const status = writing ? "writing" : this.writeOutcome.status;
    this.proposals.set(id, {
      ...proposal,
      status,
      error_code: writing ? null : this.writeOutcome.error_code,
      applied_at: status === "applied" ? this.now() : null,
      events: [...proposal.events, this.proposalEvent(proposal, status, null)],
    });
  }

  private proposalEvent(
    proposal: S["ProposalDetail"],
    kind: S["ProposalEventView"]["kind"],
    actor: S["Person"] | null,
  ): S["ProposalEventView"] {
    return { id: proposal.events.length + 1, proposal_id: proposal.id, at: this.now(), kind, actor, detail: {} };
  }

  private advanceRun(id: string): void {
    const run = this.runs.get(id);
    if (!run) return;
    if (run.detail.kind === "proposal") return this.advanceProposalRun(run);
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
      issue_key: run.issue_key,
      status: run.status,
      overall: run.overall,
      error: run.error,
      created_at: run.created_at,
      finished_at: run.finished_at,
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
      route("get", "/agents", () => HttpResponse.json(fx.agents)),
      route("get", "/mandates", (ctx) => {
        const status = q(ctx, "status");
        const needle = (q(ctx, "q") ?? "").toLowerCase();
        const inForce = q(ctx, "in_force") === "true";
        const last = new Map<string, S["MandateRecord"]>();
        for (const record of this.mandateVersions) {
          if (!inForce || record.status === "approved") last.set(record.id, record);
        }
        return HttpResponse.json(
          [...last.values()].filter(
            (record) =>
              (!status || record.status === status) && `${record.id} ${record.body.title}`.toLowerCase().includes(needle),
          ),
        );
      }),

      route("post", "/agents/:agentId/runs", (ctx) => {
        const body = ctx.body as S["CreateRun"];
        const key = `${ctx.user}:${body.idempotency_key}`;
        const existing = this.keys.get(key);
        if (existing) {
          return HttpResponse.json({ run_id: existing, status: this.runs.get(existing)!.detail.status }, { status: 200 });
        }
        const id = `run-${this.runs.size + 1}`;
        this.keys.set(key, id);
        this.newRun(id, ctx.user, { agent_id: p(ctx, "agentId"), issue_key: body.input.issue_key });
        return HttpResponse.json({ run_id: id, status: "queued" }, { status: 202 });
      }),
      route("post", "/runs/:runId/findings/:mandateId/proposals", (ctx) => {
        const source = this.runs.get(p(ctx, "runId"));
        if (!source || source.requestedBy !== ctx.user) return this.error(404, "not_found", "execução não encontrada");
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
        run.detail = { ...run.detail, status: "cancelled", finished_at: this.now() };
        return HttpResponse.json({ run_id: run.detail.id, status: "cancelled" });
      }),
      route("post", "/runs/:runId/findings/:mandateId/feedback", (ctx) => {
        const run = this.runs.get(p(ctx, "runId"));
        if (!run) return this.error(404, "not_found", "execução não encontrada");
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
        this.jira = { status: "connected", account_id: null, cloud_id: "cloud-1", can_write: true, updated_at: this.now() };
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
          items: mine.slice(start, end).map(({ payload, ...item }) => ({
            id: item.id,
            run_id: item.run_id,
            issue_key: payload.issue_key,
            mandate_id: item.mandate_id,
            logical_field: payload.logical_field,
            field_name: item.field_name,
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
        if (this.jira.status !== "not_connected" && !this.jira.can_write) {
          return this.error(409, "jira_write_scope_missing", "reconecte o Jira para permitir escrita");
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
        const approved: S["ProposalDetail"] = {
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
        const rejected: S["ProposalDetail"] = {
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
