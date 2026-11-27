import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useAgents, useCreateRun } from "../api/queries";
import { useIdempotencyKey } from "../domain/idempotency";
import { SelectField, TextField } from "../ui/fields";
import { PageHeader, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading } from "../ui/status";

/** O nome de cada agente, como o registry o dá; um id fora do registry aparece como está. */
export function AgentNames({ ids }: { ids: readonly string[] }) {
  const agents = useAgents();
  const name = (id: string) => agents.data?.find((agent) => agent.id === id)?.name ?? id;
  return <>{ids.map(name).join(", ")}</>;
}

export function RunAgentPage() {
  usePageTitle("Executar agente");
  const [params] = useSearchParams();
  const agents = useAgents();
  const create = useCreateRun();
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();
  const [chosen, setChosen] = useState("");
  const [issueKey, setIssueKey] = useState(params.get("issue") ?? "");
  const agentId = chosen || agents.data?.[0]?.id || "";
  const agent = agents.data?.find((item) => item.id === agentId);

  function submit(event: FormEvent) {
    event.preventDefault();
    const request = { agentId, issueKey: issueKey.trim().toUpperCase() };
    create.mutate(
      { ...request, idempotencyKey: keyFor(request) },
      { onSuccess: ({ data }) => navigate(`/execucoes/${data.run_id}`) },
    );
  }

  return (
    <>
      <PageHeader title="Executar agente" subtitle="A avaliação só lê a issue; nada é escrito no Jira." />
      {agents.isPending && <Loading />}
      {agents.isError && <ErrorNotice error={agents.error} />}
      {agents.data && (
        <form className="card stack narrow" onSubmit={submit}>
          <SelectField label="Agente" value={agentId} onChange={(event) => setChosen(event.target.value)} required>
            {agents.data.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </SelectField>
          {agent && <p className="muted">{agent.description}</p>}
          <TextField
            label="Issue do Jira"
            hint="Chave da issue, como PSR-431. O agente lê a issue com a sua permissão no Jira."
            value={issueKey}
            onChange={(event) => setIssueKey(event.target.value)}
            maxLength={50}
            required
            autoCapitalize="characters"
            spellCheck={false}
          />
          {create.isError && <ErrorNotice title="A execução não foi criada" error={create.error} />}
          <button type="submit" className="button" disabled={!agentId}>
            {create.isPending ? "Enviando…" : "Executar"}
          </button>
        </form>
      )}
    </>
  );
}
