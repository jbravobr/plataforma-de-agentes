import type { RunDetail } from "../api/types";

/** A API só cancela execução na fila sem proposta; workflow, só antes da primeira tentativa
 * (depois ele termina pelos passos). */
export function cancellable(run: RunDetail): boolean {
  if (run.status !== "queued" || run.proposal_id !== null) return false;
  return run.kind !== "workflow" || run.attempts === 0;
}
