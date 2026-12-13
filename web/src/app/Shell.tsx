import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation } from "react-router";
import { useMe } from "../api/queries";
import { ErrorNotice, Loading } from "../ui/status";
import { useSession } from "./context";

/** Rotas autenticadas: espera a configuração, manda para /entrar sem sessão. */
export function RequireSession() {
  const { state } = useSession();
  const location = useLocation();
  switch (state.status) {
    case "loading":
      return (
        <main className="centered">
          <Loading label="Conectando à API…" />
        </main>
      );
    case "unavailable":
      return (
        <main className="centered">
          <ErrorNotice title="A API não respondeu" error={state.error} />
        </main>
      );
    case "signed_out":
      return <Navigate to="/entrar" replace state={{ from: location.pathname + location.search }} />;
    case "signed_in":
      return <Layout />;
  }
}

/** A marca: três passos num trilho, o último ainda aberto, como os passos de um fluxo. */
export function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 16 24" aria-hidden="true">
      <path d="M8 4v16" />
      <circle cx="8" cy="4" r="3" />
      <circle cx="8" cy="12" r="3" />
      <circle cx="8" cy="20" r="3" />
    </svg>
  );
}

type NavItem = { to: string; label: string; end?: boolean };

/** As áreas da navegação, na ordem do desenho da fase 8 (Início, Construir, Qualidade e
 * Configurações). As execuções ficam junto do Início, porque é onde o trabalho do dia começa. */
const NAV: { area: string; items: NavItem[] }[] = [
  {
    area: "Início",
    items: [
      { to: "/", label: "Início", end: true },
      { to: "/executar", label: "Executar agente" },
      { to: "/executar-workflow", label: "Executar fluxo" },
      { to: "/execucoes", label: "Execuções" },
    ],
  },
  {
    area: "Construir",
    items: [
      { to: "/catalogo", label: "Catálogo" },
      { to: "/builder", label: "Construtor" },
    ],
  },
  {
    area: "Qualidade",
    items: [
      { to: "/propostas", label: "Propostas" },
      { to: "/regras", label: "Regras" },
      { to: "/gabaritos", label: "Gabaritos" },
    ],
  },
  { area: "Configurações", items: [{ to: "/jira", label: "Jira" }] },
];

function Layout() {
  const { signOut } = useSession();
  const me = useMe();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [pathname]);
  return (
    <div className="app">
      <a href="#conteudo" className="skip-link">
        Pular para o conteúdo
      </a>
      <header className="sidebar">
        <div className="sidebar-top">
          <Link to="/" className="brand">
            <BrandMark />
            Plataforma de agentes
          </Link>
          <button
            type="button"
            className="menu-toggle"
            aria-expanded={open}
            aria-controls="menu-principal"
            onClick={() => setOpen(!open)}
          >
            {open ? "Fechar" : "Menu"}
          </button>
        </div>
        <div id="menu-principal" className="sidebar-menu" data-open={open}>
          <nav aria-label="Principal" className="mainnav">
            {NAV.map((group) => (
              <div key={group.area} className="nav-group">
                {group.area !== "Início" && <p className="nav-area">{group.area}</p>}
                <ul>
                  {group.items.map((item) => (
                    <li key={item.to}>
                      <NavLink to={item.to} end={item.end}>
                        {item.label}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
          <div className="user">
            {me.data ? (
              <span className="user-name" title={me.data.subject}>
                {me.data.display_name || me.data.subject}
              </span>
            ) : (
              <span className="muted">…</span>
            )}
            <button type="button" className="button link" onClick={signOut}>
              Sair
            </button>
          </div>
        </div>
      </header>
      <main id="conteudo" tabIndex={-1}>
        {me.isError ? <ErrorNotice title="Não foi possível ler o seu usuário" error={me.error} /> : <Outlet />}
      </main>
    </div>
  );
}
