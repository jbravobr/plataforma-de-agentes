export type DiffKind = "same" | "removed" | "added";
export type DiffLine = { kind: DiffKind; text: string };

/** Acima disto (linhas do trecho que mudou, antes × depois), a tabela do LCS pesaria demais:
 * o diff mostra o trecho inteiro como removido e depois adicionado. */
export const MAX_DIFF_CELLS = 1_000_000;

function lines(text: string | null): string[] {
  if (!text) return [];
  return text.replace(/\r\n?/g, "\n").split("\n");
}

/** Diff linha a linha de `before` para `after` pela maior subsequência comum (LCS). Sem
 * normalizar espaços: a pessoa aprova o texto exato que vai para o Jira. */
export function lineDiff(before: string | null, after: string | null, maxCells = MAX_DIFF_CELLS): DiffLine[] {
  const a = lines(before);
  const b = lines(after);
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let endA = a.length;
  let endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA -= 1;
    endB -= 1;
  }

  const same = (text: string): DiffLine => ({ kind: "same", text });
  const head = a.slice(0, start).map(same);
  const tail = a.slice(endA).map(same);
  const oldMiddle = a.slice(start, endA);
  const newMiddle = b.slice(start, endB);
  return [...head, ...middleDiff(oldMiddle, newMiddle, maxCells), ...tail];
}

function middleDiff(a: string[], b: string[], maxCells: number): DiffLine[] {
  const removed = (text: string): DiffLine => ({ kind: "removed", text });
  const added = (text: string): DiffLine => ({ kind: "added", text });
  if (a.length * b.length > maxCells) return [...a.map(removed), ...b.map(added)];

  const width = b.length + 1;
  const lcs = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      lcs[i * width + j] =
        a[i] === b[j] ? lcs[(i + 1) * width + j + 1] + 1 : Math.max(lcs[(i + 1) * width + j], lcs[i * width + j + 1]);
    }
  }

  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      out.push({ kind: "same", text: a[i] });
      i += 1;
      j += 1;
    } else if (lcs[(i + 1) * width + j] >= lcs[i * width + j + 1]) {
      out.push(removed(a[i]));
      i += 1;
    } else {
      out.push(added(b[j]));
      j += 1;
    }
  }
  return [...out, ...a.slice(i).map(removed), ...b.slice(j).map(added)];
}
