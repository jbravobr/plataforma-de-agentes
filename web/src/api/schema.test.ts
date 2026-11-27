// @vitest-environment node
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const root = resolve(__dirname, "../..");
const check = (...args: string[]) =>
  spawnSync(process.execPath, [join(root, "scripts", "check-api-types.mjs"), ...args], { encoding: "utf8" });

describe("tipos gerados da API", () => {
  it("estão em dia com openapi.json", () => {
    const result = check();
    expect(result.stderr).toBe("");
    expect(result.status).toBe(0);
  });

  it("a checagem falha quando o openapi.json muda e os tipos não", () => {
    const scratch = mkdtempSync(join(tmpdir(), "openapi-"));
    try {
      const schema = JSON.parse(readFileSync(join(root, "openapi.json"), "utf8"));
      schema.components.schemas.User.properties.nickname = { type: "string" };
      const changed = join(scratch, "openapi.json");
      writeFileSync(changed, JSON.stringify(schema));
      const result = check(changed);
      expect(result.status).toBe(1);
      expect(result.stderr).toContain("npm run gen:api");
    } finally {
      rmSync(scratch, { recursive: true, force: true });
    }
  });
});
