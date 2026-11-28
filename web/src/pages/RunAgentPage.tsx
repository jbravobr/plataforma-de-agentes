import { useId, useMemo, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useAgents, useCreateRun } from "../api/queries";
import { agentOptions, type ChoiceOption } from "../domain/generation";
import { useIdempotencyKey } from "../domain/idempotency";
import { AGENT_OPTION, FLOW } from "../domain/vocab";
import { SelectField, TextField } from "../ui/fields";
import { PageHeader, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading } from "../ui/status";

/** O nome de cada agente, como o registry o dá; um id fora do registry aparece como está. */
/** Os nomes dos agentes; id vazio (run de workflow) fica de fora. */
export function AgentNames({ ids }: { ids: readonly (string | null)[] }) {
  const agents = useAgents();
  const name = (id: string) => agents.data?.find((agent) => agent.id === id)?.name ?? id;
  return <>{ids.filter((id) => id !== null).map(name).join(", ")}</>;
}

export function RunAgentPage() {
  usePageTitle("Executar agente");
  const [params] = useSearchParams();
  const agents = useAgents();
  const create = useCreateRun();
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();
  const [chosen, setChosen] = useState("");
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  const [issueKey, setIssueKey] = useState(params.get("issue") ?? "");
  const agentId = chosen || agents.data?.[0]?.id || "";
  const agent = agents.data?.find((item) => item.id === agentId);
  const options = useMemo(() => (agent ? agentOptions(agent.input_schema) : []), [agent]);
  const values = Object.fromEntries(options.map((option) => [option.name, picked[option.name] ?? option.defaults]));
  const missing = options.some((option) => values[option.name].length < option.min);

  function submit(event: FormEvent) {
    event.preventDefault();
    const request = {
      agentId,
      issueKey: issueKey.trim().toUpperCase(),
      ...(options.length > 0 && { options: values }),
    };
    create.mutate(
      { ...request, idempotencyKey: keyFor(request) },
      { onSuccess: ({ data }) => navigate(`/execucoes/${data.run_id}`) },
    );
  }

  return (
    <>
      <PageHeader title="Executar agente" subtitle={FLOW[agent?.flow ?? "evaluation"]} />
      {agents.isPending && <Loading />}
      {agents.isError && <ErrorNotice error={agents.error} />}
      {agents.data && (
        <form className="card stack narrow" onSubmit={submit}>
          <SelectField
            label="Agente"
            value={agentId}
            onChange={(event) => {
              setChosen(event.target.value);
              setPicked({});
            }}
            required
          >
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
          {options.map((option) => (
            <OptionChoices
              key={option.name}
              option={option}
              value={values[option.name]}
              onChange={(next) => setPicked((current) => ({ ...current, [option.name]: next }))}
            />
          ))}
          {create.isError && <ErrorNotice title="A execução não foi criada" error={create.error} />}
          <button type="submit" className="button" disabled={!agentId || missing}>
            {create.isPending ? "Enviando…" : "Executar"}
          </button>
        </form>
      )}
    </>
  );
}

/** Os valores de uma opção do agente, em caixas de marcar, na ordem do contrato. `defaults`:
 * de onde vem o que vem marcado. */
export function OptionChoices({
  option,
  value,
  onChange,
  defaults = "O padrão do agente vem marcado.",
}: {
  option: ChoiceOption;
  value: string[];
  onChange: (value: string[]) => void;
  defaults?: string;
}) {
  const term = AGENT_OPTION[option.name];
  const hintId = useId();
  return (
    <fieldset className="field" aria-describedby={hintId}>
      <legend>{term?.label ?? option.name}</legend>
      <p id={hintId} className="hint">
        {option.min > 0 && `Marque pelo menos ${option.min}. `}
        {defaults}
      </p>
      {option.choices.map((choice) => (
        <label key={choice} className="checkbox">
          <input
            type="checkbox"
            checked={value.includes(choice)}
            onChange={(event) =>
              onChange(option.choices.filter((item) => (item === choice ? event.target.checked : value.includes(item))))
            }
          />
          {term?.values[choice] ?? choice}
        </label>
      ))}
    </fieldset>
  );
}
