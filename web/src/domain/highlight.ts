export type Segment = { text: string; mark: boolean };

type Normalized = { text: string; origin: number[] };

/** Caixa baixa e espaços colapsados, como a checagem de evidência do servidor. `origin[i]` é a
 * posição no texto original do caractere i do texto normalizado. */
function normalize(text: string): Normalized {
  let out = "";
  const origin: number[] = [];
  let space = -1;
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (/\s/.test(char)) {
      if (out.length > 0 && space < 0) space = i;
      continue;
    }
    if (space >= 0) {
      out += " ";
      origin.push(space);
      space = -1;
    }
    for (const lower of char.toLowerCase()) {
      out += lower;
      origin.push(i);
    }
  }
  return { text: out, origin };
}

/** Divide `text` em trechos, marcando a citação. Devolve null quando a citação não aparece. */
export function highlight(text: string, excerpt: string): Segment[] | null {
  const haystack = normalize(text);
  const needle = normalize(excerpt).text;
  if (!needle) return null;
  const at = haystack.text.indexOf(needle);
  if (at < 0) return null;
  const start = haystack.origin[at];
  const end = haystack.origin[at + needle.length - 1] + 1;
  return [
    { text: text.slice(0, start), mark: false },
    { text: text.slice(start, end), mark: true },
    { text: text.slice(end), mark: false },
  ].filter((segment) => segment.text.length > 0);
}
