const dateTime = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "medium" });
const percent = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 });
const conjunction = new Intl.ListFormat("pt-BR", { type: "conjunction" });

export function formatDateTime(iso: string | null | undefined): string {
  return iso ? dateTime.format(new Date(iso)) : "—";
}

export function formatRate(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : percent.format(value);
}

/** "a, b , c" → ["a", "b", "c"] */
export function splitList(value: string): string[] {
  return value
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

/** [1, 2] → "v1 e v2" */
export function versionList(versions: number[]): string {
  return conjunction.format(versions.map((version) => `v${version}`));
}
