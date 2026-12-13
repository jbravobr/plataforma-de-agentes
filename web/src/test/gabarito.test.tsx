import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import { mandateRecord, mandates, OWNER, SUITE_ID } from "./fixtures";
import { renderApp } from "./render";

type SuitePatch = components["schemas"]["SuitePatch"];

describe("configuração do gabarito", () => {
  it("fica oculta para quem não é owner", async () => {
    const { api } = renderApp(`/gabaritos/${SUITE_ID}`, { user: "ana" });

    expect(await screen.findByRole("heading", { name: "Arquiteto de Soluções (smoke)", level: 1 })).toBeInTheDocument();
    expect(screen.getByText("Metas do gate")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Editar configuração" })).not.toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Configuração do gabarito" })).not.toBeInTheDocument();
    expect(api.requestsTo("PATCH", `/api/v1/suites/${SUITE_ID}`)).toHaveLength(0);
  });

  it("o owner edita nome, metas e status", async () => {
    const { api, events } = renderApp(`/gabaritos/${SUITE_ID}`, { user: OWNER });

    await events.click(await screen.findByRole("button", { name: "Editar configuração" }));
    const form = screen.getByRole("form", { name: "Configuração do gabarito" });
    const name = within(form).getByLabelText("Nome");
    await events.clear(name);
    await events.type(name, "Arquiteto de Soluções (piloto)");
    const minCases = within(form).getByLabelText("Mín. de casos pontuados");
    await events.clear(minCases);
    await events.type(minCases, "12");
    await events.selectOptions(within(form).getByLabelText(/^Situação/), "Arquivado");
    await events.click(within(form).getByRole("button", { name: "Salvar configuração" }));

    expect(await screen.findByRole("heading", { name: "Arquiteto de Soluções (piloto)", level: 1 })).toBeInTheDocument();
    const [patch] = api.requestsTo("PATCH", `/api/v1/suites/${SUITE_ID}`);
    expect(patch.body as SuitePatch).toMatchObject({
      name: "Arquiteto de Soluções (piloto)",
      owners: [OWNER],
      mandate_ids: ["ARQ-014", "ARQ-021"],
      status: "archived",
      thresholds: { min_cases: 12, max_false_fail_rate: 0.25 },
    });
    expect(screen.getByText("Arquivado", { selector: ".page-header .badge" })).toBeInTheDocument();
  });

  it("mostra o erro da API quando o backend recusa a mudança", async () => {
    const { api, events } = renderApp(`/gabaritos/${SUITE_ID}`, { user: OWNER });
    api.fail("PATCH /api/v1/suites/solution_architect-smoke", 409, "domain_rule", "suite não pode passar de active para draft");

    await events.click(await screen.findByRole("button", { name: "Editar configuração" }));
    const form = screen.getByRole("form", { name: "Configuração do gabarito" });
    await events.selectOptions(within(form).getByLabelText(/^Situação/), "Rascunho");
    await events.click(within(form).getByRole("button", { name: "Salvar configuração" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("suite não pode passar de active para draft");
    expect(alert).toHaveTextContent("domain_rule");
  });
});

describe("execução de gabarito", () => {
  it("roda o gabarito e mostra o relatório com gate, regressões e pendências", async () => {
    const { api, where, events } = renderApp(`/gabaritos/${SUITE_ID}/execucoes`, { user: "ana" });

    await events.click(await screen.findByRole("button", { name: "Executar o gabarito" }));
    expect(await screen.findByRole("heading", { name: "Execução de gabarito", level: 1 })).toBeInTheDocument();
    expect(where.pathname).toBe("/execucoes-gabarito/eval-1");
    expect(api.requestsTo("POST", `/api/v1/suites/${SUITE_ID}/eval-runs`)[0].body).toMatchObject({
      idempotency_key: expect.any(String),
    });

    const gate = await screen.findByRole("heading", { name: /^Gate:/ });
    expect(gate).toHaveTextContent("Falhou");
    const checks = within(screen.getByRole("table", { name: "Cada meta do gabarito contra o resultado" }));
    const falseFail = checks.getByRole("row", { name: /Máx. de reprovação indevida/ });
    expect(falseFail).toHaveTextContent("50%");
    expect(falseFail).toHaveTextContent("<= 25%");
    expect(within(falseFail).getByText("falhou")).toBeInTheDocument();
    expect(checks.getByRole("row", { name: /Mín. de casos pontuados/ })).toHaveTextContent(">= 10");

    const byRule = screen.getByRole("heading", { name: "Resultado por regra" }).parentElement!;
    expect(within(byRule).getByRole("rowheader", { name: "ARQ-014 v3" })).toBeInTheDocument();
    expect(within(byRule).getByRole("rowheader", { name: "ARQ-021 v2" })).toBeInTheDocument();

    const regressions = screen.getByRole("heading", { name: "Regressões" }).parentElement!;
    expect(within(regressions).getByRole("link", { name: "sa-11" })).toHaveAttribute("href", "/casos/sa-11");
    expect(regressions).toHaveTextContent("Correto → Reprovou indevidamente");

    const pending = screen.getByRole("heading", { name: "Pendências de curadoria" }).parentElement!;
    expect(within(pending).getByRole("link", { name: "sa-12" })).toBeInTheDocument();
    expect(pending).toHaveTextContent("disputado (seed: Atende; ana: Não atende)");
    expect(within(pending).getByRole("link", { name: "sa-13" }).parentElement).toHaveTextContent(
      "regra ARQ-021: rotular de novo (rótulos da v1)",
    );

    const errors = screen.getByRole("heading", { name: "Erros por caso" }).parentElement!;
    expect(within(errors).getByRole("row", { name: /sa-11/ })).toHaveTextContent("Reprovou indevidamente");

    await events.click(screen.getByRole("link", { name: SUITE_ID }));
    expect(await screen.findByRole("cell", { name: "Falhou" })).toBeInTheDocument();
  });
});

describe("regras do gabarito", () => {
  it("oferecem a versão em vigor de cada regra, mesmo com um rascunho aberto depois dela", async () => {
    const api = new FakeApi();
    const approved = mandateRecord(mandates[0]);
    api.mandateVersions.push({
      ...approved,
      version: 4,
      status: "draft",
      body: { ...approved.body, title: "Título ainda em rascunho" },
    });
    renderApp("/gabaritos/novo", { user: "ana", api });

    const rules = (await screen.findByText("Regras cobertas")).closest("fieldset")!;
    expect(await within(rules).findByLabelText("ARQ-014 v3 · A descrição explica contexto e motivação")).toBeInTheDocument();
    expect(within(rules).getByLabelText("ARQ-021 v2 · Critérios de aceite verificáveis")).toBeInTheDocument();
    expect(within(rules).queryByText(/rascunho/)).not.toBeInTheDocument();
    expect(api.requestsTo("GET", "/api/v1/mandates").map((request) => request.query.get("in_force"))).toContain("true");
  });
});
