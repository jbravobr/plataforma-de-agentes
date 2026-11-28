import { createContext, useContext } from "react";

/** Intervalo do polling: dobra a cada resposta, a partir de `baseMs`, até `maxMs`. O workflow
 * que espera decisão consulta a cada `waitingMs`, porque a decisão pode vir de outra aba. */
export type Polling = { baseMs: number; maxMs: number; waitingMs: number };

export const DEFAULT_POLLING: Polling = { baseMs: 1000, maxMs: 10_000, waitingMs: 15_000 };

export const PollingContext = createContext<Polling>(DEFAULT_POLLING);

export function usePolling(): Polling {
  return useContext(PollingContext);
}

/** Espera antes da próxima consulta, dado quantas respostas já chegaram (1, 2, 3...). */
export function backoff(polling: Polling, responses: number): number {
  return Math.min(polling.baseMs * 2 ** Math.max(responses - 1, 0), polling.maxMs);
}
