import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import { SUITE_ID } from "./fixtures";
import { renderApp } from "./render";

type CreateRun = components["schemas"]["CreateRun"];

function findingCard(mandateId: string): HTMLElement {
  return screen.getByRole("heading", { name: new RegExp(`^Regra ${mandateId} v\\d`) }).closest("li")!;
}

describe("executar agente", () => {
  it("executa, acompanha por polling, mostra achados e discordar cria caso proposto", async () => {
    const { api, where, events } = renderApp("/executar", { user: "ana" });

    await events.type(await screen.findByLabelText(/Issue do Jira/), "psr-431");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    expect(await screen.findByRole("heading", { name: "Execução · PSR-431" })).toBeInTheDocument();
    expect(where.pathname).toBe("/execucoes/run-1");
    expect(await screen.findByText("Concluída", { selector: ".run-status .badge" })).toBeInTheDocument();
    expect(api.requestsTo("GET", "/api/v1/runs/run-1").length).toBeGreaterThanOrEqual(3);
    expect((api.requestsTo("POST", "/api/v1/agents/solution_architect/runs")[0].body as CreateRun).input).toEqual({
      issue_key: "PSR-431",
    });

    const timeline = screen.getByRole("heading", { name: "Linha do tempo" }).parentElement!;
    expect(await within(timeline).findByText("Concluída")).toBeInTheDocument();
    expect(within(timeline).getByText("Entrou na fila")).toBeInTheDocument();

    const arq014 = findingCard("ARQ-014");
    expect(within(arq014).getByText("A descrição explica contexto e motivação", { exact: false })).toBeInTheDocument();
    expect(within(arq014).getByText("Não atende")).toBeInTheDocument();
    expect(arq014.querySelector("mark")).toHaveTextContent("Precisamos migrar o banco.");
    expect(within(findingCard("ARQ-021")).getByText(/ausente ou vazio na issue/)).toBeInTheDocument();

    await events.click(within(findingCard("ARQ-021")).getByRole("button", { name: /Concordo/ }));
    expect(await within(findingCard("ARQ-021")).findByText("Você concordou com este achado.")).toBeInTheDocument();

    await events.click(within(arq014).getByRole("button", { name: /Discordo/ }));
    const dialog = await screen.findByRole("dialog", { name: "Discordar do achado da regra ARQ-014" });
    expect(within(dialog).getByText(/fica visível a todos os arquitetos/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Gabarito")).toHaveValue(SUITE_ID);
    const send = within(dialog).getByRole("button", { name: "Enviar discordância" });
    expect(send).toBeDisabled();

    await events.click(within(dialog).getByLabelText("Atende"));
    await events.type(within(dialog).getByLabelText(/Comentário/), "  A descrição explica o motivo no fim.  ");
    await events.click(send);

    const given = await within(findingCard("ARQ-014")).findByText(/Você discordou deste achado/);
    expect(given).toHaveTextContent("veredito correto: Atende");
    expect(within(given).getByRole("link", { name: /Caso proposto case-\d+/ })).toBeInTheDocument();

    const [feedback] = api.requestsTo("POST", "/api/v1/runs/run-1/findings/ARQ-014/feedback");
    expect(feedback.body).toEqual({
      agree: false,
      verdict: "pass",
      comment: "A descrição explica o motivo no fim.",
      suite_id: SUITE_ID,
    });
    const proposed = [...api.cases.values()].find((item) => item.source.ref === "run-1")!;
    expect(proposed).toMatchObject({ status: "proposed", created_by: "ana", suite_id: SUITE_ID });

    await events.click(within(given).getByRole("link"));
    expect(await screen.findByRole("heading", { name: `Caso ${proposed.id}` })).toBeInTheDocument();
    expect(screen.getByText("A descrição explica o motivo no fim.")).toBeInTheDocument();
  });

  it("um clique repetido depois de erro reaproveita a idempotency_key", async () => {
    const api = new FakeApi();
    api.fail("POST /api/v1/agents/solution_architect/runs", 503, "internal_error", "fila indisponível");
    const { events } = renderApp("/executar", { user: "ana", api });

    await events.type(await screen.findByLabelText(/Issue do Jira/), "PSR-501");
    await events.click(screen.getByRole("button", { name: "Executar" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("fila indisponível");
    expect(alert).toHaveTextContent(/request_id req-\d+/);

    await events.click(screen.getByRole("button", { name: "Executar" }));
    expect(await screen.findByRole("heading", { name: "Execução · PSR-501" })).toBeInTheDocument();

    const keys = api
      .requestsTo("POST", "/api/v1/agents/solution_architect/runs")
      .map((request) => (request.body as CreateRun).idempotency_key);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  it.each([
    ["jira_not_connected", "conecte sua conta do Jira", "Conectar o Jira"],
    ["jira_reconnect_required", "reconecte sua conta do Jira", "Reconectar o Jira"],
  ])("%s ao criar a execução aponta para a tela do Jira", async (code, message, link) => {
    const api = new FakeApi();
    api.fail("POST /api/v1/agents/solution_architect/runs", 409, code, message);
    const { events } = renderApp("/executar", { user: "ana", api });

    await events.type(await screen.findByLabelText(/Issue do Jira/), "PSR-431");
    await events.click(screen.getByRole("button", { name: "Executar" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(within(alert).getByRole("link", { name: link })).toHaveAttribute("href", "/jira");
  });
});

describe("Conectar Jira", () => {
  it.each([
    ["?status=connected", "Jira conectado. As próximas execuções leem as issues com a sua permissão."],
    ["?error=invalid_state", "O pedido de conexão venceu ou já foi usado."],
    ["?error=access_denied", "Você recusou o acesso na Atlassian. Nada foi gravado."],
    ["?error=jira_site_not_allowed", "A sua conta Atlassian não tem acesso ao site do Jira da organização."],
    ["?error=jira_oauth_failed", "A Atlassian recusou a troca do código ou não respondeu."],
    ["?error=codigo_novo", "A conexão com o Jira não foi concluída."],
  ])("mostra a volta da Atlassian %s e limpa a query string", async (search, message) => {
    const { where } = renderApp(`/jira${search}`, { user: "ana" });
    expect(await screen.findByText(message, { exact: false })).toBeInTheDocument();
    await waitFor(() => expect(where.search).toBe(""));
    expect(where.pathname).toBe("/jira");
    expect(await screen.findByRole("button", { name: "Conectar o Jira" })).toBeInTheDocument();
  });

  it("a volta da Atlassian tira code e state da URL antes de concluir com o token da pessoa", async () => {
    window.history.replaceState(null, "", "/jira/retorno?code=c-1&state=s-1");
    const { api, where } = renderApp("/jira/retorno?code=c-1&state=s-1", { user: "ana" });

    expect(await screen.findByText("Jira conectado.", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("Conectado")).toBeInTheDocument();
    await waitFor(() => expect(where).toEqual({ pathname: "/jira", search: "" }));
    const [sent] = api.requestsTo("POST", "/api/v1/jira/callback");
    expect(sent.body).toEqual({ state: "s-1", code: "c-1", error: null });
    expect(sent.headers.get("X-Dev-User")).toBe("ana");
    expect(sent.page).toBe("/jira/retorno");
  });

  it.each([
    ["?code=c-1&state=de-outra-pessoa", 403, "invalid_state", "O pedido de conexão venceu ou já foi usado."],
    ["?error=access_denied&state=s-1", 403, "access_denied", "Você recusou o acesso na Atlassian."],
    ["?code=c-1&state=s-1", 502, "jira_oauth_failed", "A Atlassian recusou a troca do código"],
  ])("a volta da Atlassian %s recusada com %i %s mostra a mensagem em /jira", async (search, status, code, message) => {
    const api = new FakeApi();
    api.fail("POST /api/v1/jira/callback", status, code, "recusado");
    const { where } = renderApp(`/jira/retorno${search}`, { user: "ana", api });

    expect(await screen.findByText(message, { exact: false })).toBeInTheDocument();
    expect(screen.getByText(code)).toBeInTheDocument();
    await waitFor(() => expect(where).toEqual({ pathname: "/jira", search: "" }));
    expect(screen.getByText("Não conectado")).toBeInTheDocument();
  });

  it("a volta sem state não chama a API", async () => {
    const { api } = renderApp("/jira/retorno?code=c-1", { user: "ana" });

    expect(await screen.findByText("O pedido de conexão venceu ou já foi usado.", { exact: false })).toBeInTheDocument();
    expect(api.requestsTo("POST", "/api/v1/jira/callback")).toHaveLength(0);
  });

  it("explica quando o servidor não tem o app OAuth (503)", async () => {
    const api = new FakeApi();
    api.fail("GET /api/v1/jira/connect", 503, "jira_oauth_not_configured", "o app OAuth da Atlassian não está configurado");
    const { events } = renderApp("/jira", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Conectar o Jira" }));

    expect(await screen.findByText(/não tem o app OAuth da Atlassian configurado/)).toBeInTheDocument();
    expect(api.requestsTo("GET", "/api/v1/jira/connect")).toHaveLength(1);
  });

  it("oferece reconectar quando a conexão precisa ser refeita", async () => {
    const api = new FakeApi();
    api.jira = {
      status: "needs_reconnect",
      account_id: "acc-1",
      cloud_id: "cloud-1",
      can_write: true,
      can_publish: false,
      updated_at: "2026-11-27T10:00:00Z",
    };
    renderApp("/jira", { user: "ana", api });
    expect(await screen.findByRole("button", { name: "Reconectar o Jira" })).toBeInTheDocument();
    expect(screen.getByText("Precisa reconectar")).toBeInTheDocument();
  });
});
