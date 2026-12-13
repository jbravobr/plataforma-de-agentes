import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { BrandMark } from "../app/Shell";
import { useSession } from "../app/context";
import { OIDC_CLIENT_ID } from "../auth/oidc";
import { TextField } from "../ui/fields";
import { usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading, Notice } from "../ui/status";

export function LoginPage() {
  usePageTitle("Entrar");
  const { state } = useSession();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (state.status === "signed_in") return <Navigate to={from} replace />;
  return (
    <main className="login" id="conteudo">
      <h1 className="brand-title">
        <BrandMark />
        Plataforma de agentes
      </h1>
      <p className="muted">
        Confira se um card do Jira está pronto, gere ADR, diagramas e plano de DR, e aprove o que vai para o
        Confluence.
      </p>
      {state.status === "loading" && <Loading label="Conectando à API…" />}
      {state.status === "unavailable" && <ErrorNotice title="A API não respondeu" error={state.error} />}
      {state.status === "signed_out" && (
        <>
          {state.notice &&
            (state.notice.error ? (
              <ErrorNotice title={state.notice.title} error={state.notice.error} />
            ) : (
              <Notice tone="warn">{state.notice.title}</Notice>
            ))}
          {state.config.mode === "dev" ? <DevLogin /> : <OidcLogin from={from} />}
        </>
      )}
    </main>
  );
}

function DevLogin() {
  const { signInDev } = useSession();
  const [user, setUser] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await signInDev(user.trim());
    } catch (cause) {
      setError(cause);
      setPending(false);
    }
  }

  return (
    <form className="card stack" onSubmit={submit}>
      <h2>Entrar no modo de desenvolvimento</h2>
      <p>
        A API está em modo dev: ela aceita o usuário informado aqui, sem senha, e só sobe com{" "}
        <code>PLATAFORMA_ENV=local</code>.
      </p>
      <TextField
        label="Usuário"
        hint={
          <>
            Até 100 caracteres. O responsável pelo gabarito da semente é <code>arquitetura</code>.
          </>
        }
        value={user}
        onChange={(event) => setUser(event.target.value)}
        maxLength={100}
        required
        autoComplete="username"
        spellCheck={false}
      />
      {error !== null && <ErrorNotice title="A API recusou o usuário" error={error} />}
      <button type="submit" className="button" disabled={pending || !user.trim()}>
        {pending ? "Entrando…" : "Entrar"}
      </button>
    </form>
  );
}

function OidcLogin({ from }: { from: string }) {
  const { startOidc } = useSession();
  const [error, setError] = useState<unknown>(null);
  if (!OIDC_CLIENT_ID) {
    return (
      <ErrorNotice
        title="A web não está configurada para OIDC"
        error={new Error("defina VITE_OIDC_CLIENT_ID no build da web")}
      />
    );
  }
  return (
    <div className="card stack">
      <h2>Entrar</h2>
      <p>Você será levado ao provedor de identidade da empresa e voltará para cá.</p>
      {error !== null && <ErrorNotice title="Não foi possível iniciar o login" error={error} />}
      <button type="button" className="button" onClick={() => startOidc(from).catch(setError)}>
        Entrar com o provedor de identidade
      </button>
    </div>
  );
}

export function OidcCallbackPage() {
  usePageTitle("Entrando");
  const { state, completeOidc } = useSession();
  const navigate = useNavigate();
  const [error, setError] = useState<unknown>(null);
  const ready = state.status === "signed_out" || state.status === "signed_in";

  useEffect(() => {
    if (!ready) return;
    completeOidc().then((from) => navigate(from, { replace: true }), setError);
  }, [ready, completeOidc, navigate]);

  return (
    <main className="login" id="conteudo">
      <h1>Entrando…</h1>
      {state.status === "unavailable" && <ErrorNotice title="A API não respondeu" error={state.error} />}
      {error !== null ? (
        <ErrorNotice title="O retorno do provedor de identidade falhou" error={error} />
      ) : (
        <Loading label="Concluindo o login…" />
      )}
    </main>
  );
}
