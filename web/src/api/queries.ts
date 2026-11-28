import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useApi } from "../app/context";
import { BUILDER_STATUS } from "../domain/builder";
import { backoff, usePolling } from "../domain/polling";
import { PROPOSAL_STATUS, RUN_STATUS, type Phase } from "../domain/vocab";
import { unwrap, unwrapCreated } from "./client";
import type {
  BuilderRequestView,
  BuilderStatus,
  CaseCreate,
  CaseStatus,
  CritiqueCreate,
  CritiqueStatus,
  FeedbackRequest,
  JiraCallback,
  MandateAction,
  MandateCreate,
  MandatePatch,
  MandateStatus,
  ProposalDetail,
  ProposalStatus,
  RovoPrompt,
  RunStatus,
  SuiteCreate,
  SuitePatch,
  Verdict,
} from "./types";
import type { CaseAction } from "../domain/vocab";

export const PAGE_SIZE = 20;

export const qk = {
  me: ["me"],
  agents: ["agents"],
  skills: ["skills"],
  workflows: ["workflows"],
  runs: ["runs"],
  runList: (status: RunStatus | null) => ["runs", "list", status],
  recentRuns: ["runs", "recent"],
  run: (id: string) => ["run", id],
  runEvents: (id: string, phase: Phase | undefined, attempts: number | undefined) => ["run", id, "events", phase, attempts],
  suites: ["suites"],
  suite: (id: string) => ["suite", id],
  cases: (suiteId: string, status: CaseStatus | null, tag: string | null) => [
    "suite",
    suiteId,
    "cases",
    status,
    tag,
  ],
  critiques: (suiteId: string, status: CritiqueStatus | null) => ["suite", suiteId, "critiques", status],
  critique: (id: string) => ["critique", id],
  agreement: (suiteId: string) => ["suite", suiteId, "agreement"],
  evalRuns: (suiteId: string) => ["suite", suiteId, "eval-runs"],
  case: (id: string) => ["case", id],
  consensus: (id: string) => ["case", id, "consensus"],
  evalRun: (id: string) => ["eval-run", id],
  mandates: ["mandates"],
  mandateList: (status: MandateStatus | null, q: string, agent: string | null) => ["mandates", "list", status, q, agent],
  mandatesInForce: ["mandates", "in-force"],
  mandate: (id: string) => ["mandates", "detail", id],
  mandateDiff: (id: string, from: number, to: number) => ["mandates", "diff", id, from, to],
  knownFields: ["jira", "fields"],
  jira: ["jira", "connection"],
  proposals: ["proposals"],
  proposalList: (status: ProposalStatus | null) => ["proposals", "list", status],
  pendingProposals: ["proposals", "pending"],
  proposal: (id: string) => ["proposal", id],
  builderInfo: ["builder", "info"],
  builderRequests: ["builder", "requests"],
  builderRequest: (id: string) => ["builder", "request", id],
} as const;

const phase = (status: RunStatus | undefined) => (status === undefined ? undefined : RUN_STATUS[status].phase);
const active = (status: RunStatus | undefined) => phase(status) === "active";

// -- identidade e catálogo ----------------------------------------------------

export function useMe() {
  const api = useApi();
  return useQuery({ queryKey: qk.me, queryFn: () => unwrap(api.GET("/api/v1/me")), staleTime: Infinity });
}

export function useAgents() {
  const api = useApi();
  return useQuery({ queryKey: qk.agents, queryFn: () => unwrap(api.GET("/api/v1/agents")), staleTime: Infinity });
}

/** Skills e roteadores do registro: só mudam com um deploy. */
export function useSkills() {
  const api = useApi();
  return useQuery({ queryKey: qk.skills, queryFn: () => unwrap(api.GET("/api/v1/skills")), staleTime: Infinity });
}

/** Os workflows de workflows/*.toml: só mudam com um deploy. */
export function useWorkflows() {
  const api = useApi();
  return useQuery({
    queryKey: qk.workflows,
    queryFn: () => unwrap(api.GET("/api/v1/workflows")),
    staleTime: Infinity,
  });
}

