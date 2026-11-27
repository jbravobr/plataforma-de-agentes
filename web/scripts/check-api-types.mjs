// Falha (código 1) quando src/api/schema.d.ts diverge do que `npm run gen:api` geraria
// a partir de openapi.json. Uso: node scripts/check-api-types.mjs [openapi.json] [schema.d.ts]
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const schema = resolve(root, process.argv[2] ?? "openapi.json");
const committed = resolve(root, process.argv[3] ?? "src/api/schema.d.ts");
const cli = join(root, "node_modules", "openapi-typescript", "bin", "cli.js");

const scratch = mkdtempSync(join(tmpdir(), "api-types-"));
const fresh = join(scratch, "schema.d.ts");
try {
  execFileSync(process.execPath, [cli, schema, "-o", fresh], { stdio: "pipe" });
  const normalize = (path) => readFileSync(path, "utf8").replace(/\r\n/g, "\n");
  if (normalize(fresh) !== normalize(committed)) {
    console.error(`${committed} está desatualizado em relação a ${schema}. Rode: npm run gen:api`);
    process.exit(1);
  }
  console.log("Tipos da API em dia com openapi.json.");
} finally {
  rmSync(scratch, { recursive: true, force: true });
}
