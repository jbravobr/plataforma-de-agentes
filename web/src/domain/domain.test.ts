import { describe, expect, it } from "vitest";
import type { Label, MandateEvent } from "../api/types";
import { highlight } from "./highlight";
import { labelTrails } from "./labels";
import { eventLabel, safeHttpUrl } from "./mandates";
import { backoff } from "./polling";
import { eventDetails, verdictCounts } from "./vocab";
import { skipReason } from "./workflows";

describe("highlight", () => {
  it("marca a citação ignorando caixa e espaços repetidos, sem alterar o texto", () => {
    const text = "Contexto.\nPrecisamos   MIGRAR o banco agora.";
    expect(highlight(text, "precisamos migrar o banco")).toEqual([
      { text: "Contexto.\n", mark: false },
      { text: "Precisamos   MIGRAR o banco", mark: true },
      { text: " agora.", mark: false },
    ]);
  });

  it("devolve null quando a citação não está no texto", () => {
    expect(highlight("Outra coisa.", "migrar o banco")).toBeNull();
    expect(highlight("Qualquer texto.", "   ")).toBeNull();
  });
});

const label = (id: string, author: string, at: string, supersedes: string | null = null): Label => ({
  id,
  case_id: "c",
  mandate_id: "ARQ-014",
  mandate_version: 3,
  verdict: "pass",
  rationale: id,
  author,
  created_at: at,
  supersedes,
});

describe("labelTrails", () => {
  it("separa o rótulo vigente do histórico e diz quem substituiu", () => {
    const labels = [
      label("a1", "ana", "2026-11-27T10:00:00Z"),
      label("a2", "ana", "2026-11-27T11:00:00Z", "a1"),
      label("s1", "seed", "2026-11-27T09:00:00Z"),
      label("o1", "owner", "2026-11-27T12:00:00.500Z", "s1"),
    ];
    const trails = labelTrails(labels).get("ARQ-014")!;
    const byAuthor = Object.fromEntries(trails.map((trail) => [trail.author, trail]));
    expect(byAuthor.ana.current?.id).toBe("a2");
    expect(byAuthor.ana.previous.map((entry) => [entry.label.id, entry.replacedBy?.id])).toEqual([["a1", "a2"]]);
    expect(byAuthor.seed.current).toBeNull();
    expect(byAuthor.seed.previous[0].replacedBy?.author).toBe("owner");
    expect(byAuthor.owner.current?.id).toBe("o1");
  });
});

describe("backoff", () => {
  it("dobra a espera a cada resposta até o teto", () => {
    const polling = { baseMs: 1000, maxMs: 10_000, waitingMs: 15_000 };
    expect([1, 2, 3, 4, 5, 6].map((responses) => backoff(polling, responses))).toEqual([
      1000, 2000, 4000, 8000, 10_000, 10_000,
    ]);
  });
});

describe("skipReason", () => {
  it.each([
    [
      "step.dor.overall in [pass]: overall de dor é fail",
      "só roda quando o veredito do passo dor é Atende, mas foi Não atende",
    ],
    [
      "step.dor.overall in [pass, inconclusive]: o passo dor não produziu overall",
      "só roda quando o veredito do passo dor é Atende ou Inconclusivo, mas o passo dor não deu veredito",
    ],
    [
      "step.adr.status in [applied]: status de adr é rejected",
      "só roda quando a proposta do passo adr fica Aplicada, mas ficou Rejeitada",
    ],
    [
      "step.adr.status in [applied, stale]: o passo adr não produziu status",
      "só roda quando a proposta do passo adr fica Aplicada ou Desatualizada, mas o passo adr não abriu proposta",
    ],
  ])("traduz o when que pulou o passo: %s", (reason, readable) => {
    expect(skipReason(reason)).toBe(readable);
  });

  it.each([
    "o fluxo parou no passo arquitetura",
    "always",
    "step.dor.overall in [pass]",
    "step.dor.overall in [pass]: outra explicação",
    "step.adr.status == applied: status de adr é rejected",
    "step.dor.veredito in [pass]: veredito de dor é fail",
  ])("fora da gramática, devolve o texto como veio: %s", (reason) => {
    expect(skipReason(reason)).toBe(reason);
  });
});

describe("safeHttpUrl", () => {
  it("só deixa virar link a URL http ou https de um prompt importado", () => {
    expect(safeHttpUrl("https://exemplo.atlassian.net/wiki/x")).toBe("https://exemplo.atlassian.net/wiki/x");
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("data:text/html,oi")).toBeNull();
    expect(safeHttpUrl("página sem esquema")).toBeNull();
    expect(safeHttpUrl(null)).toBeNull();
  });
});

describe("eventLabel", () => {
  const event = (id: number, kind: MandateEvent["kind"]): MandateEvent => ({
    id,
    mandate_id: "ARQ-014",
    version: 4,
    at: "2026-11-28T10:00:00Z",
    kind,
    actor: "ana",
  });

  it("nomeia a edição de um rascunho sem confundir com mudança de status", () => {
    const created = event(1, "draft");
    const edited = event(2, "edited");

    expect(eventLabel(created, [])).toBe("Rascunho criado");
    expect(eventLabel(edited, [created])).toBe("Rascunho editado");
    expect(eventLabel(event(3, "draft"), [created, edited])).toBe("Mudança pedida, voltou para rascunho");
  });
});

describe("eventDetails", () => {
  it("traduz tentativa e duração, esconde o tipo do job e mantém o detalhe desconhecido", () => {
    expect(eventDetails({ job: "workflow", attempt: 1, duration_ms: 53, pages: 2 })).toEqual([
      "tentativa 1",
      "53 ms",
      "pages: 2",
    ]);
  });

  it("mostra o motivo com o rótulo em português", () => {
    expect(eventDetails({ reason: "o fluxo parou no passo arquitetura" })).toEqual([
      "motivo: o fluxo parou no passo arquitetura",
    ]);
  });
});

describe("verdictCounts", () => {
  it("conta por veredito, no singular e no plural, e pula o que não aparece", () => {
    expect(verdictCounts(["pass", "inconclusive", "pass", "pass"])).toBe("3 atendem, 1 inconclusivo");
    expect(verdictCounts(["fail"])).toBe("1 não atende");
    expect(verdictCounts([])).toBe("");
  });
});
