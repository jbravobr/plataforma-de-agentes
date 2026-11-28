import type { AgentView, RunDetail, WorkflowView } from "../api/types";
import { agentOptions, type ChoiceOption } from "./generation";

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

/** A API só cancela execução na fila sem proposta; workflow, só antes da primeira tentativa
 * (depois ele termina pelos passos). */
export function cancellable(run: RunDetail): boolean {
  if (run.status !== "queued" || run.proposal_id !== null) return false;
  return run.kind !== "workflow" || run.attempts === 0;
}
