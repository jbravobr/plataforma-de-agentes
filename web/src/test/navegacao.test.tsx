import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "./render";

describe("navegação", () => {
  it("agrupa as áreas e mostra o nome de quem entrou", async () => {
    renderApp("/", { user: "ana" });

    const nav = await screen.findByRole("navigation", { name: "Principal" });
    for (const area of ["Construir", "Qualidade", "Configurações"]) expect(within(nav).getByText(area)).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Início" })).toHaveAttribute("aria-current", "page");
    expect(await screen.findByText("Ana Souza", { selector: ".user-name" })).toBeInTheDocument();
  });

  it("o menu do celular abre pelo botão e fecha ao trocar de página", async () => {
    const { events, where } = renderApp("/", { user: "ana" });

    const toggle = await screen.findByRole("button", { name: "Menu" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await events.click(toggle);
    expect(screen.getByRole("button", { name: "Fechar" })).toHaveAttribute("aria-expanded", "true");

    await events.click(screen.getByRole("link", { name: "Regras" }));
    expect(where.pathname).toBe("/regras");
    expect(await screen.findByRole("button", { name: "Menu" })).toHaveAttribute("aria-expanded", "false");
  });
});
