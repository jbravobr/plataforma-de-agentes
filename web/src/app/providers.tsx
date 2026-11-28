import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { UserManager } from "oidc-client-ts";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { createApi, unwrap, type Credentials } from "../api/client";
import { ApiError, isApiError } from "../api/errors";
import { qk } from "../api/queries";
import type { AuthConfig } from "../api/types";
import { createUserManager } from "../auth/oidc";
import { DEFAULT_POLLING, PollingContext, type Polling } from "../domain/polling";
import { ApiContext, SessionContext, type Notice, type Session, type SessionState } from "./context";

const DEV_USER_KEY = "plataforma.devUser";

/** No modo dev, o nome de usuário (não é token) sobrevive a recarregar a aba. */
function readDevUser(): string | null {
  try {
    return window.sessionStorage.getItem(DEV_USER_KEY);
  } catch {
    return null;
  }
}

function writeDevUser(user: string | null): void {
  try {
    if (user) window.sessionStorage.setItem(DEV_USER_KEY, user);
    else window.sessionStorage.removeItem(DEV_USER_KEY);
  } catch {
    // Sem storage, a sessão dev dura até recarregar a página.
  }
}

type Action =
  | { type: "configured"; config: AuthConfig; credentials: Credentials | null }
  | { type: "unavailable"; error: ApiError }
  | { type: "signed_in"; credentials: Credentials }
  | { type: "signed_out"; notice: Notice | null };

function reducer(state: SessionState, action: Action): SessionState {
  switch (action.type) {
    case "configured":
      return action.credentials
        ? { status: "signed_in", config: action.config, credentials: action.credentials }
        : { status: "signed_out", config: action.config, notice: null };
    case "unavailable":
      return { status: "unavailable", error: action.error };
    case "signed_in":
      return "config" in state ? { status: "signed_in", config: state.config, credentials: action.credentials } : state;
    case "signed_out":
      return "config" in state ? { status: "signed_out", config: state.config, notice: action.notice } : state;
  }
}

const REJECTED: Notice["title"] = "A API não aceitou a sua sessão. Entre de novo.";

export function AppProviders({ children, polling = DEFAULT_POLLING }: { children: ReactNode; polling?: Polling }) {
  const credentials = useRef<Credentials | null>(null);
  const manager = useRef<UserManager | null>(null);
  const callback = useRef<Promise<string> | null>(null);
  const [state, dispatch] = useReducer(reducer, { status: "loading" });
  const [api] = useState(() => createApi(() => credentials.current));

  const end = useCallback((notice: Notice | null) => {
    credentials.current = null;
    writeDevUser(null);
    void manager.current?.removeUser();
    dispatch({ type: "signed_out", notice });
  }, []);

  const [queryClient] = useState(() => {
    const onError = (error: unknown) => {
      if (isApiError(error) && error.status === 401) end({ title: REJECTED, error });
    };
    return new QueryClient({
      queryCache: new QueryCache({ onError }),
      mutationCache: new MutationCache({ onError }),
      defaultOptions: {
        queries: {
          staleTime: 5_000,
          retry: (failures, error) => !(isApiError(error) && error.status >= 400 && error.status < 500) && failures < 2,
        },
      },
    });
  });

  const signIn = useCallback(
    (next: Credentials) => {
      queryClient.clear();
      credentials.current = next;
      dispatch({ type: "signed_in", credentials: next });
    },
    [queryClient],
  );

  useEffect(() => {
    let active = true;
    unwrap(api.GET("/api/v1/auth/config")).then(
      (config) => {
        if (!active) return;
        if (config.mode === "oidc" && config.oidc) {
          manager.current = createUserManager(config.oidc);
          manager.current.events.addAccessTokenExpired(() =>
            end({ title: "O token de acesso expirou. Entre de novo.", error: null }),
          );
        }
        const devUser = config.mode === "dev" ? readDevUser() : null;
        credentials.current = devUser ? { kind: "dev", user: devUser } : null;
        dispatch({ type: "configured", config, credentials: credentials.current });
      },
      (error: unknown) => {
        if (active) dispatch({ type: "unavailable", error: isApiError(error) ? error : ApiError.network(error) });
      },
    );
    return () => {
      active = false;
    };
  }, [api, end]);

  const session = useMemo<Session>(
    () => ({
      state,
      async signInDev(user) {
        const candidate: Credentials = { kind: "dev", user };
        const me = await unwrap(createApi(() => candidate).GET("/api/v1/me"));
        signIn(candidate);
        writeDevUser(user);
        queryClient.setQueryData(qk.me, me);
      },
      async startOidc(from) {
        if (!manager.current) throw new Error("a API não está em modo OIDC");
        await manager.current.signinRedirect({ state: { from } });
      },
      completeOidc() {
        callback.current ??= (async () => {
          if (!manager.current) throw new Error("a API não está em modo OIDC");
          const user = await manager.current.signinRedirectCallback();
          signIn({ kind: "oidc", accessToken: user.access_token });
          const from = (user.state as { from?: unknown } | undefined)?.from;
          return typeof from === "string" ? from : "/";
        })();
        return callback.current;
      },
      signOut() {
        end(null);
      },
    }),
    [state, signIn, end, queryClient],
  );

  return (
    <ApiContext.Provider value={api}>
      <QueryClientProvider client={queryClient}>
        <PollingContext.Provider value={polling}>
          <SessionContext.Provider value={session}>{children}</SessionContext.Provider>
        </PollingContext.Provider>
      </QueryClientProvider>
    </ApiContext.Provider>
  );
}
