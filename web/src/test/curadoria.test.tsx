import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeApi } from "./fakeApi";
import { OWNER, SUITE_ID, T0 } from "./fixtures";
import { renderApp } from "./render";

/** Caso proposto por ana a partir de uma execução, com o rótulo dela para ARQ-014. */
function apiWithProposedCase(): FakeApi {
  const api = new FakeApi();
  api.addCase({ id: "case-9", status: "proposed", created_by: "ana", source: { kind: "run_feedback", ref: "run-7" } }, [
    {
      id: "label-ana",
      mandate_id: "ARQ-014",
      mandate_version: 3,
      verdict: "pass",
      rationale: "A motivação está no último parágrafo.",
      author: "ana",
      created_at: T0,
      supersedes: null,
    },
  ]);
  return api;
}

function ruleCard(mandateId: string): HTMLElement {
  return screen.getByRole("heading", { name: new RegExp(`^Regra ${mandateId}`), level: 3 }).closest("article")!;
}

describe("curadoria de um caso", () => {
  it("caso rotulado só para uma versão antiga da regra pede rotular de novo", async () => {
    const api = new FakeApi();
    api.addCase({ id: "case-old", status: "accepted" }, [
      {
        id: "label-v2",
        mandate_id: "ARQ-014",
        mandate_version: 2,
        verdict: "fail",
        rationale: "Rotulado contra a v2.",
        author: "ana",
        created_at: T0,
        supersedes: null,
      },
    ]);
    renderApp("/casos/case-old", { user: OWNER, api });

    const card = await screen.findByRole("heading", { name: /^Regra ARQ-014/, level: 3 });
    const consensus = await within(card.closest("article")!).findByText("Rotular de novo");
    expect(consensus.closest("p")).toHaveTextContent(
      "Consenso: Rotular de novo os rótulos vigentes são da v2, não da versão em vigor",
    );
    expect(within(ruleCard("ARQ-021")).getByText("Sem rótulo")).toBeInTheDocument();
  });

  it("owner rotula, critica, resolve a crítica e aceita o caso", async () => {
    const api = apiWithProposedCase();
    const { events } = renderApp("/casos/case-9", { user: OWNER, api });

    expect(await screen.findByRole("heading", { name: "Caso case-9" })).toBeInTheDocument();
    expect(await screen.findByText("Arquiteto de Soluções (smoke)")).toBeInTheDocument();
    const snapshotSection = (await screen.findByRole("heading", { name: "Snapshot da issue" })).parentElement!;
    expect(within(snapshotSection).getByText(/Precisamos\s+migrar o banco\./)).toBeInTheDocument();
    expect(await within(ruleCard("ARQ-014")).findByText("Acordo:", { exact: false })).toBeInTheDocument();

    // Rotular: o rótulo do owner diverge do de ana e o consenso vira disputa.
    const labelForm = screen.getByRole("form", { name: "Rotular o caso" });
    await events.selectOptions(within(labelForm).getByLabelText("Regra"), "ARQ-014");
    await events.click(within(labelForm).getByLabelText("Não atende"));
    await events.type(within(labelForm).getByLabelText("Justificativa"), "Não diz por que migrar.");
    await events.click(within(labelForm).getByRole("button", { name: "Gravar rótulo" }));
    expect(await within(ruleCard("ARQ-014")).findByText("Disputa")).toBeInTheDocument();
    expect(within(ruleCard("ARQ-014")).getByText("Não diz por que migrar.")).toBeInTheDocument();
    expect(api.labels.filter((label) => label.case_id === "case-9")).toHaveLength(2);

    // Criticar o rótulo de ana, propondo outro veredito.
    await events.click(screen.getByText("Criticar este caso ou um rótulo"));
    const critiqueForm = screen.getByRole("form", { name: "Abrir crítica" });
    await events.selectOptions(within(critiqueForm).getByLabelText("Alvo"), "Rótulo de ana para ARQ-014 (Atende)");
    await events.selectOptions(within(critiqueForm).getByLabelText("Tipo"), "Rótulo errado");
    await events.click(within(critiqueForm).getByLabelText("Não atende"));
    await events.type(within(critiqueForm).getByLabelText("Crítica"), "O último parágrafo fala de prazo, não de motivo.");
    await events.click(within(critiqueForm).getByRole("button", { name: "Abrir crítica" }));
    expect(await within(critiqueForm).findByText("Crítica aberta.")).toBeInTheDocument();
    expect(api.critiques[0]).toMatchObject({
      target: "label",
      target_id: "label-ana",
      kind: "label_wrong",
      proposed_verdict: "fail",
      suite_id: SUITE_ID,
      author: OWNER,
    });

    // Resolver como owner.
    await events.click(await screen.findByRole("link", { name: /Rótulo errado · rótulo/ }));
    expect(await screen.findByRole("heading", { name: "Crítica · Rótulo errado" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "caso case-9" })).toHaveAttribute("href", "/casos/case-9");
    const resolveForm = screen.getByRole("form", { name: "Resolver a crítica" });
    await events.click(within(resolveForm).getByLabelText("Aceitar"));
    await events.type(within(resolveForm).getByLabelText(/Nota/), "Concordo com a crítica.");
    await events.click(within(resolveForm).getByRole("button", { name: "Resolver crítica" }));
    expect(await screen.findByRole("heading", { name: "Resolução" })).toBeInTheDocument();
    expect(screen.getByText("Concordo com a crítica.")).toBeInTheDocument();
    expect(api.critiques[0]).toMatchObject({ status: "accepted", resolved_by: OWNER });

    // Aceitar o caso: com o rótulo de ana substituído, o consenso volta a ser acordo.
    await events.click(screen.getByRole("link", { name: "Arquiteto de Soluções (smoke)" }));
    await events.click(await screen.findByRole("link", { name: "Casos" }));
    await events.click(await screen.findByRole("link", { name: "case-9" }));
    expect(await screen.findByRole("heading", { name: "Caso case-9" })).toBeInTheDocument();
    expect(await within(ruleCard("ARQ-014")).findByText("Acordo:", { exact: false })).toBeInTheDocument();
    expect(within(ruleCard("ARQ-014")).getByText("Histórico de ana")).toBeInTheDocument();
    await events.click(screen.getByRole("button", { name: "Aceitar caso" }));
    expect(await screen.findByRole("button", { name: "Aposentar caso" })).toBeInTheDocument();
    expect(screen.getByText("Aceito", { selector: ".page-header .badge" })).toBeInTheDocument();
    expect(api.cases.get("case-9")?.status).toBe("accepted");
  });

  it("esconde de quem não é owner as ações de aceitar caso e resolver crítica", async () => {
    const api = apiWithProposedCase();
    api.critiques.push({
      id: "crit-1",
      suite_id: SUITE_ID,
      target: "case",
      target_id: "case-9",
      kind: "case_irrelevant",
      body: "Issue de teste.",
      proposed_verdict: null,
      author: "bia",
      status: "open",
      resolution_note: null,
      resolved_by: null,
      created_at: T0,
      resolved_at: null,
    });
    renderApp("/casos/case-9", { user: "bia", api });

    expect(await screen.findByRole("heading", { name: "Caso case-9" })).toBeInTheDocument();
    expect(await screen.findByRole("form", { name: "Rotular o caso" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /Caso irrelevante · caso/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aceitar caso" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Rejeitar caso" })).not.toBeInTheDocument();
  });

  it("quem não é owner vê a crítica, mas não o formulário de resolução", async () => {
    const api = apiWithProposedCase();
    api.critiques.push({
      id: "crit-1",
      suite_id: SUITE_ID,
      target: "case",
      target_id: "case-9",
      kind: "case_irrelevant",
      body: "Issue de teste.",
      proposed_verdict: null,
      author: "bia",
      status: "open",
      resolution_note: null,
      resolved_by: null,
      created_at: T0,
      resolved_at: null,
    });
    renderApp(`/gabaritos/${SUITE_ID}/criticas/crit-1`, { user: "bia", api });

    expect(await screen.findByRole("heading", { name: "Crítica · Caso irrelevante" })).toBeInTheDocument();
    expect(await screen.findByText("Só um responsável pelo gabarito resolve críticas.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Resolver a crítica" })).not.toBeInTheDocument();
  });
});
