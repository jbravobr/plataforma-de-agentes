// Demo da W4 no navegador: Chrome instalado, dirigido por playwright-core.
// Uso: node demo_w4.mjs <pasta de saída> <pasta de trabalho>; quem chama é demo_w4.py.
import { chromium } from "playwright-core";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const WEB = "http://localhost:5173";
const [OUT, WORK] = process.argv.slice(2);
const READY = "PSR-980";
const NOT_READY = "PSR-981";
const SHOTS = join(OUT, "telas");
mkdirSync(SHOTS, { recursive: true });
const log = (...parts) => console.log(...parts);
const browser = await chromium.launch({ channel: "chrome", headless: true });
const problems = [];
let expected422 = 0;
const bodies = [];

async function session(user) {
  const context = await browser.newContext({
    viewport: { width: 1360, height: 900 },
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
  });
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    // O 422 do passo 2 é pedido de propósito; o Chrome registra toda resposta 4xx no console.
    if (message.text().includes("status of 422") && !expected422) problems.push(`${user}: console ${message.text()}`);
    else if (message.text().includes("status of 422")) expected422 -= 1;
    else problems.push(`${user}: console ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`${user}: pageerror ${error.message}`));
  page.on("dialog", (dialog) => {
    problems.push(`${user}: dialog ${dialog.message()}`);
    void dialog.dismiss();
  });
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/workflows/")) bodies.push(request.postDataJSON());
  });
  await page.goto(`${WEB}/entrar`);
  await page.getByLabel("Usuário").fill(user);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByRole("heading", { name: "Painel", level: 1 }).waitFor();
  return page;
}

async function shot(page, name) {
  await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
  log(`  tela ${name}.png`);
}

async function shotOf(locator, name) {
  await locator.screenshot({ path: join(SHOTS, `${name}.png`) });
  log(`  tela ${name}.png`);
}

const section = (page, heading) =>
  page.locator("section", { has: page.getByRole("heading", { name: heading, level: 2, exact: true }) });

/** Os passos como a tela mostra: "posição. Passo id · agente = status (motivo)". */
async function steps(page) {
  return page.locator("li.step").evaluateAll((items) =>
    items.map((item) => {
      const title = item.querySelector("h3")?.textContent;
      const badges = [...item.querySelectorAll(".badge")].map((badge) => badge.textContent).join(" / ");
      const reason = [...item.querySelectorAll("p")].find((p) => p.textContent.startsWith("Motivo:"))?.textContent;
      return `${title} = ${badges}${reason ? ` (${reason})` : ""}${item.classList.contains("step-waiting") ? " [destaque]" : ""}`;
    }),
  );
}

/** Abre a execução de novo até `ready` valer: a tela só consulta sozinha enquanto a execução
 * anda, e quem decide a proposta é outra pessoa, em outra aba. */
async function until(page, url, ready, what, seconds = 240) {
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    await page.goto(url);
    await page.locator(".run-status .badge").waitFor();
    for (let i = 0; i < 10; i += 1) {
      if (await ready(page)) return;
      await page.waitForTimeout(500);
    }
  }
  throw new Error(`tempo esgotado esperando ${what}`);
}

const status = (page) => page.locator(".run-status .badge").textContent();
const waitingOn = (step) => async (page) =>
  (await page.locator("li.step-waiting h3", { hasText: `Passo ${step} ·` }).count()) > 0;

async function approve(page, path) {
  await page.goto(`${WEB}${path}`);
  const title = await page.locator("dl.facts dt", { hasText: "Título da página" }).locator("+ dd").textContent();
  const hash = await page.locator("dl.facts code[title]").getAttribute("title");
  await page.getByRole("button", { name: "Aprovar" }).click();
  await page.locator(".facts .badge", { hasText: "Publicada no Confluence" }).waitFor({ timeout: 120_000 });
  log(`  bia aprovou "${title}" com o hash ${hash.slice(0, 12)}…; status Publicada no Confluence`);
}

/** A página do Confluence local em HTML para o navegador, com os SVG anexados no lugar das
 * imagens do storage format. Só para a tela da demo. */
function localPage(title) {
  const dir = join(WORK, "confluence-local", "pages");
  const pages = readdirSync(dir).map((file) => JSON.parse(readFileSync(join(dir, file), "utf8")));
  const page = pages.find((item) => item.title.includes(title));
  const attachments = join(WORK, "confluence-local", "attachments", page.id);
  let files = [];
  try {
    files = readdirSync(attachments);
  } catch {
    files = [];
  }
  const body = page.body.replace(
    /<ac:image[^>]*>\s*<ri:attachment ri:filename="([^"]+)"\s*\/>\s*<\/ac:image>/g,
    (_, file) => `<img style="max-width:100%" src="${pathToFileURL(join(attachments, file)).href}">`,
  );
  const html = `<!doctype html><meta charset="utf-8"><body style="font-family:system-ui;margin:24px;max-width:1100px">
<p style="color:#666">Confluence local · página ${page.id} · versão ${page.version} · propriedades: ${Object.keys(page.properties).join(", ")}</p>
<h1>${page.title}</h1>${body}<hr><p style="color:#666">Anexos (${files.length}): ${files.join(", ")}</p></body>`;
  const file = join(WORK, `pagina-${page.id}.html`);
  writeFileSync(file, html);
  return { page, file, files };
}

// 1. catálogo
log("1. ana abre o catálogo");
const ana = await session("ana");
await ana.getByRole("link", { name: "Catálogo" }).click();
await ana.getByRole("table", { name: "Passos de Issue completa" }).waitFor();
const skills = await section(ana, "Skills").locator("tbody tr").evaluateAll((rows) =>
  rows.map((row) => [...row.querySelectorAll("td")].slice(0, 3).map((cell) => cell.textContent).join(" | ")),
);
log(`  ${skills.length} Skills; as que não são só leitura:`);
for (const row of skills.filter((line) => !line.includes("| Leitura |"))) log(`    ${row}`);
const agents = await section(ana, "Agentes").locator("li.card h3").allTextContents();
log(`  agentes: ${agents.join(", ")}`);
const adrNodes = await ana.getByRole("table", { name: "Nós de Redator de ADR" }).locator("tbody tr").allInnerTexts();
log(`  nós do Redator de ADR: ${adrNodes.map((row) => row.replace(/\t/g, " | ")).join("; ")}`);
const stepsRows = await ana.getByRole("table", { name: "Passos de Issue completa" }).locator("tbody tr").allInnerTexts();
log("  passos de Issue completa (passo | agente | roda quando | se não der certo | contexto de | opções):");
for (const row of stepsRows) log(`    ${row.replace(/\t/g, " | ")}`);
await shotOf(section(ana, "Skills"), "01-catalogo-skills");
await shotOf(section(ana, "Agentes").locator("li.card", { hasText: "Redator de ADR" }), "02-catalogo-agente-adr");
await shotOf(section(ana, "Workflows"), "03-catalogo-workflows");

// 2. disparo: 422 no campo e depois o pedido válido, com uma opção trocada
log("2. ana executa Issue completa; primeiro com uma chave que a API recusa");
await ana.getByRole("link", { name: "Executar Issue completa" }).click();
await ana.getByLabel(/Issue do Jira/).fill("PSR-0");
expected422 += 1;
await ana.getByRole("button", { name: "Executar workflow" }).click();
const fieldError = ana.locator(".field-error");
await fieldError.waitFor();
log(`  erro no campo: ${await fieldError.textContent()}`);
log(`  aria-invalid: ${await ana.getByLabel(/Issue do Jira/).getAttribute("aria-invalid")}`);
await shot(ana, "04-disparo-422-no-campo");
await ana.getByLabel(/Issue do Jira/).fill(READY);
const kinds = ana.getByRole("group", { name: /^Passo diagramas/ }).getByRole("group", { name: "Tipos de diagrama" });
await kinds.getByLabel("Workflow numerado").check();
await shot(ana, "05-disparo-com-opcao");
await ana.getByRole("button", { name: "Executar workflow" }).click();
await ana.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
const runUrl = ana.url();
log(`  corpo do pedido válido: ${JSON.stringify(bodies.at(-1).input)}`);
log(`  execução ${new URL(runUrl).pathname}`);

// 3. o workflow para na proposta do ADR
await until(ana, runUrl, waitingOn("adr"), "a proposta do ADR");
log(`3. status ${await status(ana)}; passos:`);
for (const line of await steps(ana)) log(`    ${line}`);
const notice = await ana.locator(".notice", { has: ana.getByRole("link", { name: "Decidir a proposta", exact: true }) }).innerText();
log(`  aviso: ${notice.replace(/\n+/g, " | ")}`);
await shot(ana, "06-workflow-espera-adr");

log("4. o run do passo dor e a volta para o workflow");
await ana.getByRole("link", { name: "Ver a execução do passo dor" }).click();
const back = ana.getByRole("link", { name: "execução do workflow" });
await back.waitFor();
log(`  ${await ana.locator(".page-header p").first().textContent()} | ${await back.locator("..").textContent()}`);
await shot(ana, "07-passo-dor-com-volta");
await back.click();
await ana.getByRole("heading", { name: "Passos" }).waitFor();
log(`  voltou para ${new URL(ana.url()).pathname}`);

log("5. a lista de execuções");
await ana.getByRole("link", { name: "Execuções", exact: true }).click();
await ana.locator("tbody tr").first().waitFor();
await ana.getByText("Workflow de agentes · Issue completa").waitFor();
for (const row of await ana.locator("tbody tr").allInnerTexts()) log(`    ${row.replace(/\t/g, " | ")}`);
await shot(ana, "08-lista-pai-e-passos");

// 4. três aprovações, uma por publicação
log("6. bia aprova cada publicação; ana acompanha o workflow");
const bia = await session("bia");
for (const [step, shotName] of [
  ["adr", null],
  ["diagramas", "10-workflow-espera-diagramas"],
  ["dr", "11-workflow-espera-dr"],
]) {
  await until(ana, runUrl, waitingOn(step), `a proposta do passo ${step}`);
  if (shotName) await shot(ana, shotName);
  const href = await ana.getByRole("link", { name: `Decidir a proposta do passo ${step}` }).getAttribute("href");
  log(`  passo ${step} espera a proposta ${href}`);
  await approve(bia, href);
  if (step === "adr") await shot(bia, "09-proposta-adr-publicada");
}
await until(ana, runUrl, async (page) => (await status(page)) === "Concluída", "o fim do workflow");
log(`7. status ${await status(ana)}; passos:`);
for (const line of await steps(ana)) log(`    ${line}`);
await shot(ana, "12-workflow-concluido");

// 5. as páginas publicadas no Confluence local e os comentários na issue
log("8. páginas publicadas no Confluence local e comentários na issue");
const viewer = await browser.newPage({ viewport: { width: 1200, height: 900 } });
for (const [title, shotName] of [
  ["] ADR —", "13-pagina-local-adr"],
  ["] Diagramas de arquitetura —", "14-pagina-local-diagramas"],
  ["] Plano de DR —", "15-pagina-local-dr"],
]) {
  const { page, file, files } = localPage(title);
  log(`  ${page.title}: página ${page.id} v${page.version}, ${files.length} anexo(s), propriedades ${Object.keys(page.properties).join(", ")}`);
  await viewer.goto(pathToFileURL(file).href);
  await viewer.waitForLoadState("load");
  await viewer.screenshot({ path: join(SHOTS, `${shotName}.png`), fullPage: true });
  log(`  tela ${shotName}.png`);
}
const comments = JSON.parse(readFileSync(join(WORK, "jira-local", "comments", `${READY}.json`), "utf8"));
log(`  comentários na ${READY}: ${comments.length}`);
for (const comment of comments) log(`    #${comment.id}: ${comment.text.replace(/\n/g, " | ")}`);

// 6. issue que não passa no DoR: o passo da arquitetura é pulado e o resto não roda
log(`9. ana executa Issue completa na ${NOT_READY}, que não passa no DoR`);
await ana.goto(`${WEB}/executar-workflow?workflow=issue_completa`);
await ana.getByLabel(/Issue do Jira/).fill(NOT_READY);
await ana.getByRole("button", { name: "Executar workflow" }).click();
await ana.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
const skippedUrl = ana.url();
await until(ana, skippedUrl, async (page) => (await status(page)) === "Concluída", "o fim do workflow da issue não pronta");
log(`  status ${await status(ana)}; passos:`);
for (const line of await steps(ana)) log(`    ${line}`);
await shot(ana, "16-passo-pulado-com-motivo");

log(`422 esperado (passo 2) ainda não visto no console: ${expected422}`);
log(`erros no console, na página ou diálogos: ${problems.length}`);
for (const problem of problems) log(`  ${problem}`);
await browser.close();
