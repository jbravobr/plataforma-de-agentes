import { useCallback, useRef } from "react";

function newKey(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Chave de idempotência por pedido: o mesmo pedido repetido (clique duplo, nova tentativa
 * depois de erro) reaproveita a chave; um pedido diferente ganha chave nova. */
export function useIdempotencyKey(): (request: unknown) => string {
  const last = useRef<{ request: string; key: string } | null>(null);
  return useCallback((request: unknown) => {
    const fingerprint = JSON.stringify(request);
    if (last.current?.request !== fingerprint) last.current = { request: fingerprint, key: newKey() };
    return last.current.key;
  }, []);
}
