import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

/** API falsa com os cinco agentes do workflow issue_completa. */
function withWorkflow(): FakeApi {
  const api = new FakeApi();
  api.agents.push(...fx.generators.map((agent) => ({ ...agent })), { ...fx.drPlanner });
  return api;
}

const cells = (row: HTMLElement) => within(row).getAllByRole("cell").map((cell) => cell.textContent);
const workflowBodies = (api: FakeApi) =>
  api.requestsTo("POST", "/api/v1/workflows/issue_completa/runs").map((request) => request.body as S["CreateWorkflowRun"]);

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

describe("executar workflow", () => {
  it("manda a issue e só as opções que mudaram, e acompanha a execução por polling", async () => {
    const api = withWorkflow();
    const { events, where } = renderApp("/executar-workflow", { user: "ana", api });

    const step = await screen.findByRole("group", { name: "Passo diagramas · Diagramas de arquitetura" });
    const kinds = within(step).getByRole("group", { name: "Tipos de diagrama" });
    const checked = within(kinds)
      .getAllByRole("checkbox")
      .filter((box) => (box as HTMLInputElement).checked)
      .map((box) => box.closest("label")!.textContent);
    expect(checked).toEqual(["C4 nível 1 (contexto)", "C4 nível 2 (contêineres)"]);
    expect(screen.queryByRole("group", { name: /^Passo adr/ })).not.toBeInTheDocument();

    await events.type(screen.getByLabelText(/Issue do Jira/), "psr-2");
    await events.click(within(kinds).getByLabelText("Diagrama de sequência"));
    await events.click(screen.getByRole("button", { name: "Executar workflow" }));

    await waitFor(() => expect(where.pathname).toBe("/execucoes/run-1"));
    expect(workflowBodies(api)[0].input).toEqual({
      issue_key: "PSR-2",
      options_by_step: { diagramas: { diagram_kinds: ["c4_context", "c4_container", "sequence"] } },
    });
    expect(await screen.findByText(/^Workflow de agentes · pedida em · workflow Issue completa$/)).toBeInTheDocument();
    expect(await screen.findByText("Em andamento", { selector: ".run-status .badge" })).toBeInTheDocument();
    const first = screen.getByRole("listitem", { name: "1. Passo dor · Definition of Ready" });
    expect(within(first).getByText("Em andamento")).toBeInTheDocument();
    expect(screen.getByRole("listitem", { name: "5. Passo dr · Planejador de DR" })).toHaveTextContent(
      "Ainda não começou",
    );
  });

  it("sem mudar as opções, o pedido não troca nada do TOML", async () => {
    const api = withWorkflow();
    const { events, where } = renderApp("/executar-workflow?issue=PSR-2", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Executar workflow" }));

    await waitFor(() => expect(where.pathname).toBe("/execucoes/run-1"));
    expect(workflowBodies(api)[0].input).toEqual({ issue_key: "PSR-2", options_by_step: {} });
  });

  it("as opções seguem o esquema do agente: sem nenhum tipo de diagrama não dá para executar", async () => {
    const { events } = renderApp("/executar-workflow", { user: "ana", api: withWorkflow() });

    const kinds = within(await screen.findByRole("group", { name: /^Passo diagramas/ })).getByRole("group", {
      name: "Tipos de diagrama",
    });
    expect(kinds).toHaveAccessibleDescription(/Marque pelo menos 1\. O que o workflow usa neste passo vem marcado\./);
    await events.type(screen.getByLabelText(/Issue do Jira/), "PSR-2");
    await events.click(within(kinds).getByLabelText("C4 nível 1 (contexto)"));
    await events.click(within(kinds).getByLabelText("C4 nível 2 (contêineres)"));

    expect(screen.getByRole("button", { name: "Executar workflow" })).toBeDisabled();
  });

  it("um 422 da API mostra o erro no campo da issue", async () => {
    const api = withWorkflow();
    const { events, where } = renderApp("/executar-workflow", { user: "ana", api });

    await events.type(await screen.findByLabelText(/Issue do Jira/), "PSR-0");
    await events.click(screen.getByRole("button", { name: "Executar workflow" }));

    const issue = screen.getByLabelText(/Issue do Jira/);
    await waitFor(() => expect(issue).toHaveAttribute("aria-invalid", "true"));
    expect(issue).toHaveAccessibleDescription(
      /A API recusou a chave: use o formato PROJETO-número, como PSR-431\. Detalhe: String should match pattern '\^\[A-Z\]\[A-Z0-9_\]\*-\[1-9\]\[0-9\]\*\$'/,
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(where.pathname).toBe("/executar-workflow");

    await events.clear(issue);
    expect(issue).not.toHaveAttribute("aria-invalid");
    await events.type(issue, "PSR-2");
    await events.click(screen.getByRole("button", { name: "Executar workflow" }));
    await waitFor(() => expect(where.pathname).toBe("/execucoes/run-1"));
  });

  it("um 422 de outro campo aparece no aviso com a mensagem da API", async () => {
    const api = withWorkflow();
    api.fail("POST /api/v1/workflows/issue_completa/runs", 422, "validation_error", "o workflow issue_completa não tem o passo xpto");
    const { events } = renderApp("/executar-workflow?issue=PSR-2", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Executar workflow" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A API recusou o pedido. Confira as opções dos passos.");
    expect(alert).toHaveTextContent("o workflow issue_completa não tem o passo xpto");
    expect(screen.getByLabelText(/Issue do Jira/)).not.toHaveAttribute("aria-invalid");
  });

  it("um 409 de Jira sem conexão diz o que fazer e leva à conexão", async () => {
    const api = withWorkflow();
    api.fail("POST /api/v1/workflows/issue_completa/runs", 409, "jira_not_connected", "conecte o Jira primeiro");
    const { events } = renderApp("/executar-workflow?issue=PSR-2", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Executar workflow" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Conecte o Jira antes de executar: cada agente lê a issue com o seu acesso.");
    expect(within(alert).getByRole("link", { name: "Conectar o Jira" })).toHaveAttribute("href", "/jira");
  });
});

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
