import { User, UserManager } from "oidc-client-ts";
import { describe, expect, it } from "vitest";
import { oidcSettings } from "./oidc";

describe("configuração OIDC", () => {
  const settings = oidcSettings(
    { issuer: "https://idp.example.com", audience: "plataforma-api" },
    "plataforma-web",
    "http://localhost:5173",
  );

  it("usa Authorization Code com PKCE e volta para /oidc/callback", () => {
    expect(settings.response_type).toBe("code");
    expect(settings.disablePKCE).not.toBe(true);
    expect(settings.redirect_uri).toBe("http://localhost:5173/oidc/callback");
    expect(settings.extraQueryParams).toEqual({ audience: "plataforma-api" });
  });

  it("guarda o token só em memória, nunca no localStorage nem no sessionStorage", async () => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    const manager = new UserManager(settings);
    const token = "token-secreto-123";
    await manager.storeUser(
      new User({ access_token: token, token_type: "Bearer", profile: { sub: "ana", iss: "x", aud: "y", exp: 0, iat: 0 } }),
    );

    expect((await manager.getUser())?.access_token).toBe(token);
    const stored = (storage: Storage) =>
      Array.from({ length: storage.length }, (_, index) => storage.getItem(storage.key(index)!) ?? "").join("\n");
    expect(stored(window.localStorage)).not.toContain(token);
    expect(stored(window.sessionStorage)).not.toContain(token);
  });
});
