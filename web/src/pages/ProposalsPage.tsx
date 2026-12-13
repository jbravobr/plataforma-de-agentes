import { useState } from "react";
import { Link } from "react-router";
import { useProposalList } from "../api/queries";
import type { ProposalStatus, ProposalSummary } from "../api/types";
import { PROPOSAL_KIND, PROPOSAL_STATUS, PROPOSAL_STATUSES } from "../domain/vocab";
import { SelectField } from "../ui/fields";
import { LoadMore, PageHeader, Time, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading } from "../ui/status";
import { ProposalStatusBadge } from "./ProposalPage";

export function ProposalTable({ proposals }: { proposals: ProposalSummary[] }) {
  return (
    <div className="table-wrap">
      <table className="stack-mobile">
        <thead>
          <tr>
            <th scope="col">Issue</th>
            <th scope="col">Tipo</th>
            <th scope="col">Campo ou página</th>
            <th scope="col">Regra</th>
            <th scope="col">Situação</th>
            <th scope="col">Vence em</th>
          </tr>
        </thead>
        <tbody>
          {proposals.map((proposal) => (
            <tr key={proposal.id}>
              <td data-label="Issue">
                <Link to={`/propostas/${proposal.id}`}>{proposal.issue_key}</Link>
              </td>
              <td data-label="Tipo">{PROPOSAL_KIND[proposal.kind].label}</td>
              <td data-label="Campo ou página">{proposal.kind === "page_publish" ? proposal.title : proposal.field_name}</td>
              <td data-label="Regra">{proposal.mandate_id ?? "—"}</td>
              <td data-label="Situação">
                <ProposalStatusBadge kind={proposal.kind} status={proposal.status} />
              </td>
              <td data-label="Vence em">
                <Time value={proposal.expires_at} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ProposalsPage() {
  usePageTitle("Propostas");
  const [status, setStatus] = useState<ProposalStatus | null>(null);
  const proposals = useProposalList(status);
  const items = proposals.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <>
      <PageHeader
        title="Propostas"
        subtitle="As propostas que você pediu ou decidiu: correções de campo no Jira e publicações de página no Confluence. Nada é escrito sem aprovação."
      />
      <div className="filters">
        <SelectField
          label="Situação"
          value={status ?? ""}
          onChange={(event) => setStatus((event.target.value || null) as ProposalStatus | null)}
        >
          <option value="">Todos</option>
          {PROPOSAL_STATUSES.map((value) => (
            <option key={value} value={value}>
              {PROPOSAL_STATUS[value].label}
            </option>
          ))}
        </SelectField>
      </div>
      {proposals.isPending && <Loading />}
      {proposals.isError && <ErrorNotice error={proposals.error} />}
      {proposals.data &&
        (items.length ? <ProposalTable proposals={items} /> : <p className="muted">Nenhuma proposta.</p>)}
      <LoadMore
        hasMore={proposals.hasNextPage}
        loading={proposals.isFetchingNextPage}
        onClick={() => proposals.fetchNextPage()}
      />
    </>
  );
}
