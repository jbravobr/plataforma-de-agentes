import type { BuilderRequestView, BuilderStatus, LinkState, Recommendation } from "../api/types";
import type { DiffLine } from "./diff";
import type { Phase, Tone } from "./vocab";

type Term = { label: string; tone: Tone; phase: Phase; explain: string };

/** Em que pé está o pedido ao Builder. `active`: o worker fala com o GitHub e a tela consulta
 * de novo; `waiting`: espera a pessoa; `final`: não muda mais. */
export const BUILDER_STATUS: Record<BuilderStatus, Term> = {
  draft: {
    label: "Rascunho",
    tone: "info",
    phase: "waiting",
    explain: "Revise a recomendação, a validação e as diferenças. Nada sai da plataforma antes da sua aprovação.",
  },
  approved: {
    label: "Aprovado",
    tone: "info",
    phase: "active",
    explain: "Aprovado. O worker vai criar a branch e abrir o PR (ou a issue) no GitHub.",
  },
  opening: {
    label: "Abrindo no GitHub",
    tone: "info",
    phase: "active",
    explain: "O worker está criando a branch e abrindo o PR (ou a issue) no GitHub.",
  },
  opened: {
    label: "Aberto no GitHub",
    tone: "ok",
    phase: "final",
    explain: "Aberto no GitHub. A revisão e o merge são de uma pessoa, no GitHub; a plataforma nunca faz merge.",
  },
  stale: {
    label: "Base mudou",
    tone: "warn",
    phase: "waiting",
    explain:
      "O branch base andou depois do rascunho e antes de a branch existir; nada foi escrito. Mande uma mensagem para refazer o rascunho sobre a base nova.",
  },
  failed: {
    label: "Falhou",
    tone: "bad",
    phase: "final",
    explain: "O PR ou a issue não foi aberto.",
  },
};

export const BUILDER_ERROR: Record<string, string> = {
  github_unavailable: "o worker não tem GITHUB_TOKEN",
  github_forbidden: "o GitHub recusou o token (sem permissão no repositório)",
  github_error: "o GitHub respondeu com erro",
  github_transient:
    "o GitHub falhou de forma passageira (rede ou 5xx) em todas as tentativas",
  github_rate_limited: "o GitHub limitou a taxa de requisições em todas as tentativas",
  branch_conflict: "a branch do pedido já existe com outro conteúdo",
  run_ended: "a execução que abria o PR terminou sem abrir",
};

export const RECOMMENDATION: Record<Recommendation, string> = {
  create_workflow: "Criar um fluxo",
  change_workflow: "Alterar um fluxo",
  create_agent: "Criar um agente",
  change_agent: "Alterar um agente",
  missing_skill: "Falta uma habilidade: abrir solicitação de implementação",
  clarify: "O Construtor precisa de mais detalhes",
};

export const LINK_STATE: Record<LinkState, { label: string; tone: Tone }> = {
  open: { label: "Aberto", tone: "info" },
  merged: { label: "Merged", tone: "ok" },
  closed: { label: "Fechado sem merge", tone: "warn" },
};

/** O pedido aceita mensagem nova: rascunho, ou base que mudou. */
export function canTalk(request: Pick<BuilderRequestView, "status">): boolean {
  return request.status === "draft" || request.status === "stale";
}

/** O rascunho pode ser aprovado: está em draft e tem o que abrir no GitHub. */
export function canApprove(request: Pick<BuilderRequestView, "status" | "draft">): boolean {
  return request.status === "draft" && Boolean(request.draft?.payload_hash);
}

export type FileDiff = { path: string; created: boolean; lines: DiffLine[] };

/** O diff unificado da API, arquivo por arquivo, sem os cabeçalhos `---`, `+++` e `@@`. */
export function fileDiffs(diff: string): FileDiff[] {
  const files: FileDiff[] = [];
  let before: string | null = null;
  for (const line of diff.replace(/\r\n?/g, "\n").split("\n")) {
    if (line.startsWith("--- ")) {
      before = line.slice(4);
      continue;
    }
    if (line.startsWith("+++ ") && before !== null) {
      files.push({ path: line.slice(4).replace(/^b\//, ""), created: before === "/dev/null", lines: [] });
      before = null;
      continue;
    }
    const current = files[files.length - 1];
    if (!current || line.startsWith("@@") || line === "") continue;
    const kind = line[0] === "+" ? "added" : line[0] === "-" ? "removed" : "same";
    current.lines.push({ kind, text: line.slice(1) });
  }
  return files;
}
