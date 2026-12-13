import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

const MODEL = { model_alias: "avaliacao-padrao", usage: { input_tokens: 1200, output_tokens: 300 } };
const SOURCE = { sourceRunId: "run-src", mandateId: "ARQ-014" };

function withGenerators(): FakeApi {
  const api = new FakeApi();
  api.agents.push(...fx.generators.map((agent) => ({ ...agent })), { ...fx.drPlanner });
  return api;
}

function finishedWorkflow(api: FakeApi): void {
  api.addWorkflowRun(
    "run-wf",
    "ana",
    [
      { status: "succeeded", run_id: "run-dor", overall: "pass" },
      { status: "succeeded", run_id: "run-arq", overall: "fail" },
    ],
    { issue_key: "PSR-2", status: "succeeded", attempts: 1, finished_at: fx.T0 },
  );
}

async function purgedNotice(): Promise<HTMLElement> {
  const title = await screen.findByText(/^Conteúdo expirado pela retenção em/);
  return title.closest<HTMLElement>("[role=note]")!;
}

const supportFact = (term: string) => screen.getByText(term).nextElementSibling;

describe("execução expirada pela retenção", () => {
  it.each([
    {
      kind: "avaliação",
      runId: "run-a",
      arrange: (api: FakeApi) => {
        api.addFinishedRun("run-a", "ana");
        Object.assign(api.runs.get("run-a")!.detail, MODEL);
      },
      gone: "Saíram a cópia da issue lida do Jira, os achados e a linha do tempo.",
    },
    {
      kind: "geração",
      runId: "run-g",
      arrange: (api: FakeApi) => {
        api.addFinishedRun("run-g", "ana", [], "adr_writer");
        const run = api.runs.get("run-g")!;
        Object.assign(run.detail, { kind: "generation", overall: null, evaluation: null, snapshot: null, proposal_id: "prop-g", ...MODEL });
        run.events.push({ id: 9, run_id: "run-g", at: fx.T0, kind: "node_finished", node: "load_context", detail: api.contextDetail });
      },
      gone: "Saiu a linha do tempo, com o contexto lido do Confluence.",
    },
    {
      kind: "workflow",
      runId: "run-wf",
      arrange: finishedWorkflow,
      gone: "Saiu a linha do tempo. Ficam a situação e os passos, cada um com a própria execução.",
    },
    {
      kind: "passo de workflow",
      runId: "run-arq",
      arrange: (api: FakeApi) => {
        finishedWorkflow(api);
        const evaluation = fx.evaluation("PSR-2");
        api.addStepRun("run-arq", "ana", "run-wf", "arquitetura", {
          issue_key: "PSR-2",
          status: "succeeded",
          overall: evaluation.overall,
          evaluation,
          snapshot: fx.snapshot("PSR-2"),
          finished_at: fx.T0,
          ...MODEL,
        });
      },
      gone: "Saíram a cópia da issue lida do Jira, os achados e a linha do tempo.",
    },
    {
      kind: "proposta",
      runId: "run-p",
      arrange: (api: FakeApi) => {
        api.addFinishedRun("run-src", "ana");
        api.addProposalRun("run-p", "ana", SOURCE, "applied");
        Object.assign(api.runs.get("run-p")!.detail, MODEL);
      },
      gone: "Saiu a linha do tempo. Ficam a situação, o link da proposta, o modelo e o uso de tokens.",
    },
  ])("$kind: avisa o que saiu e mostra o que ficou", async ({ runId, arrange, gone }) => {
    const api = withGenerators();
    arrange(api);
    api.expireRun(runId);
    renderApp(`/execucoes/${runId}`, { user: "ana", api });

    const notice = await purgedNotice();
    expect(notice).toHaveTextContent(gone);
    expect(screen.getByText("Concluída", { selector: ".run-status .badge" })).toBeInTheDocument();
    expect(screen.queryByText("Nenhum evento ainda.")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Linha do tempo" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Contexto lido" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Achados" })).not.toBeInTheDocument();
    const run = api.runs.get(runId)!.detail;
    if (run.steps) expect(screen.getByRole("heading", { name: "Passos" })).toBeInTheDocument();
    if (run.model_alias) {
      expect(supportFact("Modelo (alias)")).toHaveTextContent("avaliacao-padrao");
      expect(supportFact("Tokens")).toHaveTextContent("1200 de entrada, 300 de saída");
    }
  });

  it("avaliação expirada lista as propostas pedidas, que antes só apareciam nos achados", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-src", "ana");
    api.addProposalRun("run-p", "ana", SOURCE, "applied");
    api.expireRun("run-src");
    renderApp("/execucoes/run-src", { user: "ana", api });

    await purgedNotice();
    expect(screen.queryByRole("heading", { name: "Achados" })).not.toBeInTheDocument();
    const requested = screen.getByRole("heading", { name: "Propostas pedidas" }).closest("section")!;
    const [item] = within(requested).getAllByRole("listitem");
    expect(item).toHaveTextContent("Regra ARQ-014");
    expect(item).toHaveTextContent("Proposta de correção: Aplicada");
    expect(within(item).getByRole("link", { name: "Ver a proposta para a regra ARQ-014" })).toHaveAttribute(
      "href",
      "/propostas/prop-run-p",
    );
  });

  it("avaliação expirada sem proposta pedida não mostra a lista", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-src", "ana");
    api.expireRun("run-src");
    renderApp("/execucoes/run-src", { user: "ana", api });

    await purgedNotice();
    expect(screen.queryByRole("heading", { name: "Propostas pedidas" })).not.toBeInTheDocument();
  });

  it("a lista de execuções diz que o veredito expirou só na avaliação", async () => {
    const api = withGenerators();
    api.addFinishedRun("run-a", "ana");
    api.addFinishedRun("run-g", "ana", [], "adr_writer");
    Object.assign(api.runs.get("run-g")!.detail, { kind: "generation", overall: null, evaluation: null, snapshot: null });
    api.expireRun("run-a");
    api.expireRun("run-g");
    renderApp("/execucoes", { user: "ana", api });

    const rows = await screen.findAllByRole("row");
    const verdicts = rows.slice(1).map((row) => within(row).getAllByRole("cell")[4].textContent);
    expect(verdicts).toEqual(["expirado pela retenção", "—"]);
  });

  it.each([
    ["feedback", /Concordo com o achado da regra ARQ-014/, "/api/v1/runs/run-1/findings/ARQ-014/feedback"],
    ["pedido de proposta", /Propor correção para a regra ARQ-014/, "/api/v1/runs/run-1/findings/ARQ-014/proposals"],
  ])("%s em execução que expirou depois de a tela abrir: a tela relê e avisa", async (_, button, route) => {
    const api = new FakeApi();
    api.addFinishedRun("run-1", "ana");
    const { events } = renderApp("/execucoes/run-1", { user: "ana", api });

    const action = await screen.findByRole("button", { name: button });
    api.expireRun("run-1");
    await events.click(action);

    expect(await purgedNotice()).toHaveTextContent("os achados");
    expect(screen.queryByRole("heading", { name: "Achados" })).not.toBeInTheDocument();
    expect(api.requestsTo("POST", route)).toHaveLength(1);
    expect(api.runs.get("run-1")!.detail.feedback).toEqual([]);
    expect(api.runs.size).toBe(1);
  });
});

