import createClient from "openapi-fetch";
import { ApiError } from "./errors";
import type { paths } from "./schema";

export const DEV_USER_HEADER = "X-Dev-User";

/** Credencial que acompanha cada requisição. Vive só em memória. */
export type Credentials = { kind: "dev"; user: string } | { kind: "oidc"; accessToken: string };

export function createApi(credentials: () => Credentials | null, baseUrl = window.location.origin) {
  // fetch resolvido a cada chamada: o MSW dos testes troca o fetch global depois do import.
  const client = createClient<paths>({ baseUrl, fetch: (request) => globalThis.fetch(request) });
  client.use({
    onRequest({ request }) {
      const current = credentials();
      if (current?.kind === "dev") request.headers.set(DEV_USER_HEADER, current.user);
      if (current?.kind === "oidc") request.headers.set("Authorization", `Bearer ${current.accessToken}`);
      return request;
    },
  });
  return client;
}

export type Api = ReturnType<typeof createApi>;

type Outcome<D> = { data?: D; error?: unknown; response: Response };

/** Devolve o corpo de sucesso ou lança ApiError com o código estável da API. */
export async function unwrap<D>(call: Promise<Outcome<D>>): Promise<D> {
  const { data, error, response } = await settle(call);
  if (!response.ok) throw ApiError.fromResponse(response, error);
  return data as D;
}

/** Como unwrap, mas diz se a API criou (202) ou devolveu um pedido repetido (200). */
export async function unwrapCreated<D>(call: Promise<Outcome<D>>): Promise<{ data: D; created: boolean }> {
  const { data, error, response } = await settle(call);
  if (!response.ok) throw ApiError.fromResponse(response, error);
  return { data: data as D, created: response.status === 202 };
}

async function settle<D>(call: Promise<Outcome<D>>): Promise<Outcome<D>> {
  try {
    return await call;
  } catch (cause) {
    throw ApiError.network(cause);
  }
}
