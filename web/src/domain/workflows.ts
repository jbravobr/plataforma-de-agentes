import type { AgentView, RunDetail, RunEvent, WorkflowView } from "../api/types";
import { agentOptions, type ChoiceOption } from "./generation";
import { PROPOSAL_STATUS, RUN_EVENT, SKIPPED_STEP_EVENT, VERDICT } from "./vocab";

/** Uma opção de um passo do workflow no formulário: a do agente do passo, marcada de saída com
 * o que o TOML do workflow dá para o passo (ou, sem isso, com o padrão do agente). */
export type StepOption = ChoiceOption & { step: string };

/** Escolhas da pessoa, por passo e por opção; o que falta fica com o padrão. */
export type StepChoices = Record<string, Record<string, string[]>>;

const strings = (value: unknown): string[] | null =>
  Array.isArray(value) && value.every((item) => typeof item === "string") ? value : null;

export function stepOptions(workflow: WorkflowView, agents: AgentView[]): StepOption[] {
  return workflow.steps.flatMap((step) => {
    const agent = agents.find((item) => item.id === step.agent_id);
    if (!agent) return [];
    return agentOptions(agent.input_schema).map((option) => ({
      ...option,
      step: step.id,
      defaults: strings(step.options[option.name])?.filter((value) => option.choices.includes(value)) ?? option.defaults,
    }));
  });
}

export function chosenValue(option: StepOption, choices: StepChoices): string[] {
  return choices[option.step]?.[option.name] ?? option.defaults;
}

const same = (a: string[], b: string[]) => a.length === b.length && a.every((value) => b.includes(value));

/** O `options_by_step` do pedido: só o que a pessoa mudou em relação ao TOML. */
export function optionsByStep(options: StepOption[], choices: StepChoices): StepChoices {
  const changed: StepChoices = {};
  for (const option of options) {
    const value = chosenValue(option, choices);
    if (same(value, option.defaults)) continue;
    changed[option.step] = { ...changed[option.step], [option.name]: value };
  }
  return changed;
}

/** O rótulo do evento na linha do tempo. No run de workflow, o nó de cada passo é o id dele, e o
 * passo pulado também termina o nó. */
export function runEventLabel(event: RunEvent, steps: RunDetail["steps"]): string {
  const skipped =
    event.kind === "node_finished" &&
    steps?.some((step) => step.id === event.node && step.status === "skipped");
  return skipped ? SKIPPED_STEP_EVENT : RUN_EVENT[event.kind];
}

type WhenField = "overall" | "status";

/** O que o `when` lê do passo citado (PRODUCES em src/plataforma/workflows/definition.py) e como
 * o motivo do pulo fala disso. */
const WHEN_FIELD: Record<
  WhenField,
  { subject: string; is: string; was: string; missing: string; terms: Record<string, { label: string } | undefined> }
> = {
  overall: { subject: "o veredito", is: "é", was: "foi", missing: "não deu veredito", terms: VERDICT },
  status: { subject: "a proposta", is: "fica", was: "ficou", missing: "não abriu proposta", terms: PROPOSAL_STATUS },
};

/** O motivo que `unmet` (src/plataforma/workflows/run.py) grava no passo pulado: o `when`, na
 * gramática de `WHEN` em definition.py, e o que o passo citado produziu ou deixou de produzir. */
const SKIP =
  /^step\.([a-z][a-z0-9_]*)\.(overall|status) in \[([a-z_]+(?:, [a-z_]+)*)\]: (?:\2 de \1 é ([a-z_]+)|o passo \1 não produziu \2)$/;

const anyOf = new Intl.ListFormat("pt-BR", { type: "disjunction" });

/** O motivo de o passo não ter rodado, em frase; o que foge da gramática sai como veio. */
export function skipReason(reason: string): string {
  const found = SKIP.exec(reason);
  if (!found) return reason;
  const [, step, field, values, got] = found;
  const words = WHEN_FIELD[field as WhenField];
  const label = (value: string) => words.terms[value]?.label ?? value;
  const expected = anyOf.format(values.split(", ").map(label));
  const outcome = got ? `${words.was} ${label(got)}` : `o passo ${step} ${words.missing}`;
  return `só roda quando ${words.subject} do passo ${step} ${words.is} ${expected}, mas ${outcome}`;
}

/** A API só cancela execução na fila sem proposta; workflow, só antes da primeira tentativa
 * (depois ele termina pelos passos). */
export function cancellable(run: RunDetail): boolean {
  if (run.status !== "queued" || run.proposal_id !== null) return false;
  return run.kind !== "workflow" || run.attempts === 0;
}
