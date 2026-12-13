import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeApi } from "./fakeApi";
import { renderApp } from "./render";

describe("login dev", () => {
  it("entra com o usuário e manda X-Dev-User em toda requisição", async () => {
    const { api, where, events } = renderApp("/gabaritos");

    expect(await screen.findByRole("heading", { name: "Entrar no modo de desenvolvimento" })).toBeInTheDocument();
    expect(where.pathname).toBe("/entrar");

    await events.type(screen.getByLabelText("Usuário"), "arquitetura");
    await events.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("heading", { name: "Gabaritos", level: 1 })).toBeInTheDocument();
    expect(where.pathname).toBe("/gabaritos");
    // O título é fixo e aparece antes de a lista de gabaritos ser pedida: espera a lista.
    await waitFor(() => expect(api.requestsTo("GET", "/api/v1/suites").length).toBeGreaterThan(0));
    const authenticated = api.requests.filter((request) => request.path !== "/api/v1/auth/config");
    expect(authenticated.length).toBeGreaterThan(1);
    for (const request of authenticated) expect(request.headers.get("X-Dev-User")).toBe("arquitetura");
    expect(screen.getByText("arquitetura", { selector: ".user code" })).toBeInTheDocument();
  });

  it("mostra a mensagem e o protocolo quando a API recusa o usuário", async () => {
    const api = new FakeApi();
    api.rejected.add("intruso");
    const { events } = renderApp("/", { api });

    await events.type(await screen.findByLabelText("Usuário"), "intruso");
    await events.click(screen.getByRole("button", { name: "Entrar" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A API recusou o usuário");
    expect(alert).toHaveTextContent("modo dev: envie o header X-Dev-User");
    expect(alert).toHaveTextContent(/protocolo req-\d+/);
    expect(alert).toHaveTextContent("unauthenticated");
  });
});

describe("erro 401 com sessão aberta", () => {
  it("volta para o login, avisa e guarda a rota de origem", async () => {
    const api = new FakeApi();
    const { where, events } = renderApp("/regras", { user: "ana", api });
    expect(await screen.findByRole("heading", { name: "Regras", level: 1 })).toBeInTheDocument();

    api.rejected.add("ana");
    await events.click(screen.getByRole("link", { name: "Gabaritos" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A API não aceitou a sua sessão. Entre de novo.");
    expect(alert).toHaveTextContent(/protocolo req-\d+/);
    expect(where.pathname).toBe("/entrar");

    api.rejected.clear();
    await events.type(screen.getByLabelText("Usuário"), "ana");
    await events.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("heading", { name: "Gabaritos", level: 1 })).toBeInTheDocument();
  });
});
