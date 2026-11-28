import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

/** API falsa com os cinco agentes do workflow issue_completa. */
function withWorkflow(): FakeApi {
  const api = new FakeApi();
  api.agents.push(...fx.generators.map((agent) => ({ ...agent })), { ...fx.drPlanner });
  return api;
}

const cells = (row: HTMLElement) => within(row).getAllByRole("cell").map((cell) => cell.textContent);

/** Workflow de ana parado na proposta do ADR: DoR e arquitetura passaram. */
function waitingOnAdr(api: FakeApi): void {
  api.addWorkflowRun(
    "wf-1",
    "ana",
    [
      { status: "succeeded", run_id: "run-dor", overall: "pass" },
      { status: "succeeded", run_id: "run-arq", overall: "pass" },
      { status: "waiting", run_id: "run-adr", proposal_id: "prop-adr", proposal_status: "pending" },
    ],
    { issue_key: "PSR-2", status: "waiting", proposal_id: "prop-adr", attempts: 1 },
  );
  api.proposals.set("prop-adr", fx.pageProposal({ id: "prop-adr", run_id: "run-adr" }));
}

describe("execução de workflow", () => {
  it("o passo em espera fica em destaque e leva direto à proposta", async () => {
    const api = withWorkflow();
    waitingOnAdr(api);
    const { events, where } = renderApp("/execucoes/wf-1", { user: "ana", api });

    const notice = (await screen.findByText(/O passo adr abriu uma proposta de publicação/)).closest(".notice")!;
    expect(within(notice as HTMLElement).getByRole("link", { name: "Decidir a proposta" })).toHaveAttribute(
      "href",
      "/propostas/prop-adr",
    );
    const adr = screen.getByRole("listitem", { name: "3. Passo adr · Redator de ADR" });
    expect(adr).toHaveClass("step-waiting");
    expect(adr).toHaveTextContent("Aguardando decisão · proposta Aguardando decisão");
    const dor = screen.getByRole("listitem", { name: "1. Passo dor · Definition of Ready" });
    expect(dor).toHaveTextContent("Concluído · veredito Atende");
    expect(within(dor).getByRole("link", { name: "Ver a execução do passo dor" })).toHaveAttribute(
      "href",
      "/execucoes/run-dor",
    );
    expect(screen.queryByRole("button", { name: "Cancelar execução" })).not.toBeInTheDocument();

    await events.click(within(adr).getByRole("link", { name: "Decidir a proposta do passo adr" }));

    await waitFor(() => expect(where.pathname).toBe("/propostas/prop-adr"));
    expect(await screen.findByRole("button", { name: "Aprovar" })).toBeInTheDocument();
  });

  it("o passo pulado mostra o motivo, e os que não rodaram dizem onde o workflow parou", async () => {
    const api = withWorkflow();
    api.addWorkflowRun(
      "wf-1",
      "ana",
      [
        { status: "succeeded", run_id: "run-dor", overall: "fail" },
        { status: "skipped", reason: "step.dor.overall in [pass]: overall de dor é fail" },
        { status: "not_run", reason: "o workflow parou no passo arquitetura" },
        { status: "not_run", reason: "o workflow parou no passo arquitetura" },
        { status: "not_run", reason: "o workflow parou no passo arquitetura" },
      ],
      { status: "succeeded", attempts: 1, finished_at: fx.T0 },
    );
    renderApp("/execucoes/wf-1", { user: "ana", api });

    const skipped = await screen.findByRole("listitem", { name: "2. Passo arquitetura · Arquiteto de Soluções" });
    expect(skipped).toHaveTextContent("Pulado");
    expect(skipped).toHaveTextContent("Motivo: step.dor.overall in [pass]: overall de dor é fail");
    expect(within(skipped).queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByRole("listitem", { name: "1. Passo dor · Definition of Ready" })).toHaveTextContent(
      "Concluído · veredito Não atende",
    );
    expect(screen.getByRole("listitem", { name: "5. Passo dr · Planejador de DR" })).toHaveTextContent(
      "Não rodouMotivo: o workflow parou no passo arquitetura",
    );
  });

  it("o passo que falhou diz o erro, e o publicado leva à proposta aplicada", async () => {
    const api = withWorkflow();
    api.addWorkflowRun(
      "wf-1",
      "ana",
      [
        { status: "succeeded", run_id: "run-dor", overall: "pass" },
        { status: "succeeded", run_id: "run-arq", overall: "pass" },
        { status: "succeeded", run_id: "run-adr", proposal_id: "prop-adr", proposal_status: "applied" },
        { status: "failed", run_id: "run-dia", error_code: "llm_error" },
        { status: "not_applied", run_id: "run-dr", proposal_id: "prop-dr", proposal_status: "rejected" },
      ],
      { status: "succeeded", attempts: 1, finished_at: fx.T0 },
    );
    renderApp("/execucoes/wf-1", { user: "ana", api });

    const adr = await screen.findByRole("listitem", { name: "3. Passo adr · Redator de ADR" });
    expect(adr).toHaveTextContent("Concluído · proposta Aplicada");
    expect(within(adr).getByRole("link", { name: "Ver a proposta do passo adr" })).toHaveAttribute(
      "href",
      "/propostas/prop-adr",
    );
    expect(screen.getByRole("listitem", { name: "4. Passo diagramas · Diagramas de arquitetura" })).toHaveTextContent(
      "Erro do modelo de linguagem (código llm_error)",
    );
    expect(screen.getByRole("listitem", { name: "5. Passo dr · Planejador de DR" })).toHaveTextContent(
      "Proposta não aplicada · proposta Rejeitada",
    );
  });

  it("o run de um passo mostra o link de volta ao workflow", async () => {
    const api = withWorkflow();
    waitingOnAdr(api);
    api.addStepRun("run-adr", "ana", "wf-1", "adr", { kind: "generation", status: "waiting", proposal_id: "prop-adr" });
    const { events, where } = renderApp("/execucoes/run-adr", { user: "ana", api });

    const back = await screen.findByRole("link", { name: "execução do workflow" });
    expect(back.closest("p")).toHaveTextContent("Passo adr da execução do workflow.");
    expect(screen.getByText(/^Geração de artefato · pedida em · agente Redator de ADR$/)).toBeInTheDocument();

    await events.click(back);

    await waitFor(() => expect(where.pathname).toBe("/execucoes/wf-1"));
    expect(await screen.findByRole("heading", { name: "Passos" })).toBeInTheDocument();
  });

  it("a lista de execuções distingue o workflow dos passos dele", async () => {
    const api = withWorkflow();
    waitingOnAdr(api);
    api.addStepRun("run-dor", "ana", "wf-1", "dor", { issue_key: "PSR-2", status: "succeeded", overall: "pass" });
    renderApp("/execucoes", { user: "ana", api });

    const parent = (await screen.findByText(/Issue completa/)).closest("tr")!;
    expect(cells(parent).slice(0, 4)).toEqual(["PSR-2", "—", "Workflow de agentes · Issue completa", "Aguardando decisão"]);
    const child = screen.getByRole("link", { name: "Workflow do passo dor" }).closest("tr")!;
    expect(cells(child).slice(0, 3)).toEqual(["PSR-2", "Definition of Ready", "Avaliação · passo dor do workflow"]);
    expect(within(child).getByRole("link", { name: "Workflow do passo dor" })).toHaveAttribute("href", "/execucoes/wf-1");
  });

  it("cancelar aparece com o workflow na fila e sem nenhuma tentativa, e cancela", async () => {
    const api = withWorkflow();
    api.addWorkflowRun("wf-new", "ana", [], { attempts: 0 });
    api.frozen.add("wf-new");
    const { events } = renderApp("/execucoes/wf-new", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Cancelar execução" }));

    expect(await screen.findByText("Cancelada", { selector: ".run-status .badge" })).toBeInTheDocument();
    expect(api.requestsTo("POST", "/api/v1/runs/wf-new/cancel")).toHaveLength(1);
  });

  it("workflow de volta à fila depois de uma tentativa não oferece cancelar", async () => {
    const api = withWorkflow();
    api.addWorkflowRun("wf-back", "ana", [{ status: "succeeded", run_id: "run-dor", overall: "pass" }], { attempts: 1 });
    api.frozen.add("wf-back");
    renderApp("/execucoes/wf-back", { user: "ana", api });

    expect(await screen.findByText("Na fila", { selector: ".run-status .badge" })).toBeInTheDocument();
    expect(screen.getByRole("listitem", { name: "1. Passo dor · Definition of Ready" })).toHaveTextContent("Concluído");
    expect(screen.queryByRole("button", { name: "Cancelar execução" })).not.toBeInTheDocument();
  });
});
