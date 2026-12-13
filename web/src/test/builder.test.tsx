import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fileDiffs } from "../domain/builder";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

const DEMO = "quero um workflow que gere só ADR e diagramas para Epics";
const section = (name: string) => screen.getByRole("heading", { name, level: 2 }).closest("section")!;

async function ask(message: string, api = new FakeApi()) {
  const rendered = renderApp("/builder", { user: "ana", api });
  await rendered.events.type(await screen.findByLabelText("O que você quer?"), message);
  await rendered.events.click(screen.getByRole("button", { name: "Pedir ao Construtor" }));
  await screen.findByRole("heading", { name: "Recomendação", level: 2 });
  return rendered;
}

describe("Builder", () => {
  it("do pedido da demo ao PR aberto: recomendação, validação, diff e aprovação presa ao hash", async () => {
    const { api, events, where } = await ask(DEMO);

    const [request] = [...api.builderRequests.values()];
    expect(where.pathname).toBe(`/builder/${request.id}`);
    expect(within(section("Recomendação")).getByText("Criar um fluxo")).toBeInTheDocument();
    expect(within(section("Validação")).getByText(/sem problemas com os arquivos sobre o commit-base/)).toBeInTheDocument();
    const diff = within(section("Diferenças contra o commit-base")).getByRole("article", {
      name: "workflows/adr_diagramas.toml",
    });
    expect(within(diff).getByRole("list", { name: /Diferenças: 0 removidas, 13 adicionadas/ })).toBeInTheDocument();
    expect(within(section("Conversa")).getAllByRole("listitem")).toHaveLength(2);

    await events.click(screen.getByRole("button", { name: "Aprovar e abrir o PR" }));

    const [approval] = api.requestsTo("POST", `/api/v1/builder/requests/${request.id}/approve`);
    expect(approval.body).toEqual({ payload_hash: fx.builderDraft(request.id).payload_hash });
    const link = await screen.findByRole("link", { name: /^PR #\d+$/ });
    expect(link).toHaveAttribute("href", expect.stringMatching(/^https:\/\/github\.com\/org\/plataforma\/pull\/\d+$/));
    expect(screen.getAllByText("Aberto no GitHub").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /Aprovar/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Responder ao Construtor")).not.toBeInTheDocument();
  });

  it("Skill que falta: mostra a Habilidade proposta e aprova a solicitação de implementação", async () => {
    const { api, events } = await ask("quero postar no Slack o resumo de cada Epic");

    const recommendation = section("Recomendação");
    expect(within(recommendation).getByText("slack.message.post@1")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Diferenças contra o commit-base" })).not.toBeInTheDocument();
    await events.click(screen.getByRole("button", { name: "Aprovar e abrir a issue" }));

    expect(await screen.findByRole("link", { name: /^Issue #\d+$/ })).toBeInTheDocument();
    expect([...api.builderRequests.values()][0].link?.kind).toBe("issue");
  });

  it("rascunho com problema de validação mostra o diff e não oferece aprovação", async () => {
    await ask("quero um workflow quebrado");

    expect(within(section("Validação")).getByText(/'nao_existe' não é um agente/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Diferenças contra o commit-base" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Aprovar/ })).not.toBeInTheDocument();
  });

  it("uma mensagem nova refaz o rascunho", async () => {
    const { api, events } = await ask("melhore a plataforma");
    expect(screen.queryByRole("button", { name: /Aprovar/ })).not.toBeInTheDocument();

    await events.type(screen.getByLabelText("Responder ao Construtor"), DEMO);
    await events.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByRole("button", { name: "Aprovar e abrir o PR" })).toBeInTheDocument();
    expect(within(section("Conversa")).getAllByRole("listitem")).toHaveLength(4);
    expect([...api.builderRequests.values()][0].messages.map((message) => message.role)).toEqual([
      "person",
      "builder",
      "person",
      "builder",
    ]);
  });

  it("aprovação recusada porque o rascunho mudou mostra o motivo", async () => {
    const api = new FakeApi();
    const { events } = await ask(DEMO, api);
    const [request] = [...api.builderRequests.values()];
    api.fail(`POST /api/v1/builder/requests/${request.id}/approve`, 409, "diff_mismatch", "o rascunho mudou");

    await events.click(screen.getByRole("button", { name: "Aprovar e abrir o PR" }));

    expect(await screen.findByText(/O rascunho mudou desde que a página carregou/)).toBeInTheDocument();
    expect(request.status).toBe("draft");
  });

  it("base que mudou: explica e aceita mensagem para refazer", async () => {
    const api = new FakeApi();
    const { events } = await ask(DEMO, api);
    const [request] = [...api.builderRequests.values()];
    api.builderStale.add(request.id);

    await events.click(screen.getByRole("button", { name: "Aprovar e abrir o PR" }));

    expect(await screen.findByText(/O branch base andou depois do rascunho/)).toBeInTheDocument();
    expect(screen.getByLabelText("Responder ao Construtor")).toBeInTheDocument();
  });

  it("mensagem com segredo: a API recusa e a tela diz por quê", async () => {
    const api = new FakeApi();
    api.fail("POST /api/v1/builder/requests", 422, "secret_in_message", "a mensagem parece trazer um segredo");
    const { events } = renderApp("/builder", { user: "ana", api });

    await events.type(await screen.findByLabelText("O que você quer?"), `${DEMO} ghp_x`);
    await events.click(screen.getByRole("button", { name: "Pedir ao Construtor" }));

    expect(await screen.findByText(/Tire o segredo da mensagem/)).toBeInTheDocument();
    expect(api.builderRequests.size).toBe(0);
  });

  it("Builder indisponível: diz o motivo e não deixa pedir", async () => {
    const api = new FakeApi();
    api.builderInfo = { available: false, repo: null, base_branch: null, reason: "falta GITHUB_TOKEN no ambiente da API e do worker" };
    renderApp("/builder", { user: "ana", api });

    expect(await screen.findByText(/falta GITHUB_TOKEN/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pedir ao Construtor" })).toBeDisabled();
  });

  it("lista os pedidos com o estado do PR", async () => {
    const api = new FakeApi();
    const { events } = await ask(DEMO, api);
    await events.click(screen.getByRole("button", { name: "Aprovar e abrir o PR" }));
    await screen.findByRole("link", { name: /^PR #\d+$/ });

    await events.click(screen.getByRole("link", { name: "Todos os pedidos" }));

    const table = await screen.findByRole("table");
    const row = within(table).getAllByRole("row")[1];
    expect(within(row).getByRole("link", { name: fx.builderDraft("x").title! })).toBeInTheDocument();
    expect(within(row).getByText("Aberto no GitHub")).toBeInTheDocument();
    await waitFor(() => expect(within(row).getByText("Aberto")).toBeInTheDocument());
  });
});

describe("fileDiffs", () => {
  it("separa o diff unificado por arquivo, sem cabeçalhos", () => {
    const diff = [
      "--- a/workflows/x.toml",
      "+++ b/workflows/x.toml",
      "@@ -1,2 +1,2 @@",
      ' id = "x"',
      '-version = "1.0.0"',
      '+version = "1.1.0"',
      "--- /dev/null",
      "+++ b/agents/y.toml",
      "@@ -0,0 +1 @@",
      "+[agent]",
      "",
    ].join("\n");

    expect(fileDiffs(diff)).toEqual([
      {
        path: "workflows/x.toml",
        created: false,
        lines: [
          { kind: "same", text: 'id = "x"' },
          { kind: "removed", text: 'version = "1.0.0"' },
          { kind: "added", text: 'version = "1.1.0"' },
        ],
      },
      { path: "agents/y.toml", created: true, lines: [{ kind: "added", text: "[agent]" }] },
    ]);
  });
});
