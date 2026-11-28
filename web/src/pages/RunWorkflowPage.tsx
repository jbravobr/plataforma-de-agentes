import { useMemo, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { fieldProblem, isApiError } from "../api/errors";
import { useAgents, useCreateWorkflowRun, useWorkflows } from "../api/queries";
import { useIdempotencyKey } from "../domain/idempotency";
import { RUN_REFUSED } from "../domain/vocab";
import { chosenValue, optionsByStep, stepOptions, type StepChoices } from "../domain/workflows";
import { SelectField, TextField } from "../ui/fields";
import { PageHeader, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading } from "../ui/status";
import { OptionChoices } from "./RunAgentPage";

export function RunWorkflowPage() {
  usePageTitle("Executar workflow");
  const [params] = useSearchParams();
  const workflows = useWorkflows();
  const agents = useAgents();
  const create = useCreateWorkflowRun();
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();
  const [chosen, setChosen] = useState(params.get("workflow") ?? "");
  const [choices, setChoices] = useState<StepChoices>({});
  const [issueKey, setIssueKey] = useState(params.get("issue") ?? "");
  const workflow = workflows.data?.find((item) => item.id === chosen) ?? workflows.data?.[0];
  const options = useMemo(
    () => (workflow && agents.data ? stepOptions(workflow, agents.data) : []),
    [workflow, agents.data],
  );
  const missing = options.some((option) => chosenValue(option, choices).length < option.min);
  const issueProblem = fieldProblem(create.error, "issue_key");
  const agentName = (id: string) => agents.data?.find((agent) => agent.id === id)?.name ?? id;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!workflow) return;
    const request = {
      workflowId: workflow.id,
      issueKey: issueKey.trim().toUpperCase(),
      optionsByStep: optionsByStep(options, choices),
    };
    create.mutate(
      { ...request, idempotencyKey: keyFor(request) },
      { onSuccess: ({ data }) => navigate(`/execucoes/${data.run_id}`) },
    );
  }

  if (workflows.isPending || agents.isPending) return <Loading />;
  if (workflows.isError) return <ErrorNotice error={workflows.error} />;
  if (agents.isError) return <ErrorNotice error={agents.error} />;
  return (
    <>
      <PageHeader
        title="Executar workflow"
        subtitle="Os agentes rodam um depois do outro sobre a mesma issue. Cada publicação no Confluence espera a aprovação de uma pessoa."
      />
      {!workflow ? (
        <p className="muted">Nenhum workflow em workflows/.</p>
      ) : (
        <form className="card stack narrow" onSubmit={submit}>
          <SelectField
            label="Workflow"
            value={workflow.id}
            onChange={(event) => {
              setChosen(event.target.value);
              setChoices({});
            }}
            required
          >
            {workflows.data.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </SelectField>
          <p className="muted">{workflow.description}</p>
          <ol className="list" aria-label="Passos">
            {workflow.steps.map((step) => (
              <li key={step.id}>
                {step.id} · {agentName(step.agent_id)}
                {step.when !== "always" && (
                  <span className="muted small">
                    {" "}
                    · roda se <code>{step.when}</code>
                  </span>
                )}
              </li>
            ))}
          </ol>
          <TextField
            label="Issue do Jira"
            hint="Chave da issue, como PSR-431. Cada agente lê a issue com a sua permissão no Jira."
            value={issueKey}
            onChange={(event) => {
              setIssueKey(event.target.value);
              if (issueProblem) create.reset();
            }}
            maxLength={50}
            required
            autoCapitalize="characters"
            spellCheck={false}
            error={
              issueProblem && (
                <>
                  A API recusou a chave: use o formato PROJETO-número, como PSR-431.{" "}
                  <span className="small">Detalhe: {issueProblem}</span>
                </>
              )
            }
          />
          {options.map((option) => (
            <fieldset key={`${option.step}-${option.name}`} className="field">
              <legend>
                Passo {option.step} · {agentName(workflow.steps.find((step) => step.id === option.step)?.agent_id ?? "")}
              </legend>
              <OptionChoices
                option={option}
                value={chosenValue(option, choices)}
                defaults="O que o workflow usa neste passo vem marcado."
                onChange={(next) =>
                  setChoices((current) => ({
                    ...current,
                    [option.step]: { ...current[option.step], [option.name]: next },
                  }))
                }
              />
            </fieldset>
          ))}
          {create.isError && !issueProblem && (
            <ErrorNotice
              title={(isApiError(create.error) && RUN_REFUSED[create.error.code]) || "A execução não foi criada"}
              error={create.error}
            />
          )}
          <button type="submit" className="button" disabled={missing || create.isPending}>
            {create.isPending ? "Enviando…" : "Executar workflow"}
          </button>
        </form>
      )}
    </>
  );
}
