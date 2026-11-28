import type { JiraConnectionStatus, ProposalKind, Suite } from "../api/types";

/** O escopo da conexão que aprovar cada tipo de proposta exige. */
const APPROVAL_SCOPE: Record<ProposalKind, (connection: JiraConnectionStatus) => boolean> = {
  field_update: (connection) => connection.can_write,
  page_publish: (connection) => connection.can_publish,
};

/** Conexão sem o escopo que aprovar a proposta exige: reconectar. Sem conexão não conta: nos
 * modos locais a API aprova sem conexão, e no OAuth ela recusa antes. */
export function cannotApprove(kind: ProposalKind, connection: JiraConnectionStatus | undefined): boolean {
  return connection !== undefined && connection.status !== "not_connected" && !APPROVAL_SCOPE[kind](connection);
}

/** Conexão com o Jira sem o escopo de escrita. */
export function jiraReadOnly(connection: JiraConnectionStatus | undefined): boolean {
  return cannotApprove("field_update", connection);
}

/** Owner configura o gabarito, aceita, rejeita e aposenta casos e resolve críticas. A tela só
 * esconde as ações; o backend revalida cada uma. */
export function isOwner(suite: Pick<Suite, "owners">, subject: string | undefined): boolean {
  return subject !== undefined && suite.owners.includes(subject);
}
