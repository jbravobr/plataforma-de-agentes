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

const NAV = [
  { to: "/", label: "Painel", end: true },
  { to: "/executar", label: "Executar agente" },
  { to: "/executar-workflow", label: "Executar workflow" },
  { to: "/execucoes", label: "Execuções" },
  { to: "/propostas", label: "Propostas" },
  { to: "/gabaritos", label: "Gabaritos" },
  { to: "/regras", label: "Regras" },
  { to: "/catalogo", label: "Catálogo" },
  { to: "/builder", label: "Builder" },
  { to: "/jira", label: "Jira" },
];

function Layout() {
  const { signOut } = useSession();
  const me = useMe();
  return (
    <div className="app">
      <a href="#conteudo" className="skip-link">
        Pular para o conteúdo
      </a>
      <header className="topbar">
        <Link to="/" className="brand">
          Plataforma de agentes
        </Link>
        <nav aria-label="Principal" className="mainnav">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="user">
          {me.data ? (
            <span>
              {me.data.display_name !== me.data.subject && `${me.data.display_name} · `}
              <code>{me.data.subject}</code>
            </span>
          ) : (
            <span className="muted">…</span>
          )}
          <button type="button" className="button link" onClick={signOut}>
            Sair
          </button>
        </div>
      </header>
      <main id="conteudo" tabIndex={-1}>
        {me.isError ? <ErrorNotice title="Não foi possível ler o seu usuário" error={me.error} /> : <Outlet />}
      </main>
    </div>
  );
}
