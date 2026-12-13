import { Link, useNavigate } from "react-router";
import { useAgents, useCreateSuite, useMe, useSuites } from "../api/queries";
import { isOwner } from "../domain/roles";
import { newSuiteValues, toSuiteCreate } from "../domain/suiteForm";
import { SUITE_STATUS } from "../domain/vocab";
import { PageHeader, Subjects, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading } from "../ui/status";
import { AgentNames } from "./RunAgentPage";
import { SuiteForm } from "./SuiteForm";

export function SuitesPage() {
  usePageTitle("Gabaritos");
  const suites = useSuites();
  const me = useMe();
  return (
    <>
      <PageHeader
        title="Gabaritos"
        subtitle="Casos com o veredito esperado por regra. Medem a qualidade do agente."
        actions={
          <Link to="/gabaritos/novo" className="button">
            Novo gabarito
          </Link>
        }
      />
      {suites.isPending && <Loading />}
      {suites.isError && <ErrorNotice error={suites.error} />}
      {suites.data &&
        (suites.data.length === 0 ? (
          <p className="muted">Nenhum gabarito ainda.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Gabarito</th>
                  <th scope="col">Situação</th>
                  <th scope="col">Agente</th>
                  <th scope="col">Regras</th>
                  <th scope="col">Responsáveis</th>
                </tr>
              </thead>
              <tbody>
                {suites.data.map((suite) => {
                  const status = SUITE_STATUS[suite.status ?? "draft"];
                  return (
                    <tr key={suite.id}>
                      <td>
                        <Link to={`/gabaritos/${suite.id}`}>{suite.name}</Link>
                        <div className="muted small">
                          <code>{suite.id}</code>
                          {isOwner(suite, me.data?.subject) && " · você é responsável"}
                        </div>
                      </td>
                      <td>
                        <Badge tone={status.tone}>{status.label}</Badge>
                      </td>
                      <td>
                        <AgentNames ids={[suite.agent_id]} />
                      </td>
                      <td>{suite.mandate_ids.join(", ")}</td>
                      <td>
                        <Subjects values={suite.owners} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ))}
    </>
  );
}

export function NewSuitePage() {
  usePageTitle("Novo gabarito");
  const me = useMe();
  const agents = useAgents();
  const create = useCreateSuite();
  const navigate = useNavigate();
  return (
    <>
      <PageHeader title="Novo gabarito" subtitle="Nasce como rascunho. Você entra como responsável." />
      {(me.isPending || agents.isPending) && <Loading />}
      {agents.isError && <ErrorNotice error={agents.error} />}
      {me.data && agents.data && (
        <SuiteForm
          mode="create"
          initial={newSuiteValues(me.data.subject, agents.data[0]?.id ?? "")}
          pending={create.isPending}
          error={create.error}
          onSubmit={(values) =>
            create.mutate(toSuiteCreate(values), { onSuccess: (suite) => navigate(`/gabaritos/${suite.id}`) })
          }
          onCancel={() => navigate("/gabaritos")}
        />
      )}
    </>
  );
}
