import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import { dorMandate, mandateRecord, OWNER, smokeSuite } from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

const DOR = "definition_of_ready";
const ROVO_YAML = readFileSync(resolve(__dirname, "../../../tests/fixtures/rovo/prompts.yaml"), "utf8");

const versionHeading = () => screen.findByRole("heading", { level: 2, name: /^Versão v\d+ · / });
const factAfter = (term: string) => screen.getByText(term, { selector: "dt" }).nextElementSibling;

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

describe("regras por agente", () => {
  it("Nova regra marca os agentes pela lista do registry, manda agents e o detalhe mostra o agente", async () => {
    const { api, events } = renderApp("/regras/nova", { user: "ana" });

    const form = within(await screen.findByRole("form", { name: "Nova regra" }));
    await events.type(form.getByLabelText("Identificador"), "DOR-010");
    await events.type(form.getByLabelText("Título"), "Estimativa registrada");
    await events.type(form.getByLabelText("Texto"), "A Story tem estimativa.");
    const create = form.getByRole("button", { name: "Criar rascunho" });
    expect(create).toBeDisabled();
    const choice = within(form.getByRole("group", { name: "Agentes" }));
    await choice.findByLabelText("Definition of Ready");
    expect(choice.getAllByRole("checkbox").map((box) => box.parentElement?.textContent)).toEqual([
      "Arquiteto de Soluções",
      "Definition of Ready",
    ]);
    await events.click(choice.getByLabelText("Definition of Ready"));
    await events.click(create);

    expect(await versionHeading()).toHaveTextContent("Versão v1 · Rascunho");
    expect(api.requestsTo("POST", "/api/v1/mandates")[0].body).toMatchObject({ id: "DOR-010", agents: [DOR] });
    expect(factAfter("Agentes")).toHaveTextContent("Definition of Ready");
  });

  it("a lista mostra os agentes de cada regra e filtra por agente com ?agent=", async () => {
    const api = dorApi();
    const { events } = renderApp("/regras", { user: "ana", api });

    const row = async (id: string) => within(await screen.findByRole("row", { name: new RegExp(`^${id}`) }));
    expect(await (await row("DOR-001")).findByRole("cell", { name: "Definition of Ready" })).toBeInTheDocument();
    expect(await (await row("ARQ-014")).findByRole("cell", { name: "Arquiteto de Soluções" })).toBeInTheDocument();

    await events.selectOptions(screen.getByLabelText("Agente"), "Definition of Ready");
    await waitFor(() => expect(screen.queryByRole("row", { name: /^ARQ-014/ })).not.toBeInTheDocument());
    expect(screen.getByRole("row", { name: /^DOR-001/ })).toBeInTheDocument();
    const filtered = api.requestsTo("GET", "/api/v1/mandates").filter((request) => request.query.get("agent") === DOR);
    expect(filtered).toHaveLength(1);
  });

  it("409 unknown_agent explica a recusa; o rascunho troca o agente que saiu do registry e vai para revisão", async () => {
    const api = dorApi();
    api.mandateVersions.push(
      {
        ...mandateRecord({ ...dorMandate, id: "DOR-020", status: "draft", agents: ["dor_antigo"] }),
        created_by: "ana",
      },
    );
    const { events } = renderApp("/regras/DOR-020", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Enviar para revisão" }));
    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent(
      "Um agente da regra não existe na plataforma. Edite o rascunho e marque só agentes da lista.",
    );
    expect(refused).toHaveTextContent("DOR-020: agente(s) fora de agents/: dor_antigo");
    expect(refused).toHaveTextContent("Código do erro unknown_agent");

    await events.click(screen.getByRole("button", { name: "Editar rascunho" }));
    const form = within(screen.getByRole("form", { name: "Rascunho v1" }));
    const stale = form.getByLabelText("dor_antigo · agente que não existe na plataforma");
    expect(stale).toBeChecked();
    await events.click(stale);
    await events.click(await form.findByLabelText("Definition of Ready"));
    await events.click(form.getByRole("button", { name: "Salvar rascunho" }));

    await waitFor(() => expect(api.requestsTo("PATCH", "/api/v1/mandates/DOR-020/versions/1")).toHaveLength(1));
    expect(api.requestsTo("PATCH", "/api/v1/mandates/DOR-020/versions/1")[0].body).toMatchObject({ agents: [DOR] });
    await events.click(await screen.findByRole("button", { name: "Enviar para revisão" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v1 · Em revisão"));
    expect(factAfter("Agentes")).toHaveTextContent("Definition of Ready");
  });

  it("a importação Rovo pede a escolha do agente das regras novas, sem pré-escolher um", async () => {
    const { api, events } = renderApp("/regras/importar", { user: "ana" });

    const agent = await screen.findByLabelText("Agente");
    await events.click(screen.getByLabelText("YAML dos prompts"));
    await events.paste(ROVO_YAML);
    expect(agent).toHaveValue("");
    expect(screen.getByRole("button", { name: "Importar" })).toBeDisabled();
    await events.selectOptions(agent, "Definition of Ready");
    await events.click(screen.getByRole("button", { name: "Importar" }));

    const result = (await screen.findByRole("heading", { name: "Resultado da importação" })).parentElement!;
    expect(within(result).getByRole("status")).toHaveTextContent("2 criados e 0 ignorados");
    expect(api.requestsTo("POST", "/api/v1/mandates/import")[0].query.get("agent")).toBe(DOR);
    await events.click(within(result).getByRole("link", { name: "ROVO-1" }));
    expect(await versionHeading()).toHaveTextContent("Versão v1 · Rascunho");
    expect(factAfter("Agentes")).toHaveTextContent("Definition of Ready");
  });
});

describe("gabaritos por agente", () => {
  it("a lista e a página do gabarito mostram o agente pelo nome", async () => {
    const api = dorApi();
    const dorSuite = { ...smokeSuite(), id: "definition_of_ready-smoke", name: "Definition of Ready (smoke)" };
    api.suites.set(dorSuite.id, { ...dorSuite, agent_id: DOR, mandate_ids: ["DOR-001"] });
    const { events } = renderApp("/gabaritos", { user: "ana", api });

    const dorRow = (await screen.findByRole("link", { name: "Definition of Ready (smoke)" })).closest("tr")!;
    expect(await within(dorRow).findByRole("cell", { name: "Definition of Ready" })).toBeInTheDocument();
    const saRow = screen.getByRole("link", { name: "Arquiteto de Soluções (smoke)" }).closest("tr")!;
    expect(within(saRow).getByRole("cell", { name: "Arquiteto de Soluções" })).toBeInTheDocument();

    await events.click(within(dorRow).getByRole("link", { name: "Definition of Ready (smoke)" }));
    expect(await screen.findByRole("heading", { name: "Definition of Ready (smoke)", level: 1 })).toBeInTheDocument();
    expect(screen.getByText(/· agente Definition of Ready ·/)).toBeInTheDocument();
  });

  it("o formulário só oferece as regras do agente escolhido e trocar o agente tira as de outro", async () => {
    const { api, events, where } = renderApp("/gabaritos/novo", { user: OWNER, api: dorApi() });

    const form = within(await screen.findByRole("form", { name: "Configuração do gabarito" }));
    const rules = within(form.getByRole("group", { name: "Regras cobertas" }));
    await events.click(await rules.findByLabelText("ARQ-014 v3 · A descrição explica contexto e motivação"));
    expect(rules.queryByLabelText(/^DOR-001/)).not.toBeInTheDocument();

    await events.selectOptions(form.getByLabelText("Agente"), "Definition of Ready");
    expect(rules.getAllByRole("checkbox").map((box) => box.parentElement?.textContent)).toEqual([
      "DOR-001 v1 · Critérios de aceite existem e são verificáveis",
    ]);
    expect(form.getByRole("button", { name: "Criar gabarito" })).toBeDisabled();
    await events.click(rules.getByLabelText(/^DOR-001/));
    await events.type(form.getByLabelText("Identificador"), "dor-piloto");
    await events.type(form.getByLabelText("Nome"), "DoR piloto");
    await events.click(form.getByRole("button", { name: "Criar gabarito" }));

    expect(await screen.findByRole("heading", { name: "DoR piloto", level: 1 })).toBeInTheDocument();
    expect(where.pathname).toBe("/gabaritos/dor-piloto");
    expect(api.requestsTo("POST", "/api/v1/suites")[0].body).toMatchObject({ agent_id: DOR, mandate_ids: ["DOR-001"] });
    expect(screen.getByText(/· agente Definition of Ready ·/)).toBeInTheDocument();
  });
});