export function useMandateList(status: MandateStatus | null, q: string, agent: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: qk.mandateList(status, q, agent),
    queryFn: () => unwrap(api.GET("/api/v1/mandates", { params: { query: { status, q: q || null, agent } } })),
    placeholderData: keepPreviousData,
  });
}

/** A versão em vigor de cada regra, a que avaliações e gabaritos usam, mesmo com um rascunho
 * aberto depois dela. */
export function useMandatesInForce() {
  const api = useApi();
  return useQuery({
    queryKey: qk.mandatesInForce,
    queryFn: () => unwrap(api.GET("/api/v1/mandates", { params: { query: { in_force: true } } })),
  });
}

// -- execuções ----------------------------------------------------------------

export function useRunList(status: RunStatus | null) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: qk.runList(status),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/runs", {
          params: { query: { status, cursor: pageParam, limit: PAGE_SIZE } },
        }),
      ),
    getNextPageParam: (page) => page.next_cursor,
  });
}

export function useRecentRuns(limit = 5) {
  const api = useApi();
  return useQuery({
    queryKey: qk.recentRuns,
    queryFn: () => unwrap(api.GET("/api/v1/runs", { params: { query: { limit } } })),
  });
}

export function useRun(id: string) {
  const api = useApi();
  const polling = usePolling();
  return useQuery({
    queryKey: qk.run(id),
    queryFn: () => unwrap(api.GET("/api/v1/runs/{run_id}", { params: { path: { run_id: id } } })),
    refetchInterval: (query) => {
      const run = query.state.data;
      if (active(run?.status)) return backoff(polling, query.state.dataUpdateCount);
      return run?.kind === "workflow" && run.status === "waiting" ? polling.waitingMs : false;
    },
  });
}

/** Eventos acompanham o polling da execução; quando ela para (espera uma decisão ou termina),
 * a chave muda e a linha do tempo é lida uma última vez. */
/** `attempts` entra na chave: o workflow que sai de uma espera e cai em outra entre duas consultas
 * fica na mesma fase, e só a tentativa nova diz que a linha do tempo andou. */
export function useRunEvents(id: string, status: RunStatus | undefined, attempts?: number) {
  const api = useApi();
  const polling = usePolling();
  return useQuery({
    queryKey: qk.runEvents(id, phase(status), attempts),
    queryFn: () => unwrap(api.GET("/api/v1/runs/{run_id}/events", { params: { path: { run_id: id } } })),
    enabled: status !== undefined,
    placeholderData: keepPreviousData,
    refetchInterval: active(status) ? (query) => backoff(polling, query.state.dataUpdateCount) : false,
  });
}

export function useCreateRun() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: {
      agentId: string;
      issueKey: string;
      /** Só para agente que declara opções no `input_schema`. */
      options?: Record<string, string[]>;
      idempotencyKey: string;
    }) =>
      unwrapCreated(
        api.POST("/api/v1/agents/{agent_id}/runs", {
          params: { path: { agent_id: request.agentId } },
          body: {
            input: { issue_key: request.issueKey, ...(request.options && { options: request.options }) },
            idempotency_key: request.idempotencyKey,
          },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.runs }),
  });
}

export function useCreateWorkflowRun() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: {
      workflowId: string;
      issueKey: string;
      /** Por passo, só as opções que trocam as do TOML. */
      optionsByStep: Record<string, Record<string, string[]>>;
      idempotencyKey: string;
    }) =>
      unwrapCreated(
        api.POST("/api/v1/workflows/{workflow_id}/runs", {
          params: { path: { workflow_id: request.workflowId } },
          body: {
            input: { issue_key: request.issueKey, options_by_step: request.optionsByStep },
            idempotency_key: request.idempotencyKey,
          },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.runs }),
  });
}

export function useCancelRun(id: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/runs/{run_id}/cancel", { params: { path: { run_id: id } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.run(id) }),
  });
}

