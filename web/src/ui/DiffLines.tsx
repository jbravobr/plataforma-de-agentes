import type { DiffKind, DiffLine } from "../domain/diff";

const DIFF_LINE: Record<DiffKind, { sign: string; label: string }> = {
  same: { sign: " ", label: "Sem mudança" },
  removed: { sign: "−", label: "Removida" },
  added: { sign: "+", label: "Adicionada" },
};

export function diffCounts(diff: DiffLine[]): { removed: number; added: number } {
  return {
    removed: diff.filter((line) => line.kind === "removed").length,
    added: diff.filter((line) => line.kind === "added").length,
  };
}

/** Linhas de um diff. O texto é sempre texto, nunca HTML. O tipo da linha vai no marcador
 * visível (− e +) e num rótulo para leitor de tela, não só na cor. */
export function DiffLines({ diff }: { diff: DiffLine[] }) {
  const { removed, added } = diffCounts(diff);
  return (
    <ol className="diff" aria-label={`Diferenças: ${removed} removidas, ${added} adicionadas`}>
      {diff.map((line, index) => (
        <li key={index} className={`diff-line diff-${line.kind}`}>
          <span className="diff-sign" aria-hidden="true">
            {DIFF_LINE[line.kind].sign}
          </span>
          <span className="visually-hidden">{DIFF_LINE[line.kind].label}: </span>
          <span className="diff-text">{line.text || <span className="visually-hidden">(linha vazia)</span>}</span>
        </li>
      ))}
    </ol>
  );
}
