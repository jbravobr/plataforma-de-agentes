import { useState } from "react";
import { Link } from "react-router";
import { useRunList } from "../api/queries";
import type { RunStatus, RunSummary } from "../api/types";
import { JOB_KIND, RUN_STATUS, RUN_STATUSES } from "../domain/vocab";
import { SelectField } from "../ui/fields";
import { StackTable, type Column } from "../ui/StackTable";
import { LoadMore, PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, VerdictBadge } from "../ui/status";
import { AgentNames } from "./RunAgentPage";
import { WorkflowName } from "./WorkflowRun";

export function RunStatusBadge({ status }: { status: RunStatus }) {
  const term = RUN_STATUS[status];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

function RunVerdict({ run }: { run: RunSummary }) {
  const evaluation = run.kind === "agent_run";
  if (run.overall) return <VerdictBadge verdict={run.overall} />;
  if (evaluation && run.payload_purged_at) return <span className="muted">expirado pela retenção</span>;
  return <>—</>;
}

function RunType({ run }: { run: RunSummary }) {
  return (
    <>
      {JOB_KIND[run.kind]}
      {run.workflow_id && (
        <>
          {" "}
          · <WorkflowName id={run.workflow_id} />
        </>
      )}
      {run.mandate_id && ` · regra ${run.mandate_id}`}
      {run.parent_run_id && (
        <>
          {" "}
          · passo {run.step_id} do{" "}
          <Link to={`/execucoes/${run.parent_run_id}`} aria-label={`Fluxo do passo ${run.step_id}`}>
            fluxo
          </Link>
        </>
      )}
    </>
  );
}

const RUN_COLUMNS: Column<RunSummary>[] = [
  { header: "Issue", cell: (run) => <Link to={`/execucoes/${run.id}`}>{run.issue_key}</Link> },
  { header: "Agente", cell: (run) => (run.agent_id ? <AgentNames ids={[run.agent_id]} /> : "—") },
  { header: "Tipo", cell: (run) => <RunType run={run} /> },
  { header: "Situação", cell: (run) => <RunStatusBadge status={run.status} /> },
  { header: "Veredito", cell: (run) => <RunVerdict run={run} /> },
  { header: "Pedida em", cell: (run) => <Time value={run.created_at} /> },
];

export function RunTable({ runs }: { runs: RunSummary[] }) {
  return <StackTable columns={RUN_COLUMNS} rows={runs} rowKey={(run) => run.id} />;
}

export function RunsPage() {
  usePageTitle("Execuções");
  const [status, setStatus] = useState<RunStatus | null>(null);
  const runs = useRunList(status);
  const items = runs.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <>
      <PageHeader
        title="Minhas execuções"
        subtitle="Avaliações, propostas de correção, gerações de artefato e fluxos; cada passo de um fluxo aparece também como execução própria. Só você vê as suas execuções: elas usam a sua permissão na Atlassian."
        actions={
          <>
            <Link to="/executar" className="button">
              Executar agente
            </Link>
            <Link to="/executar-workflow" className="button secondary">
              Executar fluxo
            </Link>
          </>
        }
      />
      <div className="filters">
        <SelectField
          label="Situação"
          value={status ?? ""}
          onChange={(event) => setStatus((event.target.value || null) as RunStatus | null)}
        >
          <option value="">Todos</option>
          {RUN_STATUSES.map((value) => (
            <option key={value} value={value}>
              {RUN_STATUS[value].label}
            </option>
          ))}
        </SelectField>
      </div>
      {runs.isPending && <Loading />}
      {runs.isError && <ErrorNotice error={runs.error} />}
      {runs.data &&
        (items.length ? (
          <RunTable runs={items} />
        ) : (
          <p className="empty">
            {status
              ? "Nenhuma execução nesta situação. Escolha Todos para ver as outras."
              : "Nenhuma execução ainda. Execute um fluxo ou um agente com um card do Jira."}
          </p>
        ))}
      <LoadMore hasMore={runs.hasNextPage} loading={runs.isFetchingNextPage} onClick={() => runs.fetchNextPage()} />
    </>
  );
}
