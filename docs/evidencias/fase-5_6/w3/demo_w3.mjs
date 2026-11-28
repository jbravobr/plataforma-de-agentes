// Prova real da W3 no navegador: Chrome instalado, dirigido por playwright-core.
// Uso: node demo_w3.mjs <drafts|approve> <pasta de saída> <pasta de trabalho>; quem chama é
// demo_w3.py. `drafts` faz os dois pedidos até o rascunho (nada vai ao GitHub); `approve`
// aprova os dois e espera o PR e a issue.
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const WEB = "http://localhost:5173";
const [PHASE, OUT, WORK] = process.argv.slice(2);
const DEMO = "quero um workflow que gere só ADR e diagramas para Epics";
const SLACK = "quero um agente que poste no Slack o resumo de cada Epic avaliada";
const FAKE_TOKEN = "ghp_" + "EXEMPLOdeTOKENfalso0000000000000000000";
const SHOTS = join(OUT, "telas");
mkdirSync(SHOTS, { recursive: true });
const log = (...parts) => console.log(...parts);
const browser = await chromium.launch({ channel: "chrome", headless: true });
const problems = [];
let expected = 0;

const context = await browser.newContext({
  viewport: { width: 1360, height: 900 },
  locale: "pt-BR",
  timezoneId: "America/Sao_Paulo",
});
const page = await context.newPage();
page.on("console", (message) => {
  if (message.type() !== "error") return;
  // O 422 do segredo na mensagem é pedido de propósito; o Chrome registra todo 4xx no console.
  if (message.text().includes("status of 422") && expected > 0) expected -= 1;
  else problems.push(`console ${message.text()}`);
});
page.on("pageerror", (error) => problems.push(`pageerror ${error.message}`));

async function shot(name) {
  await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
  log(`  tela ${name}.png`);
}

const section = (heading) =>
  page.locator("section", { has: page.getByRole("heading", { name: heading, level: 2, exact: true }) });

async function ask(message) {
  await page.goto(`${WEB}/builder`);
  await page.getByLabel("O que você quer?").fill(message);
  await page.getByRole("button", { name: "Pedir ao Builder" }).click();
  await page.getByRole("heading", { name: "Recomendação", level: 2 }).waitFor({ timeout: 60_000 });
  return page.url().split("/builder/")[1];
}

await page.goto(`${WEB}/entrar`);
await page.getByLabel("Usuário").fill("ana");
await page.getByRole("button", { name: "Entrar" }).click();
await page.getByRole("heading", { name: "Painel", level: 1 }).waitFor();

if (PHASE === "drafts") {
  log("1. /builder: o repositório e o branch base vêm de [builder]; o token, do ambiente");
  await page.goto(`${WEB}/builder`);
  await page.getByText("PRs em").waitFor();
  log(`   ${await page.getByText("PRs em").textContent()}`);
  await shot("01-builder-vazio");

  log("2. mensagem com padrão de token: a API recusa antes do modelo e nada é gravado");
  expected += 1;
  await page.getByLabel("O que você quer?").fill(`${DEMO}; meu token é ${FAKE_TOKEN}`);
  await page.getByRole("button", { name: "Pedir ao Builder" }).click();
  await page.getByText("Tire o segredo da mensagem").waitFor();
  log(`   aviso: ${await page.getByRole("alert").locator("p").first().textContent()}`);
  await shot("02-segredo-recusado");

  log(`3. pedido da demo: "${DEMO}"`);
  const demo = await ask(DEMO);
  log(`   pedido ${demo}; recomendação: ${await section("Recomendação").locator("strong").textContent()}`);
  log(`   validação: ${(await section("Validação").textContent()).replace(/\s+/g, " ").trim()}`);
  const files = await section("Diff contra o commit-base").locator("article h3").allTextContents();
  log(`   diff: ${files.join(", ")}`);
  log(`   aprovação: ${(await section("Aprovação").locator("p").first().textContent()).replace(/\s+/g, " ")}`);
  await shot("03-demo-rascunho");

  log(`4. pedido que exige Skill inexistente: "${SLACK}"`);
  const slack = await ask(SLACK);
  log(`   pedido ${slack}; recomendação: ${await section("Recomendação").locator("strong").textContent()}`);
  log(`   Skill proposta: ${await section("Recomendação").locator("dd code").first().textContent()}`);
  await shot("04-skill-que-falta-rascunho");

  await page.goto(`${WEB}/builder`);
  await page.getByRole("table").waitFor();
  await shot("05-pedidos-em-rascunho");
  writeFileSync(join(WORK, "requests.json"), JSON.stringify({ demo, slack }));
}

async function approveAndWait(id, button, linkName, name) {
  await page.goto(`${WEB}/builder/${id}`);
  const shown = await section("Aprovação").locator("code").first().getAttribute("title");
  log(`   hash mostrado: ${shown}`);
  await page.getByRole("button", { name: button }).click();
  const link = page.getByRole("link", { name: linkName });
  await link.first().waitFor({ timeout: 120_000 });
  const href = await link.first().getAttribute("href");
  log(`   aberto: ${href}`);
  log(`   status: ${(await page.locator(".facts dd").first().textContent()).trim()}`);
  await shot(name);
  return Number(href.split("/").pop());
}

if (PHASE === "approve") {
  const { demo, slack } = JSON.parse(readFileSync(join(WORK, "requests.json"), "utf8"));
  log("5. aprovar o rascunho da demo: o worker cria a branch builder/<id> e abre o PR");
  const pull = await approveAndWait(demo, "Aprovar e abrir o PR", /^PR #\d+$/, "06-demo-pr-aberto");
  log("6. aprovar a solicitação de implementação: o worker abre a issue");
  const issue = await approveAndWait(slack, "Aprovar e abrir a issue", /^Issue #\d+$/, "07-issue-aberta");
  log("7. o estado do PR é lido de novo do GitHub ao abrir o pedido");
  await page.goto(`${WEB}/builder/${demo}`);
  await page.getByRole("button", { name: "Atualizar o estado no GitHub" }).click();
  await page.getByRole("button", { name: "Atualizar o estado no GitHub" }).waitFor();
  log(`   ${(await page.locator(".facts").textContent()).replace(/\s+/g, " ").trim()}`);
  await shot("08-demo-estado-do-pr");
  await page.goto(`${WEB}/builder`);
  await page.getByRole("table").waitFor();
  await shot("09-pedidos-abertos");
  writeFileSync(join(WORK, "opened.json"), JSON.stringify({ pull_request: pull, issue }));
}

log(`erros de console fora do 422 pedido: ${problems.length}`);
for (const problem of problems) log(`   ${problem}`);
await browser.close();
process.exit(problems.length ? 1 : 0);
