import { createContext, useContext } from "react";
import type { Api, Credentials } from "../api/client";
import type { ApiError } from "../api/errors";
import type { AuthConfig } from "../api/types";

export type Notice = { title: string; error: ApiError | null };

/** Máquina de estados da sessão. Só `signed_in` tem credencial; só depois de carregar a
 * configuração de autenticação existe `config`. */
export type SessionState =
  | { status: "loading" }
  | { status: "unavailable"; error: ApiError }
  | { status: "signed_out"; config: AuthConfig; notice: Notice | null }
  | { status: "signed_in"; config: AuthConfig; credentials: Credentials };

export type Session = {
  state: SessionState;
  /** Modo dev: confere o usuário com GET /me antes de entrar. Lança ApiError se a API recusar. */
  signInDev(user: string): Promise<void>;
  /** Modo OIDC: redireciona ao provedor de identidade. */
  startOidc(from: string): Promise<void>;
  /** Retorno do provedor: guarda o token em memória e devolve a rota de origem. */
  completeOidc(): Promise<string>;
  signOut(): void;
};

export const SessionContext = createContext<Session | null>(null);
export const ApiContext = createContext<Api | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession fora de AppProviders");
  return session;
}

export function useApi(): Api {
  const api = useContext(ApiContext);
  if (!api) throw new Error("useApi fora de AppProviders");
  return api;
}
