import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

function withGenerators(): FakeApi {
  const api = new FakeApi();
  api.agents.push(...fx.generators.map((agent) => ({ ...agent })));
  return api;
}

const runBodies = (api: FakeApi, agentId: string) =>
  api.requestsTo("POST", `/api/v1/agents/${agentId}/runs`).map((request) => request.body as S["CreateRun"]);

describe("pedir uma geração", () => {
  it("o agente de diagramas oferece os seis tipos com o padrão marcado e manda os escolhidos", async () => {
    const api = withGenerators();
    const { events, where } = renderApp("/executar", { user: "ana", api });

    await events.selectOptions(await screen.findByLabelText("Agente"), "Diagramas de arquitetura");
    expect(screen.getByText(/A geração lê a issue e as páginas do Confluence ligadas a ela/)).toBeInTheDocument();
    const kinds = screen.getByRole("group", { name: "Tipos de diagrama" });
    const boxes = within(kinds).getAllByRole("checkbox");
    expect(boxes.map((box) => box.closest("label")!.textContent)).toEqual([
      "Infraestrutura na nuvem",
      "Infraestrutura on-premises",
      "C4 nível 1 (contexto)",
      "C4 nível 2 (contêineres)",
      "Workflow numerado",
      "Diagrama de sequência",
    ]);
    expect(boxes.filter((box) => (box as HTMLInputElement).checked).map((box) => box.closest("label")!.textContent)).toEqual([
      "C4 nível 1 (contexto)",
      "C4 nível 2 (contêineres)",
    ]);

    await events.click(within(kinds).getByLabelText("C4 nível 1 (contexto)"));
    await events.click(within(kinds).getByLabelText("C4 nível 2 (contêineres)"));
    await events.type(screen.getByLabelText(/Issue do Jira/), "psr-2");
    expect(screen.getByRole("button", { name: "Executar" })).toBeDisabled();
    for (const label of ["Diagrama de sequência", "Infraestrutura na nuvem", "C4 nível 1 (contexto)"]) {
      await events.click(within(kinds).getByLabelText(label));
    }
    await events.click(screen.getByRole("button", { name: "Executar" }));

    await waitFor(() => expect(where.pathname).toBe("/execucoes/run-1"));
    expect(runBodies(api, "architecture_diagrams")[0].input).toEqual({
      issue_key: "PSR-2",
      options: { diagram_kinds: ["infra_cloud", "c4_context", "sequence"] },
    });
    expect(await screen.findByText(/^Geração de artefato · pedida em/)).toBeInTheDocument();
  });

  it("agente sem opções não mostra tipos nem manda options", async () => {
    const api = withGenerators();
    const { events, where } = renderApp("/executar", { user: "ana", api });

    await events.selectOptions(await screen.findByLabelText("Agente"), "Redator de ADR");
    expect(screen.queryByRole("group", { name: "Tipos de diagrama" })).not.toBeInTheDocument();
    await events.type(screen.getByLabelText(/Issue do Jira/), "PSR-2");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    await waitFor(() => expect(where.pathname).toBe("/execucoes/run-1"));
    expect(runBodies(api, "adr_writer")[0].input).toEqual({ issue_key: "PSR-2" });
  });

  it("a execução mostra o contexto lido: páginas usadas, cortadas e ignoradas com o motivo", async () => {
    const api = withGenerators();
    api.contextDetail = {
      pages: "1001,1003",
      truncated: "1003",
      skipped: "https://org.atlassian.net/wiki/x/Ab:unresolved,1002:unreadable",
      chars: 4200,
    };
    const { events } = renderApp("/executar", { user: "ana", api });
    await events.selectOptions(await screen.findByLabelText("Agente"), "Redator de ADR");
    await events.type(screen.getByLabelText(/Issue do Jira/), "PSR-2");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    expect(await screen.findByText("Aguardando decisão", { selector: ".run-status .badge" })).toBeInTheDocument();
    const context = screen.getByRole("heading", { name: "Contexto lido" }).parentElement!;
    expect(context).toHaveTextContent("2 páginas do Confluence usadas, com 4200 caracteres de texto; 2 ignoradas.");
    expect(within(context).getByRole("list", { name: "Páginas usadas" })).toHaveTextContent(
      "Página 1001Página 1003 · cortada pelo limite de texto",
    );
    const skipped = within(context).getAllByRole("listitem").slice(2).map((item) => item.textContent);
    expect(skipped).toEqual([
      "https://org.atlassian.net/wiki/x/Ab: o link não diz o id da página (link curto)",
      "1002: você não lê a página no Confluence, ou ela não existe",
    ]);
    expect(screen.getByText(/O agente gerou o artefato e abriu uma proposta de publicação no Confluence/)).toBeInTheDocument();
  });

  it("sem página ligada, diz que o agente usou só a issue", async () => {
    const api = withGenerators();
    api.contextDetail = { pages: "", truncated: "", skipped: "", chars: 0 };
    const { events } = renderApp("/executar", { user: "ana", api });
    await events.selectOptions(await screen.findByLabelText("Agente"), "Redator de ADR");
    await events.type(screen.getByLabelText(/Issue do Jira/), "PSR-2");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    const heading = await screen.findByRole("heading", { name: "Contexto lido" });
    expect(heading.parentElement).toHaveTextContent("Nenhuma página do Confluence ligada à issue: o agente usou só a issue.");
  });
});

describe("listas com geração e publicação", () => {
  it("a lista de propostas diz o tipo e mostra o título da página no lugar do campo", async () => {
    const api = withGenerators();
    api.proposals.set("prop-f", fx.proposal({ id: "prop-f", created_at: "2026-11-27T09:00:00Z" }));
    api.proposals.set("prop-p", fx.pageProposal({ id: "prop-p", status: "applied", page_url: api.pageUrl }));
    renderApp("/propostas", { user: "ana", api });

    const page = (await screen.findByRole("cell", { name: fx.PAGE_TITLE })).closest("tr")!;
    expect(within(page).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
      "PSR-2",
      "Publicação no Confluence",
      fx.PAGE_TITLE,
      "—",
      "Publicada no Confluence",
      expect.stringMatching(/^28\/11\/2026/),
    ]);
    const field = screen.getByRole("cell", { name: "Descrição" }).closest("tr")!;
    expect(within(field).getAllByRole("cell").map((cell) => cell.textContent).slice(0, 5)).toEqual([
      "PSR-431",
      "Correção de campo",
      "Descrição",
      "ARQ-014",
      "Aguardando decisão",
    ]);
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Issue",
      "Tipo",
      "Campo ou página",
      "Regra",
      "Status",
      "Vence em",
    ]);
  });

  it("a lista de execuções diz que a execução é uma geração e de qual agente", async () => {
    const api = withGenerators();
    const { events } = renderApp("/executar", { user: "ana", api });
    await events.selectOptions(await screen.findByLabelText("Agente"), "Redator de ADR");
    await events.type(screen.getByLabelText(/Issue do Jira/), "PSR-2");
    await events.click(screen.getByRole("button", { name: "Executar" }));
    await screen.findByRole("heading", { name: "Execução · PSR-2" });

    await events.click(screen.getByRole("link", { name: "Execuções" }));

    const row = (await screen.findByRole("link", { name: "PSR-2" })).closest("tr")!;
    expect(within(row).getAllByRole("cell").map((cell) => cell.textContent).slice(0, 3)).toEqual([
      "PSR-2",
      "Redator de ADR",
      "Geração de artefato",
    ]);
  });
});
