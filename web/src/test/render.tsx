import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { AppProviders } from "../app/providers";
import { AppRoutes } from "../app/routes";
import { FakeApi } from "./fakeApi";
import { server } from "./server";

type Where = { pathname: string; search: string };

function LocationProbe({ where }: { where: Where }) {
  const location = useLocation();
  where.pathname = location.pathname;
  where.search = location.search;
  return null;
}

/** Sobe a aplicação inteira numa rota, contra a API falsa. `user` já entra logado (modo dev). */
export function renderApp(path: string, { user, api = new FakeApi() }: { user?: string; api?: FakeApi } = {}) {
  server.use(...api.handlers());
  if (user) window.sessionStorage.setItem("plataforma.devUser", user);
  const where: Where = { pathname: path, search: "" };
  render(
    <AppProviders polling={{ baseMs: 5, maxMs: 20, waitingMs: 20 }}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
        <LocationProbe where={where} />
      </MemoryRouter>
    </AppProviders>,
  );
  return { api, where, events: userEvent.setup() };
}
