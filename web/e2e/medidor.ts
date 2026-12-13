import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Browser, Locator, Page } from "@playwright/test";

export function ambiente(nome: string): string {
  const valor = process.env[nome];
  if (!valor) throw new Error(`${nome} ausente: rode pelo scripts/e2e.py`);
  return valor;
}

export type TipoAcao = "clique" | "digitacao";

export interface Acao {
  tipo: TipoAcao;
  alvo: string;
}

export interface Jornada {
  nome: string;
  acoes: Acao[];
  contagem: Record<TipoAcao, number>;
  total: number;
  segundos: number;
}

export class Contador {
  private readonly acoes: Acao[] = [];
  private readonly inicio = Date.now();

  constructor(
    private readonly nome: string,
    private readonly page: Page,
  ) {}

  async clicar(alvo: Locator, nome: string) {
    this.acoes.push({ tipo: "clique", alvo: nome });
    await alvo.click();
  }

  async digitar(alvo: Locator, valor: string, nome: string) {
    this.acoes.push({ tipo: "digitacao", alvo: nome });
    await alvo.clear();
    await alvo.pressSequentially(valor);
  }

  async voltar() {
    this.acoes.push({ tipo: "clique", alvo: "Voltar do navegador" });
    await this.page.goBack();
  }

  fechar(): Jornada {
    const contagem: Record<TipoAcao, number> = { clique: 0, digitacao: 0 };
    for (const acao of this.acoes) contagem[acao.tipo] += 1;
    return {
      nome: this.nome,
      acoes: this.acoes,
      contagem,
      total: this.acoes.length,
      segundos: Math.round((Date.now() - this.inicio) / 100) / 10,
    };
  }
}

export interface Inp {
  interacoes_de_16ms_ou_mais: number;
  inp_ms: number | null;
}

export async function observarInp(page: Page): Promise<() => Inp> {
  const duracoes = new Map<string, number>();
  await page.exposeFunction("__e2eInteracao", (chave: string, duracao: number) => {
    duracoes.set(chave, Math.max(duracoes.get(chave) ?? 0, duracao));
  });
  await page.addInitScript(() => {
    const carga = `${Date.now()}-${Math.random()}`;
    const reportar = (window as unknown as { __e2eInteracao: (c: string, d: number) => void }).__e2eInteracao;
    new PerformanceObserver((lista) => {
      for (const entrada of lista.getEntries() as (PerformanceEntry & { interactionId?: number })[]) {
        if (entrada.interactionId) reportar(`${carga}:${entrada.interactionId}`, entrada.duration);
      }
    }).observe({ type: "event", buffered: true, durationThreshold: 16 } as PerformanceObserverInit);
  });
  return () => {
    const ordenadas = [...duracoes.values()].sort((a, b) => b - a);
    return {
      interacoes_de_16ms_ou_mais: ordenadas.length,
      inp_ms: ordenadas.length ? ordenadas[Math.floor(ordenadas.length / 50)] : null,
    };
  };
}

export interface Lcp {
  lcp_ms: number;
  elemento: string;
}

export async function lcp(page: Page): Promise<Lcp> {
  return page.evaluate(
    () =>
      new Promise<Lcp>((resolve) => {
        new PerformanceObserver((lista) => {
          const entradas = lista.getEntries() as (PerformanceEntry & { element?: Element })[];
          const ultima = entradas[entradas.length - 1];
          const elemento = ultima.element;
          resolve({
            lcp_ms: Math.round(ultima.startTime),
            elemento: elemento ? `${elemento.tagName.toLowerCase()}: ${elemento.textContent?.trim().slice(0, 60)}` : "",
          });
        }).observe({ type: "largest-contentful-paint", buffered: true });
      }),
  );
}

export function gravar(arquivo: string, dados: unknown) {
  const saida = ambiente("E2E_SAIDA");
  mkdirSync(saida, { recursive: true });
  writeFileSync(join(saida, arquivo), JSON.stringify(dados, null, 2) + "\n", "utf8");
}

export async function entrar(page: Page, usuario: string) {
  await page.goto("/entrar");
  await page.getByLabel("Usuário").fill(usuario);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByRole("heading", { name: "Início", level: 1 }).waitFor();
}

export async function aquecer(browser: Browser) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await entrar(page, "ana");
  for (const [link, campo] of [
    ["Executar fluxo", /Issue do Jira/],
    ["Construtor", "O que você quer?"],
  ] as const) {
    await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: link }).click();
    await page.getByLabel(campo).pressSequentially("aquecimento");
  }
  await page.getByRole("link", { name: "Catálogo" }).click();
  await page.getByRole("heading", { name: "Catálogo", level: 1 }).waitFor();
  await context.close();
}
