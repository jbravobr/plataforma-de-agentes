import type { Label } from "../api/types";

export type LabelEntry = { label: Label; replacedBy: Label | null };

/** Rótulos de um arquiteto para uma regra: o vigente (se nenhum outro o substituiu) e o histórico. */
export type AuthorTrail = { author: string; current: Label | null; previous: LabelEntry[] };

const newestFirst = (a: Label, b: Label) =>
  Date.parse(b.created_at) - Date.parse(a.created_at) || b.id.localeCompare(a.id);

/** Agrupa os rótulos por regra e por autor, do mais novo para o mais antigo. */
export function labelTrails(labels: Label[]): Map<string, AuthorTrail[]> {
  const replacedBy = new Map<string, Label>();
  for (const label of labels) if (label.supersedes) replacedBy.set(label.supersedes, label);

  const byMandate = new Map<string, Map<string, AuthorTrail>>();
  for (const label of [...labels].sort(newestFirst)) {
    const authors = byMandate.get(label.mandate_id) ?? new Map<string, AuthorTrail>();
    byMandate.set(label.mandate_id, authors);
    const trail = authors.get(label.author);
    const by = replacedBy.get(label.id) ?? null;
    if (trail === undefined) {
      authors.set(label.author, {
        author: label.author,
        current: by ? null : label,
        previous: by ? [{ label, replacedBy: by }] : [],
      });
    } else {
      trail.previous.push({ label, replacedBy: by });
    }
  }
  return new Map([...byMandate].map(([mandate, authors]) => [mandate, [...authors.values()]]));
}
