import type { AgentView, KnownField, MandateEvent, MandateRecord, MandateStatus, Provenance } from "../api/types";
import { DIAGRAM_KIND, fieldLabel, MANDATE_STATUS, SEVERITY } from "./vocab";

const OPEN: ReadonlySet<MandateStatus> = new Set(["draft", "review"]);
const EVALUATED: ReadonlySet<MandateStatus> = new Set(["approved", "retired"]);

/** O que a página da regra precisa das versões (da mais antiga à mais nova). */
export type MandateView = {
  latest: MandateRecord;
  /** A versão em rascunho ou em revisão; no máximo uma por regra. */
  open: MandateRecord | null;
  /** Dá para abrir um rascunho novo: nenhuma versão aberta e alguma já aprovada ou aposentada. */
  canBranch: boolean;
};

export function mandateView(versions: MandateRecord[]): MandateView {
  const latest = versions[versions.length - 1];
  const open = versions.find((record) => OPEN.has(record.status)) ?? null;
  return { latest, open, canBranch: open === null && versions.some((record) => EVALUATED.has(record.status)) };
}

/** A mudança que cada evento registra. Rascunho depois de outro evento da mesma versão é o
 * pedido de mudança na revisão; `edited` é a edição de um rascunho, sem mudança de status. */
export function eventLabel(event: MandateEvent, previous: MandateEvent[]): string {
  if (event.kind === "edited") return "Rascunho editado";
  if (event.kind !== "draft") return MANDATE_STATUS[event.kind].label;
  return previous.some((other) => other.version === event.version)
    ? "Mudança pedida, voltou para rascunho"
    : "Rascunho criado";
}

type Scope = { projects?: string[] | null; issue_types?: string[] | null };

/** Valor de um campo do conteúdo (ou dos owners) como texto, para o diff e os fatos. */
export function formatValue(field: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (field === "severity") return SEVERITY[value as keyof typeof SEVERITY] ?? String(value);
  if (field === "scope") return scopeText(value as Scope);
  if (field === "fields") return (value as string[]).map((item) => `${fieldLabel(item)} (${item})`).join(", ");
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "boolean") return value ? "sim" : "não";
  return String(value);
}

export function scopeText(scope: Scope): string {
  return `projetos ${scope.projects?.join(", ") || "todos"} · tipos ${scope.issue_types?.join(", ") || "todos"}`;
}

export function knownFieldLabel(known: KnownField): string {
  const where = known.projects ? `só ${known.projects.join(", ")}` : "todos os projetos";
  return `${fieldLabel(known.field)} (${known.field}) · ${where}`;
}

/** Os campos lógicos que o formulário da regra oferece: os do Jira quando a regra vale para
 * algum agente de avaliação (ou ainda para nenhum agente), e as seções do artefato de cada
 * agente gerador marcado. O submit exige campos que todo agente marcado lê. Campo gravado
 * fora dessas listas continua na lista, desmarcável. */
export function fieldChoices(
  known: KnownField[],
  agents: AgentView[],
  chosen: string[],
  saved: string[],
): { field: string; label: string }[] {
  const generators = agents.filter((agent) => agent.flow === "generation" && chosen.includes(agent.id));
  const evaluates = chosen.length === 0 || chosen.some((id) => !generators.some((agent) => agent.id === id));
  const choices = new Map<string, string>();
  if (evaluates) for (const item of known) choices.set(item.field, knownFieldLabel(item));
  const sections = new Map<string, string[]>();
  for (const agent of generators) {
    for (const section of agent.sections) sections.set(section, [...(sections.get(section) ?? []), agent.name]);
  }
  for (const [section, names] of sections) {
    const label = DIAGRAM_KIND[section] ? `${DIAGRAM_KIND[section]} (${section})` : section;
    if (!choices.has(section)) choices.set(section, `${label} · seção do artefato de ${names.join(", ")}`);
  }
  for (const field of saved) {
    if (!choices.has(field)) choices.set(field, `${field} · fora dos campos dos agentes marcados`);
  }
  return [...choices].map(([field, label]) => ({ field, label }));
}

/** Versões seguidas com a mesma proveniência (o rascunho herda a da versão de onde saiu),
 * da mais nova à mais antiga. */
export function provenanceGroups(versions: MandateRecord[]): { provenance: Provenance; versions: number[] }[] {
  const groups: { provenance: Provenance; key: string; versions: number[] }[] = [];
  for (const record of versions) {
    const key = JSON.stringify(record.provenance);
    const last = groups[groups.length - 1];
    if (last?.key === key) last.versions.push(record.version);
    else groups.push({ provenance: record.provenance, key, versions: [record.version] });
  }
  return groups.reverse().map(({ provenance, versions: numbers }) => ({ provenance, versions: numbers }));
}

/** Só http e https viram link: a URL vem de um prompt importado. */
export function safeHttpUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}
