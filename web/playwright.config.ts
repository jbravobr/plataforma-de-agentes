import { defineConfig } from "@playwright/test";
import { ambiente } from "./e2e/medidor";

export default defineConfig({
  testDir: "e2e",
  testMatch: "*.e2e.ts",
  workers: 1,
  timeout: 10 * 60_000,
  reporter: [["list"]],
  outputDir: ambiente("E2E_RESULTADOS"),
  use: {
    baseURL: ambiente("E2E_WEB"),
    channel: "chrome",
    headless: true,
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
    viewport: { width: 1360, height: 900 },
    trace: "retain-on-failure",
  },
});
