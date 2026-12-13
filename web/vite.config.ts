/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = { "/api": { target: process.env.PLATAFORMA_API_URL ?? "http://127.0.0.1:8000" } };

export default defineConfig({
  plugins: [react()],
  server: { proxy: api },
  preview: { proxy: api },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // Maior que o asyncUtilTimeout de setup.ts: a espera do findBy estoura antes do teste.
    testTimeout: 15_000,
    restoreMocks: true,
    // O Node 25+ define um localStorage global vazio que esconde o do jsdom.
    execArgv: ["--no-experimental-webstorage"],
  },
});