export function useGiveFeedback(runId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ mandateId, body }: { mandateId: string; body: FeedbackRequest }) =>
      unwrap(
        api.POST("/api/v1/runs/{run_id}/findings/{mandate_id}/feedback", {
          params: { path: { run_id: runId, mandate_id: mandateId } },
          body,
        }),
      ),
    onSettled: (feedback) => {
      void client.invalidateQueries({ queryKey: qk.run(runId) });
      if (feedback?.suite_id) void client.invalidateQueries({ queryKey: qk.suite(feedback.suite_id) });
    },
  });
}

// -- gabaritos: configurar ------------------------------------------------------

export function useSuites() {
  const api = useApi();
  return useQuery({ queryKey: qk.suites, queryFn: () => unwrap(api.GET("/api/v1/suites")) });
}

export function useSuite(id: string | undefined) {
  const api = useApi();
  return useQuery({
    queryKey: qk.suite(id ?? ""),
    queryFn: () => unwrap(api.GET("/api/v1/suites/{suite_id}", { params: { path: { suite_id: id ?? "" } } })),
    enabled: id !== undefined,
  });
}

export function useCreateSuite() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SuiteCreate) => unwrap(api.POST("/api/v1/suites", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.suites }),
  });
}

export function useUpdateSuite(id: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SuitePatch) =>
      unwrap(api.PATCH("/api/v1/suites/{suite_id}", { params: { path: { suite_id: id } }, body })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.suite(id) });
      void client.invalidateQueries({ queryKey: qk.suites });
    },
  });
}

// -- gabaritos: incrementar -----------------------------------------------------

export function useCaseList(suiteId: string, status: CaseStatus | null, tag: string | null) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: qk.cases(suiteId, status, tag),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/suites/{suite_id}/cases", {
          params: {
            path: { suite_id: suiteId },
            query: { status, tag: tag || null, cursor: pageParam, limit: PAGE_SIZE },
          },
        }),
      ),
    getNextPageParam: (page) => page.next_cursor,
  });
}

/** Primeira página de casos num status, para o painel. */
export function caseQuery(api: ReturnType<typeof useApi>, suiteId: string, status: CaseStatus) {
  return {
    queryKey: [...qk.cases(suiteId, status, null), "first"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/suites/{suite_id}/cases", {
          params: { path: { suite_id: suiteId }, query: { status, limit: PAGE_SIZE } },
        }),
      ),
  };
}

export function useAddCase(suiteId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: CaseCreate) =>
      unwrap(api.POST("/api/v1/suites/{suite_id}/cases", { params: { path: { suite_id: suiteId } }, body })),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.suite(suiteId) }),
  });
}

export function useCase(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: qk.case(id),
    queryFn: () => unwrap(api.GET("/api/v1/cases/{case_id}", { params: { path: { case_id: id } } })),
  });
}

export function useConsensus(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: qk.consensus(id),
    queryFn: () => unwrap(api.GET("/api/v1/cases/{case_id}/consensus", { params: { path: { case_id: id } } })),
  });
}

const CASE_ACTION_PATH = {
  accept: "/api/v1/cases/{case_id}/accept",
  reject: "/api/v1/cases/{case_id}/reject",
  retire: "/api/v1/cases/{case_id}/retire",
} as const;

export function useCaseAction(caseId: string, suiteId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (action: CaseAction) =>
      unwrap(api.POST(CASE_ACTION_PATH[action], { params: { path: { case_id: caseId } } })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.case(caseId) });
      void client.invalidateQueries({ queryKey: qk.suite(suiteId) });
    },
  });
}

export function useAddLabel(caseId: string, suiteId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { mandate_id: string; verdict: Verdict; rationale: string }) =>
      unwrap(api.POST("/api/v1/cases/{case_id}/labels", { params: { path: { case_id: caseId } }, body })),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: qk.case(caseId) });
      void client.invalidateQueries({ queryKey: qk.agreement(suiteId) });
    },
  });
}

// -- gabaritos: criticar --------------------------------------------------------

export function useCritiques(suiteId: string | undefined, status: CritiqueStatus | null) {
  const api = useApi();
  return useQuery({ ...critiqueQuery(api, suiteId ?? "", status), enabled: suiteId !== undefined });
}

