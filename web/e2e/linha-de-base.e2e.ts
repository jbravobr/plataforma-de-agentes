import { readFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";
import { expect, test, type Page } from "@playwright/test";
import { aquecer, ambiente, Contador, entrar, gravar, lcp, observarInp, type Lcp } from "./medidor";

const CARD = ambiente("E2E_CARD");
const DIST = ambiente("E2E_DIST");

const ROTAS = [
  ["/entrar", "Plataforma de agentes"],
  ["/", "Início"],
  ["/catalogo", "Catálogo"],
  ["/execucoes", "Execuções"],
] as const;
const REPETICOES = 3;

const mediana = (valores: number[]) => [...valores].sort((x, y) => x - y)[Math.floor(valores.length / 2)];

async function semCache(page: Page) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  const contagem = { do_cache: 0 };
  cdp.on("Network.requestServedFromCache", () => (contagem.do_cache += 1));
  cdp.on("Network.responseReceived", (evento) => {
    if (evento.response.fromDiskCache || evento.response.status === 304) contagem.do_cache += 1;
  });
  return contagem;
}

test("desempenho da carga inicial", async ({ browser }) => {
  const aquecimento = await browser.newPage();
  await aquecimento.goto("/entrar");
  await aquecimento.close();

  const scripts = new Set<string>();
  const rotas: Record<string, { lcp_ms: number; amostras_ms: number[]; elemento: string; do_cache: number }> = {};
  for (const [rota, titulo] of ROTAS) {
    const amostras: Lcp[] = [];
    let doCache = 0;
    for (let i = 0; i < REPETICOES; i += 1) {
      const context = await browser.newContext();
      const page = await context.newPage();
      const contagem = await semCache(page);
      if (rota !== "/entrar") await entrar(page, "ana");
      contagem.do_cache = 0;
      page.on("response", (response) => {
        const url = new URL(response.url());
        if (url.pathname.endsWith(".js")) scripts.add(url.pathname);
      });
      await page.goto(rota);
      await page.getByRole("heading", { name: titulo, level: 1 }).waitFor();
      await page.waitForLoadState("networkidle");
      amostras.push(await lcp(page));
      expect(contagem.do_cache, `${rota}: resposta servida do cache`).toBe(0);
      doCache += contagem.do_cache;
      await context.close();
    }
    const valores = amostras.map((amostra) => amostra.lcp_ms);
    const meio = mediana(valores);
    rotas[rota] = {
      lcp_ms: meio,
      amostras_ms: valores,
      elemento: amostras.find((amostra) => amostra.lcp_ms === meio)!.elemento,
      do_cache: doCache,
    };
  }
  const js = [...scripts].map((caminho) => {
    const bytes = readFileSync(join(DIST, caminho));
    return { arquivo: caminho, bytes: bytes.length, gzip: gzipSync(bytes).length };
  });
  gravar("desempenho.json", {
    js_inicial: js,
    js_inicial_total: {
      arquivos: js.length,
      bytes: js.reduce((soma, item) => soma + item.bytes, 0),
      gzip: js.reduce((soma, item) => soma + item.gzip, 0),
    },
    lcp_mediana_de_3: rotas,
  });
});

test("disparar o issue_completa e chegar às publicações", async ({ browser, page }) => {
  await aquecer(browser);
  const inp = await observarInp(page);
  await entrar(page, "ana");
  const jornada = new Contador("issue_completa até as publicações", page);

  await jornada.clicar(page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Executar fluxo" }), "menu Executar fluxo");
  await jornada.digitar(page.getByLabel(/Issue do Jira/), CARD, "Issue do Jira");
  await jornada.clicar(page.getByRole("button", { name: "Executar fluxo" }), "Executar fluxo");
  await page.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);

  for (const passo of ["adr", "diagramas", "dr"]) {
    const decidir = page.getByRole("link", { name: `Decidir a proposta do passo ${passo}` });
    await decidir.waitFor({ timeout: 240_000 });
    await jornada.clicar(decidir, `Decidir a proposta do passo ${passo}`);
    await jornada.clicar(page.getByRole("button", { name: "Aprovar" }), `Aprovar ${passo}`);
    await page.locator(".facts .badge", { hasText: "Publicada no Confluence" }).waitFor({ timeout: 120_000 });
    if (passo !== "dr") await jornada.voltar();
  }
  const medida = { ...jornada.fechar(), card: CARD, ...inp() };
  await page.goBack();
  await expect(page.locator(".run-status .badge")).toHaveText("Concluída", { timeout: 240_000 });
  gravar("jornada-issue-completa.json", medida);
});

const PEDIDOS = {
  agente: "quero um agente que confira se o card está pronto conforme os Mandates",
  workflow: "quero um workflow que gere só ADR e diagramas para Epics",
};

for (const [tipo, pedido] of Object.entries(PEDIDOS)) {
  test(`pedir um ${tipo} ao Builder até o rascunho`, async ({ browser, page }) => {
    test.skip(!process.env.GITHUB_TOKEN, "o Builder lê o repositório no GitHub e precisa de GITHUB_TOKEN");
    await aquecer(browser);
    const inp = await observarInp(page);
    await entrar(page, "ana");
    const jornada = new Contador(`Builder: ${tipo}`, page);
    await jornada.clicar(page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Construtor" }), "menu Construtor");
    await jornada.digitar(page.getByLabel("O que você quer?"), pedido, "O que você quer?");
    await jornada.clicar(page.getByRole("button", { name: "Pedir ao Construtor" }), "Pedir ao Construtor");
    const recomendacao = page.locator("section", {
      has: page.getByRole("heading", { name: "Recomendação", level: 2 }),
    });
    await recomendacao.locator("strong").waitFor({ timeout: 120_000 });
    gravar(`jornada-builder-${tipo}.json`, {
      ...jornada.fechar(),
      pedido,
      rascunho: await page.getByRole("button", { name: /^Aprovar e abrir/ }).isVisible(),
      recomendacao: await recomendacao.innerText(),
      ...inp(),
    });
  });
}
