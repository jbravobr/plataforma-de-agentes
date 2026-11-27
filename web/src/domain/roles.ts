import type { JiraConnectionStatus, Suite } from "../api/types";

/** Conexão com o Jira sem o escopo de escrita: aprovar proposta exige reconectar. Sem conexão
 * não conta: nos modos locais a API aprova sem conexão, e no OAuth ela recusa antes. */
export function jiraReadOnly(connection: JiraConnectionStatus | undefined): boolean {
  return connection !== undefined && connection.status !== "not_connected" && !connection.can_write;
}

/** Owner configura o gabarito, aceita, rejeita e aposenta casos e resolve críticas. A tela só
 * esconde as ações; o backend revalida cada uma. */
export function isOwner(suite: Pick<Suite, "owners">, subject: string | undefined): boolean {
  return subject !== undefined && suite.owners.includes(subject);
}