export function critiqueQuery(api: ReturnType<typeof useApi>, suiteId: string, status: CritiqueStatus | null) {
  return {
    queryKey: qk.critiques(suiteId, status),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/suites/{suite_id}/critiques", {
          params: { path: { suite_id: suiteId }, query: { status } },
        }),
      ),
  };
}

export function useCritique(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: qk.critique(id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/critiques/{critique_id}", { params: { path: { critique_id: id } } })),
  });
}

export function useOpenCritique(suiteId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: CritiqueCreate) => unwrap(api.POST("/api/v1/critiques", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.suite(suiteId) }),
  });
}

export function useResolveCritique(suiteId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, accept, note }: { id: string; accept: boolean; note: string }) =>
      unwrap(
        api.POST("/api/v1/critiques/{critique_id}/resolve", {
          params: { path: { critique_id: id } },
          body: { accept, note },
        }),
      ),
    onSuccess: (resolved) => {
      client.setQueryData(qk.critique(resolved.id), resolved);
      void client.invalidateQueries({ queryKey: qk.suite(suiteId) });
      void client.invalidateQueries({ queryKey: ["case"] });
    },
  });
}

// -- gabaritos: medir -----------------------------------------------------------

export function useAgreement(suiteId: string) {
  const api = useApi();
  return useQuery({
    queryKey: qk.agreement(suiteId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/suites/{suite_id}/agreement", { params: { path: { suite_id: suiteId } } })),
  });
}

export function useEvalRuns(suiteId: string) {
  const api = useApi();
  const polling = usePolling();
  return useQuery({
    queryKey: qk.evalRuns(suiteId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/suites/{suite_id}/eval-runs", { params: { path: { suite_id: suiteId } } })),
    refetchInterval: (query) =>
      query.state.data?.some((run) => active(run.status))
        ? backoff(polling, query.state.dataUpdateCount)
        : false,
  });
}

export function useEvalRun(id: string) {
  const api = useApi();
  const polling = usePolling();
  return useQuery({
    queryKey: qk.evalRun(id),
    queryFn: () => unwrap(api.GET("/api/v1/eval-runs/{run_id}", { params: { path: { run_id: id } } })),
    refetchInterval: (query) =>
      active(query.state.data?.status) ? backoff(polling, query.state.dataUpdateCount) : false,
  });
}

export function useRequestEval(suiteId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (idempotencyKey: string) =>
      unwrapCreated(
        api.POST("/api/v1/suites/{suite_id}/eval-runs", {
          params: { path: { suite_id: suiteId } },
          body: { idempotency_key: idempotencyKey },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.evalRuns(suiteId) }),
  });
}

// -- Jira -----------------------------------------------------------------------

export function useJiraConnection() {
  const api = useApi();
  return useQuery({
    queryKey: qk.jira,
    queryFn: () => unwrap(api.GET("/api/v1/jira/connection")),
    retry: false,
  });
}

export function useJiraConnect() {
  const api = useApi();
  return useMutation({ mutationFn: () => unwrap(api.GET("/api/v1/jira/connect")) });
}

export function useJiraCallback() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: JiraCallback) => unwrap(api.POST("/api/v1/jira/callback", { body })),
    onSuccess: (status) => client.setQueryData(qk.jira, status),
  });
}

export function useJiraDisconnect() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/jira/connection")),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.jira }),
  });
}

// -- propostas ------------------------------------------------------------------

export function useRequestProposal(runId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ mandateId, idempotencyKey }: { mandateId: string; idempotencyKey: string }) =>
      unwrapCreated(
        api.POST("/api/v1/runs/{run_id}/findings/{mandate_id}/proposals", {
          params: { path: { run_id: runId, mandate_id: mandateId } },
          body: { idempotency_key: idempotencyKey },
        }),
      ),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: qk.runs });
      void client.invalidateQueries({ queryKey: qk.run(runId) });
    },
  });
}

