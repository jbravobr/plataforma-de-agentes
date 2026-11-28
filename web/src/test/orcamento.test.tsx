import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

/** A mensagem do 429 no formato de src/plataforma/budget.py, com a chave do orçamento. */
const refusal = (key: string) =>
  `o orçamento diário de ${key} acabou: US$ 20.0000 gastos hoje (UTC), mais US$ 0.5000 reservados para o que está pendente, de um limite de US$ 20.0000 (valores provisórios)`;

async function budgetNotice(): Promise<HTMLElement> {
  const title = await screen.findByText("Orçamento diário esgotado");
  expect(title).toHaveClass("notice-title");
  const notice = title.closest<HTMLElement>("[role=alert]")!;
  expect(notice).toHaveTextContent("US$ 20.0000 gastos hoje (UTC)");
  expect(notice).toHaveTextContent("de um limite de US$ 20.0000");
  expect(notice).toHaveTextContent("O teto de gasto vale por dia em UTC e zera à 0h UTC. O que já está na fila continua.");
  expect(notice).toHaveTextContent("budget_exceeded");
  return notice;
}

describe("orçamento diário esgotado (429)", () => {
  it("executar agente diz que o orçamento acabou, com o gasto e o limite", async () => {
    const api = new FakeApi();
    api.fail("POST /api/v1/agents/solution_architect/runs", 429, "budget_exceeded", refusal("solution_architect"));
    const { events, where } = renderApp("/executar", { user: "ana", api });

    await events.type(await screen.findByLabelText(/Issue do Jira/), "PSR-431");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    expect(await budgetNotice()).toHaveTextContent("o orçamento diário de solution_architect acabou");
    expect(where.pathname).toBe("/executar");
  });

  it("executar workflow mostra o mesmo aviso no lugar do título da tela", async () => {
    const api = new FakeApi();
    api.agents.push(...fx.generators.map((agent) => ({ ...agent })), { ...fx.drPlanner });
    api.fail("POST /api/v1/workflows/issue_completa/runs", 429, "budget_exceeded", refusal("definition_of_ready"));
    const { events } = renderApp("/executar-workflow?issue=PSR-2", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Executar workflow" }));

    expect(await budgetNotice()).toHaveTextContent("o orçamento diário de definition_of_ready acabou");
    expect(screen.queryByText("A execução não foi criada")).not.toBeInTheDocument();
  });

  it("rodar o gabarito mostra o aviso do orçamento do agente da suite", async () => {
    const api = new FakeApi();
    api.fail(`POST /api/v1/suites/${fx.SUITE_ID}/eval-runs`, 429, "budget_exceeded", refusal("solution_architect"));
    const { events } = renderApp(`/gabaritos/${fx.SUITE_ID}/execucoes`, { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Executar o gabarito" }));

    expect(await budgetNotice()).toHaveTextContent("o orçamento diário de solution_architect acabou");
    expect(api.evalRuns.size).toBe(0);
  });

  it("o pedido novo ao Builder mostra o aviso do orçamento builder", async () => {
    const api = new FakeApi();
    api.fail("POST /api/v1/builder/requests", 429, "budget_exceeded", refusal("builder"));
    const { events } = renderApp("/builder", { user: "ana", api });

    await events.type(await screen.findByLabelText("O que você quer?"), "quero um workflow só de ADR");
    await events.click(screen.getByRole("button", { name: "Pedir ao Builder" }));

    expect(await budgetNotice()).toHaveTextContent("o orçamento diário de builder acabou");
    expect(api.builderRequests.size).toBe(0);
  });

  it("uma mensagem na conversa com o Builder mostra o aviso do orçamento builder", async () => {
    const api = new FakeApi();
    const { events } = renderApp("/builder", { user: "ana", api });
    await events.type(await screen.findByLabelText("O que você quer?"), "melhore a plataforma");
    await events.click(screen.getByRole("button", { name: "Pedir ao Builder" }));
    await screen.findByRole("heading", { name: "Recomendação", level: 2 });
    const [request] = [...api.builderRequests.values()];
    api.fail(`POST /api/v1/builder/requests/${request.id}/messages`, 429, "budget_exceeded", refusal("builder"));

    await events.type(screen.getByLabelText("Responder ao Builder"), "quero um workflow só de ADR");
    await events.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await budgetNotice()).toHaveTextContent("o orçamento diário de builder acabou");
    expect(request.messages).toHaveLength(2);
  });
});
