import { useQueries } from "@tanstack/react-query";
import { Link } from "react-router";
import { caseQuery, critiqueQuery, useMe, usePendingProposals, useRecentRuns, useSuites } from "../api/queries";
import { useApi } from "../app/context";
import { isOwner } from "../domain/roles";
import { CRITIQUE_KIND, CRITIQUE_TARGET, PROPOSAL_KIND, fieldLabel } from "../domain/vocab";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading } from "../ui/status";
import { RunTable } from "./RunsPage";

export function DashboardPage() {
  usePageTitle("Início");
  const api = useApi();
  const me = useMe();
  const runs = useRecentRuns();
  const pending = usePendingProposals();
  const suites = useSuites();
  const mine = (suites.data ?? []).filter((suite) => isOwner(suite, me.data?.subject));
  const critiques = useQueries({ queries: mine.map((suite) => critiqueQuery(api, suite.id, "open")) });
  const proposed = useQueries({ queries: mine.map((suite) => caseQuery(api, suite.id, "proposed")) });

  const openCritiques = mine.flatMap((suite, index) =>
    (critiques[index]?.data ?? []).map((critique) => ({ suite, critique })),
  );
  const proposedCases = mine.flatMap((suite, index) =>
    (proposed[index]?.data?.items ?? []).map((item) => ({ suite, item })),
  );
  const ownerWork = critiques.some((query) => query.isPending) || proposed.some((query) => query.isPending);
  const ownerError = [...critiques, ...proposed].find((query) => query.isError)?.error;

  return (
    <>
      <PageHeader
        title="Início"
        subtitle="O que espera a sua decisão e as suas execuções recentes."
        actions={
          <>
            <Link to="/executar-workflow" className="button">
              Executar fluxo
            </Link>
            <Link to="/executar" className="button secondary">
              Executar agente
            </Link>
          </>
        }
      />

      <section aria-labelledby="esperando" className="section">
        <h2 id="esperando">Esperando você</h2>
        {pending.isPending && <Loading />}
        {pending.isError && <ErrorNotice error={pending.error} />}
        {pending.data &&
          (pending.data.items.length ? (
            <ul className="todo-list">
              {pending.data.items.map((proposal) => (
                <li key={proposal.id} className="todo">
                  <div>
                    <p className="todo-title">
                      {proposal.kind === "page_publish" ? proposal.title : proposal.field_name && fieldLabel(proposal.field_name)}
                    </p>
                    <p className="muted small">
                      {PROPOSAL_KIND[proposal.kind].label} na issue {proposal.issue_key}. Vence em{" "}
                      <Time value={proposal.expires_at} />.
                    </p>
                  </div>
                  <Link
                    to={`/propostas/${proposal.id}`}
                    className="button"
                    aria-label={`Decidir a proposta da issue ${proposal.issue_key}`}
                  >
                    Decidir
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div className="empty">
              <p>Nenhuma proposta espera a sua decisão agora.</p>
              <p className="muted small">Quando um agente gerar uma página ou uma correção, ela aparece aqui.</p>
            </div>
          ))}
        <p>
          <Link to="/propostas">Ver todas as propostas</Link>
        </p>
      </section>

      <section aria-labelledby="recentes" className="section">
        <h2 id="recentes">Execuções recentes</h2>
        {runs.isPending && <Loading />}
        {runs.isError && <ErrorNotice error={runs.error} />}
        {runs.data &&
          (runs.data.items.length ? (
            <>
              <RunTable runs={runs.data.items} />
              <p>
                <Link to="/execucoes">Ver todas as execuções</Link>
              </p>
            </>
          ) : (
            <div className="empty">
              <p>Você ainda não executou nenhum agente.</p>
              <p className="muted small">Comece por um card do Jira: o fluxo confere se ele está pronto e gera os artefatos.</p>
              <p className="actions">
                <Link to="/executar-workflow" className="button">
                  Executar fluxo
                </Link>
              </p>
            </div>
          ))}
      </section>

      {suites.isError && <ErrorNotice error={suites.error} />}
      {suites.data && mine.length === 0 && (
        <p className="muted">Você não é responsável por nenhum gabarito, então nada espera pelo seu aceite.</p>
      )}
      {mine.length > 0 && (
        <>
          {ownerError && <ErrorNotice error={ownerError} />}
          <section aria-labelledby="criticas-abertas" className="section">
            <h2 id="criticas-abertas">Críticas abertas nos meus gabaritos</h2>
            {ownerWork && <Loading />}
            {!ownerWork && openCritiques.length === 0 && <p className="muted">Nenhuma crítica aberta.</p>}
            <ul className="list">
              {openCritiques.map(({ suite, critique }) => (
                <li key={critique.id}>
                  <Link to={`/gabaritos/${suite.id}/criticas/${critique.id}`}>
                    {CRITIQUE_KIND[critique.kind].label} · {CRITIQUE_TARGET[critique.target].toLowerCase()}{" "}
                    {critique.target_id}
                  </Link>{" "}
                  <span className="muted">
                    em {suite.name}, por <code>{critique.author}</code>, <Time value={critique.created_at} />
                  </span>
                </li>
              ))}
            </ul>
          </section>
          <section aria-labelledby="casos-propostos" className="section">
            <h2 id="casos-propostos">Casos propostos aguardando meu aceite</h2>
            {ownerWork && <Loading />}
            {!ownerWork && proposedCases.length === 0 && <p className="muted">Nenhum caso proposto.</p>}
            <ul className="list">
              {proposedCases.map(({ suite, item }) => (
                <li key={item.id}>
                  <Link to={`/casos/${item.id}`}>
                    {item.issue_key} · caso {item.id}
                  </Link>{" "}
                  <span className="muted">
                    em {suite.name}, por <code>{item.created_by}</code>, <Time value={item.created_at} />
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}