export function useProposalList(status: ProposalStatus | null) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: qk.proposalList(status),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/proposals", {
          params: { query: { status, cursor: pageParam, limit: PAGE_SIZE } },
        }),
      ),
    getNextPageParam: (page) => page.next_cursor,
  });
}

/** Pendentes da lista "pedidas ou decididas por mim": pendente ninguém decidiu, então são as
 * que eu pedi. */
export function usePendingProposals() {
  const api = useApi();
  return useQuery({
    queryKey: qk.pendingProposals,
    queryFn: () =>
      unwrap(api.GET("/api/v1/proposals", { params: { query: { status: "pending", limit: PAGE_SIZE } } })),
  });
}

/** Consulta de novo só enquanto o worker trabalha (aprovada ou escrevendo); pendente espera
 * uma pessoa e final não muda. */
export function useProposal(id: string) {
  const api = useApi();
  const polling = usePolling();
  return useQuery({
    queryKey: qk.proposal(id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/proposals/{proposal_id}", { params: { path: { proposal_id: id } } })),
    refetchInterval: (query) =>
      query.state.data && PROPOSAL_STATUS[query.state.data.status].phase === "active"
        ? backoff(polling, query.state.dataUpdateCount)
        : false,
  });
}

/** Aprovar e rejeitar: sucesso troca a proposta no cache; erro (409) relê a proposta, que pode
 * ter mudado de conteúdo ou de status. */
function useDecision<V>(id: string, decide: (value: V) => Promise<ProposalDetail>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: decide,
    onSuccess: (proposal) => client.setQueryData(qk.proposal(id), proposal),
    onError: () => client.invalidateQueries({ queryKey: qk.proposal(id) }),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: qk.proposals });
      void client.invalidateQueries({ queryKey: qk.runs });
    },
  });
}

export function useApproveProposal(id: string) {
  const api = useApi();
  return useDecision(id, (payloadHash: string) =>
    unwrap(
      api.POST("/api/v1/proposals/{proposal_id}/approve", {
        params: { path: { proposal_id: id } },
        body: { payload_hash: payloadHash },
      }),
    ),
  );
}

export function useRejectProposal(id: string) {
  const api = useApi();
  return useDecision(id, (note: string) =>
    unwrap(
      api.POST("/api/v1/proposals/{proposal_id}/reject", { params: { path: { proposal_id: id } }, body: { note } }),
    ),
  );
}

// -- regras (Mandates) ------------------------------------------------------------

export function useMandate(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: qk.mandate(id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/mandates/{mandate_id}", { params: { path: { mandate_id: id } } })),
  });
}

export function useMandateDiff(id: string, from: number, to: number) {
  const api = useApi();
  return useQuery({
    queryKey: qk.mandateDiff(id, from, to),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/mandates/{mandate_id}/diff", {
          params: { path: { mandate_id: id }, query: { from, to } },
        }),
      ),
    enabled: from !== to,
  });
}

/** Os campos lógicos de config/jira_fields.toml: só mudam com um deploy. */
export function useKnownFields() {
  const api = useApi();
  return useQuery({
    queryKey: qk.knownFields,
    queryFn: () => unwrap(api.GET("/api/v1/jira/fields")),
    staleTime: Infinity,
  });
}

/** Toda escrita em regra relê as listas e o detail, inclusive quando a API recusa: um 409 quer
 * dizer que a tela mostrava um estado velho. */
function useMandateWrite<V, D>(write: (value: V) => Promise<D>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: write,
    onSettled: () => client.invalidateQueries({ queryKey: qk.mandates }),
  });
}

export function useCreateMandate() {
  const api = useApi();
  return useMandateWrite((body: MandateCreate) => unwrap(api.POST("/api/v1/mandates", { body })));
}

/** Regra nova nasce valendo para `agent`; versão nova de uma regra já importada mantém os
 * agentes dela. */
export function useImportRovo() {
  const api = useApi();
  return useMandateWrite(({ prompts, agent }: { prompts: RovoPrompt[]; agent: string }) =>
    unwrap(api.POST("/api/v1/mandates/import", { params: { query: { agent } }, body: prompts })),
  );
}