describe("proposta expirada pela retenção", () => {
  it("de campo: mostra só o valor proposto, sem diff contra um texto-base que saiu", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-src", "ana");
    api.addProposalRun("run-p", "ana", SOURCE, "applied");
    api.expireProposal("prop-run-p");
    renderApp("/propostas/prop-run-p", { user: "ana", api });

    expect(await purgedNotice()).toHaveTextContent(
      "Saiu o texto que o campo tinha quando a proposta foi aberta, por isso não há mais diferenças.",
    );
    const value = screen.getByRole("heading", { name: "Valor proposto para o campo Descrição" }).closest("section")!;
    expect(value).toHaveTextContent("Contexto: o banco atual sai de suporte em março.");
    expect(screen.queryByRole("heading", { name: /O que muda no campo/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/O campo estava vazio/)).not.toBeInTheDocument();
  });

  it("de página: avisa que o texto-base e os anexos saíram e mantém o texto proposto", async () => {
    const api = withGenerators();
    const page = fx.pageProposal({ id: "prop-adr", status: "applied", base_text: "Versão anterior da página." });
    api.proposals.set("prop-adr", { ...page, payload: { ...page.payload, base_version: 4 } });
    api.expireProposal("prop-adr");
    renderApp("/propostas/prop-adr", { user: "ana", api });

    expect(await purgedNotice()).toHaveTextContent(
      "Saíram o texto que a página tinha quando a proposta foi aberta e os anexos.",
    );
    expect(screen.queryByRole("heading", { name: "O que muda na página" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Diagramas e anexos" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Conteúdo novo da página" }).closest("section")).toHaveTextContent(
      "C4 nível 1 (contexto): Sistema de pedidos",
    );
    expect(screen.getByText("Página").nextElementSibling).toHaveTextContent("Existente, na versão 4.");
  });
});
