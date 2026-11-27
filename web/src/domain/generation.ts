import type { AgentView, RunEvent } from "../api/types";

/** Uma opção do agente gerador que a tela mostra: uma lista de valores fechados, marcada de
 * saída com o padrão do agente. `min`: quantos valores o pedido precisa ter. */
export type ChoiceOption = { name: string; choices: string[]; defaults: string[]; min: number };

type JsonSchema = {
  $ref?: string;
  $defs?: Record<string, JsonSchema>;
  properties?: Record<string, JsonSchema>;
  items?: JsonSchema;
  enum?: unknown[];
  default?: unknown;
  minItems?: number;
  type?: string;
};

const strings = (values: unknown): string[] =>
  Array.isArray(values) ? values.filter((value): value is string => typeof value === "string") : [];

/** As opções de `input.options` que o `input_schema` do agente declara (JSON Schema do
 * Pydantic). Só listas de valores fechados viram campo; outra forma fica de fora e o agente
 * usa o padrão dele. */
export function agentOptions(inputSchema: AgentView["input_schema"]): ChoiceOption[] {
  const root = inputSchema as JsonSchema;
  const resolve = (node: JsonSchema | undefined) =>
    node?.$ref ? root.$defs?.[node.$ref.split("/").at(-1) ?? ""] : node;
  const options = resolve(root.properties?.options);
  return Object.entries(options?.properties ?? {}).flatMap(([name, property]) => {
    const choices = strings(property.items?.enum);
    if (property.type !== "array" || !choices.length) return [];
    return [
      {
        name,
        choices,
        defaults: strings(property.default).filter((value) => choices.includes(value)),
        min: property.minItems ?? 0,
      },
    ];
  });
}

/** Por que uma página ligada à issue ficou fora do contexto (`SkipReason` do backend). */
export type SkippedPage = { ref: string; reason: string };

/** O que o nó `load_context` leu do Confluence, como o evento dele registra: ids das
 * páginas usadas, das cortadas pelo limite e das ignoradas com o motivo, e o total de texto. */
export type ReadContext = { pages: string[]; truncated: string[]; skipped: SkippedPage[]; chars: number };

const ids = (value: unknown) => (typeof value === "string" && value ? value.split(",") : []);

/** O contexto da última leitura (uma execução retomada lê de novo), ou null antes dela. O
 * motivo vem depois do último ":" porque a referência pode ser uma URL. */
export function readContext(events: RunEvent[]): ReadContext | null {
  const event = events.findLast((item) => item.kind === "node_finished" && item.node === "load_context");
  if (!event) return null;
  const { pages, truncated, skipped, chars } = event.detail;
  return {
    pages: ids(pages),
    truncated: ids(truncated),
    skipped: ids(skipped).map((item) => {
      const cut = item.lastIndexOf(":");
      return { ref: item.slice(0, cut), reason: item.slice(cut + 1) };
    }),
    chars: typeof chars === "number" ? chars : 0,
  };
}
