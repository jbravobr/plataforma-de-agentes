import type { Suite } from "../api/types";

/** Owner configura o gabarito, aceita, rejeita e aposenta casos e resolve críticas. A tela só
 * esconde as ações; o backend revalida cada uma. */
export function isOwner(suite: Pick<Suite, "owners">, subject: string | undefined): boolean {
  return subject !== undefined && suite.owners.includes(subject);
}
