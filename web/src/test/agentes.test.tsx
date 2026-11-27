import { cleanup, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import { dorMandate, mandateRecord } from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

const DOR = "definition_of_ready";

/** Achado fail da DOR-001: critérios de aceite ausentes. */
const DOR_FINDING: S["Finding"] = {
  mandate_id: "DOR-001",
  mandate_version: 1,
  status: "fail",
  rationale: "A Story não tem critérios de aceite.",
  evidence: [{ kind: "absent", field: "acceptance_criteria" }],
  reason: null,
};

/** API falsa com a DOR-001 aprovada e o Definition of Ready com ou sem propostas. */
function dorApi({ proposals = true } = {}): FakeApi {
  const api = new FakeApi();
  api.mandateVersions.push(mandateRecord(dorMandate));
  api.agents = api.agents.map((agent) => (agent.id === DOR ? { ...agent, proposals } : agent));
  return api;
}

describe("executar com mais de um agente", () => {
  it("escolhe o Definition of Ready pela lista do registry; a execução e a lista mostram o agente", async () => {
    const { api, events, where } = renderApp("/executar", { user: "ana", api: dorApi() });

    const agent = await screen.findByLabelText("Agente");
    expect(within(agent).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Arquiteto de Soluções",
      "Definition of Ready",
    ]);
    await events.selectOptions(agent, "Definition of Ready");
    expect(screen.getByText("Avalia se a Story está pronta para entrar na sprint.")).toBeInTheDocument();
    await events.type(screen.getByLabelText(/Issue do Jira/), "psr-601");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    expect(await screen.findByRole("heading", { name: "Execução · PSR-601" })).toBeInTheDocument();
    expect(where.pathname).toBe("/execucoes/run-1");
    expect(api.requestsTo("POST", `/api/v1/agents/${DOR}/runs`)).toHaveLength(1);
    expect(api.requestsTo("POST", "/api/v1/agents/solution_architect/runs")).toHaveLength(0);
    expect(await screen.findByText(/^Avaliação · pedida em · agente Definition of Ready$/)).toBeInTheDocument();

    await events.click(screen.getByRole("link", { name: "Execuções" }));
    const row = (await screen.findByRole("link", { name: "PSR-601" })).closest("tr")!;
    expect(within(row).getByRole("cell", { name: "Definition of Ready" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Agente" })).toBeInTheDocument();
  });

  it("Propor correção só aparece quando o agente da execução propõe", async () => {
    const api = dorApi({ proposals: false });
    api.addFinishedRun("run-dor", "ana", [DOR_FINDING], DOR);
    api.addFinishedRun("run-sa", "ana");
    renderApp("/execucoes/run-dor", { user: "ana", api });

    expect(await screen.findByText(/· agente Definition of Ready$/)).toBeInTheDocument();
    const card = screen.getByRole("heading", { name: /^Regra DOR-001 v1/ }).closest("li")!;
    expect(within(card).getByText("Não atende")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Concordo com o achado da regra DOR-001" })).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /Propor correção/ })).not.toBeInTheDocument();

    cleanup();
    renderApp("/execucoes/run-sa", { user: "ana", api });
    expect(await screen.findByRole("button", { name: "Propor correção para a regra ARQ-014" })).toBeInTheDocument();
  });
});
