import { useState } from "react";
import { Link } from "react-router";
import { useRunList } from "../api/queries";
import type { RunStatus, RunSummary } from "../api/types";
import { JOB_KIND, RUN_STATUS, RUN_STATUSES } from "../domain/vocab";
import { SelectField } from "../ui/fields";
import { LoadMore, PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, VerdictBadge } from "../ui/status";
import { AgentNames } from "./RunAgentPage";

export function RunStatusBadge({ status }: { status: RunStatus }) {
  const term = RUN_STATUS[status];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

export function RunTable({ runs }: { runs: RunSummary[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">Issue</th>
            <th scope="col">Agente</th>
            <th scope="col">Tipo</th>
            <th scope="col">Status</th>
            <th scope="col">Veredito</th>
            <th scope="col">Pedida em</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.id}>
              <td>
                <Link to={`/execucoes/${run.id}`}>{run.issue_key}</Link>
              </td>
              <td>
                <AgentNames ids={[run.agent_id]} />
              </td>
              <td>
                {JOB_KIND[run.kind]}
                {run.mandate_id && ` · regra ${run.mandate_id}`}
              </td>
              <td>
                <RunStatusBadge status={run.status} />
              </td>
              <td>{run.overall ? <VerdictBadge verdict={run.overall} /> : "—"}</td>
              <td>
                <Time value={run.created_at} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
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
        subtitle="Avaliações, propostas de correção e gerações de artefato. Só você vê as suas execuções: elas usam a sua permissão na Atlassian."
        actions={
          <Link to="/executar" className="button">
            Executar agente
          </Link>
        }
      />
      <div className="filters">
        <SelectField
          label="Status"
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
      {runs.data && (items.length ? <RunTable runs={items} /> : <p className="muted">Nenhuma execução.</p>)}
      <LoadMore hasMore={runs.hasNextPage} loading={runs.isFetchingNextPage} onClick={() => runs.fetchNextPage()} />
    </>
  );
}
