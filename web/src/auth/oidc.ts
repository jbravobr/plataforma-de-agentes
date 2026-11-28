import {
  InMemoryWebStorage,
  UserManager,
  WebStorageStateStore,
  type UserManagerSettings,
} from "oidc-client-ts";
import type { OidcInfo } from "../api/types";

export const OIDC_CLIENT_ID = import.meta.env.VITE_OIDC_CLIENT_ID ?? "";
const OIDC_SCOPE = import.meta.env.VITE_OIDC_SCOPE || "openid profile email";
export const OIDC_CALLBACK_PATH = "/oidc/callback";

/** Authorization Code + PKCE. O token fica só em memória; o sessionStorage guarda apenas o
 * `state` e o verificador PKCE, que precisam sobreviver ao redirect e somem no retorno. */
export function oidcSettings(oidc: OidcInfo, clientId: string, origin: string): UserManagerSettings {
  return {
    authority: oidc.issuer,
    client_id: clientId,
    redirect_uri: `${origin}${OIDC_CALLBACK_PATH}`,
    response_type: "code",
    scope: OIDC_SCOPE,
    extraQueryParams: { audience: oidc.audience },
    userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
    automaticSilentRenew: false,
    monitorSession: false,
  };
}

export function createUserManager(oidc: OidcInfo): UserManager {
  return new UserManager(oidcSettings(oidc, OIDC_CLIENT_ID, window.location.origin));
}
