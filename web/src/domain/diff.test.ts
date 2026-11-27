import { describe, expect, it } from "vitest";
import { lineDiff, type DiffLine } from "./diff";

const MARK = { same: " ", removed: "-", added: "+" } as const;
const marks = (diff: DiffLine[]) => diff.map((line) => `${MARK[line.kind]}${line.text}`);
const side = (diff: DiffLine[], hidden: DiffLine["kind"]) =>
  diff.filter((line) => line.kind !== hidden).map((line) => line.text);

/** Gerador determinístico (LCG) de textos curtos com linhas repetidas. */
function randomLines(seed: number, count: number): string[] {
  let state = seed;
  const next = () => (state = (state * 1103515245 + 12345) % 2 ** 31);
  return Array.from({ length: count }, () => "abcd"[next() % 4]);
}

function lcsLength(a: string[], b: string[]): number {
  const row = new Array<number>(b.length + 1).fill(0);
  for (const x of a) {
    let diagonal = 0;
    for (let j = 1; j <= b.length; j += 1) {
      const above = row[j];
      row[j] = x === b[j - 1] ? diagonal + 1 : Math.max(row[j], row[j - 1]);
      diagonal = above;
    }
  }
  return row[b.length];
}

describe("lineDiff", () => {
  it("linha trocada no meio sai como removida e adicionada; o resto fica igual", () => {
    const before = ["Contexto.", "Precisamos migrar.", "Fim."].join("\n");
    const after = ["Contexto.", "Migrar porque o banco venceu.", "Fim."].join("\n");
    expect(marks(lineDiff(before, after))).toEqual([
      " Contexto.",
      "-Precisamos migrar.",
      "+Migrar porque o banco venceu.",
      " Fim.",
    ]);
  });

  it("bloco acrescentado ao fim só aparece como adicionado", () => {
    expect(marks(lineDiff("Linha 1\nLinha 2", "Linha 1\nLinha 2\n\nMotivação: X"))).toEqual([
      " Linha 1",
      " Linha 2",
      "+",
      "+Motivação: X",
    ]);
  });

  it("valor-base ausente ou vazio vira tudo adicionado; texto igual não muda nada", () => {
    expect(marks(lineDiff(null, "a\nb"))).toEqual(["+a", "+b"]);
    expect(marks(lineDiff("", "a"))).toEqual(["+a"]);
    expect(marks(lineDiff("a\nb", "a\nb"))).toEqual([" a", " b"]);
  });

  it("CRLF e LF são a mesma quebra de linha, mas espaço diferente é mudança", () => {
    expect(marks(lineDiff("a\r\nb", "a\nb"))).toEqual([" a", " b"]);
    expect(marks(lineDiff("a  b", "a b"))).toEqual(["-a  b", "+a b"]);
  });

  it("reconstrói os dois lados e acha a maior subsequência comum", () => {
    for (let seed = 1; seed <= 200; seed += 1) {
      const before = randomLines(seed, seed % 9);
      const after = randomLines(seed * 7 + 3, (seed * 5) % 11);
      const diff = lineDiff(before.join("\n"), after.join("\n"));
      expect(side(diff, "added")).toEqual(before);
      expect(side(diff, "removed")).toEqual(after);
      expect(diff.filter((line) => line.kind === "same")).toHaveLength(lcsLength(before, after));
    }
  });

  it("acima do limite de células, o trecho do meio sai inteiro trocado", () => {
    expect(marks(lineDiff("x\na\nb\ny", "x\nb\na\ny", 3))).toEqual([" x", "-a", "-b", "+b", "+a", " y"]);
  });
});