export function useNewDraft(id: string) {
  const api = useApi();
  return useMandateWrite(() =>
    unwrap(api.POST("/api/v1/mandates/{mandate_id}/draft", { params: { path: { mandate_id: id } } })),
  );
}

export function useEditDraft(id: string, version: number) {
  const api = useApi();
  return useMandateWrite((body: MandatePatch) =>
    unwrap(
      api.PATCH("/api/v1/mandates/{mandate_id}/versions/{version}", {
        params: { path: { mandate_id: id, version } },
        body,
      }),
    ),
  );
}

/** `updatedAt`: o da versão que a tela mostra. Aprovar vale só para essa versão; se ela mudou
 * depois, a API recusa com 409 mandate_changed. */
export function useMandateDecision(id: string, version: number) {
  const api = useApi();
  return useMandateWrite(
    ({ action, note, updatedAt }: { action: MandateAction; note?: string; updatedAt: string }) =>
      unwrap(
        api.POST("/api/v1/mandates/{mandate_id}/versions/{version}/{action}", {
          params: { path: { mandate_id: id, version, action } },
          body: { note: note || null, updated_at: updatedAt },
        }),
      ),
  );
}

// -- Builder ------------------------------------------------------------------------

const BUILDER_ACTIVE = (status: BuilderStatus | undefined) =>
  status !== undefined && BUILDER_STATUS[status].phase === "active";

/** Se o Builder está disponível neste ambiente; só muda com um deploy. */
export function useBuilderInfo() {
  const api = useApi();
  return useQuery({ queryKey: qk.builderInfo, queryFn: () => unwrap(api.GET("/api/v1/builder")), staleTime: Infinity });
}

export function useBuilderRequests() {
  const api = useApi();
  return useQuery({ queryKey: qk.builderRequests, queryFn: () => unwrap(api.GET("/api/v1/builder/requests")) });
}

/** O pedido; consulta de novo enquanto o worker abre o PR ou a issue. Cada leitura de um pedido
 * aberto lê o estado do PR no GitHub. */
export function useBuilderRequest(id: string) {
  const api = useApi();
  const polling = usePolling();
  return useQuery({
    queryKey: qk.builderRequest(id),
    queryFn: () =>
      unwrap(api.GET("/api/v1/builder/requests/{request_id}", { params: { path: { request_id: id } } })),
    refetchInterval: (query) =>
      BUILDER_ACTIVE(query.state.data?.status) ? backoff(polling, query.state.dataUpdateCount) : false,
  });
}

export function useStartBuilder() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: { message: string; idempotencyKey: string }) =>
      unwrap(
        api.POST("/api/v1/builder/requests", {
          body: { message: request.message, idempotency_key: request.idempotencyKey },
        }),
      ),
    onSuccess: (request) => {
      client.setQueryData(qk.builderRequest(request.id), request);
      return client.invalidateQueries({ queryKey: qk.builderRequests });
    },
  });
}

function useBuilderChange<V>(id: string, call: (value: V) => Promise<BuilderRequestView>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: call,
    onSuccess: (request) => {
      client.setQueryData(qk.builderRequest(id), request);
      return client.invalidateQueries({ queryKey: qk.builderRequests });
    },
  });
}

export function useSayToBuilder(id: string) {
  const api = useApi();
  return useBuilderChange(id, (message: string) =>
    unwrap(
      api.POST("/api/v1/builder/requests/{request_id}/messages", {
        params: { path: { request_id: id } },
        body: { message },
      }),
    ),
  );
}

/** Aprova com o hash que a tela mostrou; a API recusa (diff_mismatch) se o rascunho mudou. */
export function useApproveBuilder(id: string) {
  const api = useApi();
  return useBuilderChange(id, (payloadHash: string) =>
    unwrap(
      api.POST("/api/v1/builder/requests/{request_id}/approve", {
        params: { path: { request_id: id } },
        body: { payload_hash: payloadHash },
      }),
    ),
  );
}
