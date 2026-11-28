// Demo da G4 no navegador: Chrome instalado, dirigido por playwright-core.
// Uso: node demo_g4.mjs <pasta de saída> <pasta de trabalho> <id da página ligada>; quem chama é demo_g4.py.
import { chromium } from "playwright-core";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const WEB = "http://localhost:5173";
const [OUT, WORK, LINKED] = process.argv.slice(2);
const ISSUE = "PSR-970";
const SHOTS = join(OUT, "telas");
mkdirSync(SHOTS, { recursive: true });
const log = (...parts) => console.log(...parts);
const browser = await chromium.launch({ channel: "chrome", headless: true });
const problems = [];
const mermaidRequests = [];

async function session(user) {
  const context = await browser.newContext({
    viewport: { width: 1360, height: 900 },
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
    acceptDownloads: true,
  });
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(`${user}: console ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`${user}: pageerror ${error.message}`));
  page.on("dialog", (dialog) => {
    problems.push(`${user}: dialog ${dialog.message()}`);
    void dialog.dismiss();
  });
  page.on("request", (request) => {
    if (request.url().includes("/deps/mermaid")) mermaidRequests.push(new URL(page.url()).pathname);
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

/** Pede a geração e espera a proposta; devolve a URL da proposta. */
async function generate(page, agent, kinds = []) {
  await page.goto(`${WEB}/executar`);
  await page.getByLabel("Agente").selectOption({ label: agent });
  for (const kind of kinds) {
    const box = page.getByRole("group", { name: "Tipos de diagrama" }).getByLabel(kind);
    if (!(await box.isChecked())) await box.check();
  }
  await page.getByLabel(/Issue do Jira/).fill(ISSUE);
  await page.getByRole("button", { name: "Executar" }).click();
  await page.locator(".run-status .badge", { hasText: "Aguardando decisão" }).waitFor({ timeout: 180_000 });
  const subtitle = await page.locator(".page-header p").first().textContent();
  const context = await page.getByRole("heading", { name: "Contexto lido" }).locator("..").innerText();
  log(`  execução ${new URL(page.url()).pathname}: ${subtitle}`);
  log(`  contexto lido: ${context.replace(/\n+/g, " | ")}`);
  return page;
}

async function openProposal(page) {
  await page.getByRole("link", { name: "Ver a proposta" }).click();
  await page.getByRole("heading", { name: /^Proposta · / }).waitFor();
  const facts = await page.locator("dl.facts").first().innerText();
  log(`  proposta ${new URL(page.url()).pathname}: ${facts.replace(/\n+/g, " | ")}`);
  return new URL(page.url()).pathname;
}

async function diagrams(page) {
  const figures = page.locator("article.figure");
  const count = await figures.count();
  for (let i = 0; i < count; i += 1) {
    const figure = figures.nth(i);
    const title = await figure.locator("h3").textContent();
    const image = figure.getByRole("img");
    if ((await image.count()) === 0) {
      const failure = await figure.getByRole("alert").textContent().catch(() => "sem imagem");
      log(`  figura "${title}": NÃO desenhou (${failure})`);
      continue;
    }
    await image.evaluate((img) => img.decode());
    const size = await image.evaluate((img) => `${Math.round(img.getBoundingClientRect().width)}x${Math.round(img.getBoundingClientRect().height)} px`);
    const files = await figure.getByRole("link").allTextContents();
    log(`  figura "${title}": desenhada ${size}; anexos ${files.join(", ")}`);
  }
}

async function findings(page) {
  const cards = page.locator("li.finding");
  const items = await cards.evaluateAll((all) =>
    all.map((card) => `${card.querySelector("h3")?.textContent} = ${card.querySelector(".badge")?.textContent}`),
  );
  log(`  achados (na ordem da tela): ${items.join("; ")}`);
  const decision = await page.getByRole("heading", { name: "Decisão" }).boundingBox();
  const rules = await page.getByRole("heading", { name: "O que as regras acharam" }).boundingBox();
  log(`  achados acima dos botões: ${rules.y < decision.y}`);
}

async function approve(page, path) {
  await page.goto(`${WEB}${path}`);
  const hash = await page.locator("dl.facts code[title]").getAttribute("title");
  await page.getByRole("button", { name: "Aprovar" }).click();
  await page.locator(".facts .badge", { hasText: "Publicada no Confluence" }).waitFor({ timeout: 120_000 });
  const link = await page.getByRole("link", { name: "Ver a página publicada" }).getAttribute("href");
  log(`  aprovada com o hash ${hash.slice(0, 12)}…; status Publicada no Confluence; link ${link}`);
}

/** A página do Confluence local em HTML para o navegador, com os SVG anexados no lugar das
 * imagens do storage format. Só para a tela da demo. */
function localPage(title) {
  const dir = join(WORK, "confluence-local", "pages");
  const pages = readdirSync(dir).map((file) => JSON.parse(readFileSync(join(dir, file), "utf8")));
  const page = pages.find((item) => item.title.includes(title));
  const attachments = join(WORK, "confluence-local", "attachments", page.id);
  const body = page.body.replace(
    /<ac:image[^>]*>\s*<ri:attachment ri:filename="([^"]+)"\s*\/>\s*<\/ac:image>/g,
    (_, file) => `<img style="max-width:100%" src="${pathToFileURL(join(attachments, file)).href}">`,
  );
  const files = readdirSync(attachments);
  const html = `<!doctype html><meta charset="utf-8"><body style="font-family:system-ui;margin:24px;max-width:1100px">
<p style="color:#666">Confluence local · página ${page.id} · versão ${page.version} · propriedades: ${Object.keys(page.properties).join(", ")}</p>
<h1>${page.title}</h1>${body}<hr><p style="color:#666">Anexos (${files.length}): ${files.join(", ")}</p></body>`;
  const file = join(WORK, `pagina-${page.id}.html`);
  writeFileSync(file, html);
  return { page, file, files };
}

// 1. ana pede os seis tipos de diagrama
log("1. ana pede os seis tipos de diagrama para PSR-970");
const ana = await session("ana");
const before = mermaidRequests.length;
await generate(ana, "Diagramas de arquitetura", [
  "Infraestrutura na nuvem",
  "Infraestrutura on-premises",
  "C4 nível 1 (contexto)",
  "C4 nível 2 (contêineres)",
  "Workflow numerado",
  "Diagrama de sequência",
]);
log(`  a lib mermaid carregou antes da proposta: ${mermaidRequests.length > before}`);
await shot(ana, "01-diagramas-execucao-contexto");
const diagramsPath = await openProposal(ana);
await ana.locator("article.figure img").nth(5).waitFor({ timeout: 60_000 });
log(`  a lib mermaid carregou na proposta: ${mermaidRequests.some((path) => path.startsWith("/propostas/"))}`);
await diagrams(ana);
await findings(ana);
await shot(ana, "02-diagramas-proposta");
await ana.locator("article.figure").nth(3).screenshot({ path: join(SHOTS, "03-c4-container-desenhado.png") });
log("  tela 03-c4-container-desenhado.png");
const infra = ana.locator("article.figure").nth(0);
await infra.getByRole("button", { name: "Ver em tamanho real" }).click();
await infra.screenshot({ path: join(SHOTS, "03b-infra-nuvem-tamanho-real.png") });
log("  tela 03b-infra-nuvem-tamanho-real.png");

// 2. baixa o .drawio
const [download] = await Promise.all([
  ana.waitForEvent("download"),
  ana.getByRole("link", { name: `${ISSUE}-c4_container.drawio` }).click(),
]);
const drawio = join(OUT, `${ISSUE}-c4_container.drawio`);
await download.saveAs(drawio);
const xml = readFileSync(drawio, "utf8");
log(
  `2. download ${download.suggestedFilename()}: ${xml.length} bytes, começa com <mxfile: ${xml.startsWith("<mxfile")}, ` +
    `${(xml.match(/<mxCell /g) ?? []).length} mxCell`,
);

// 3. ADR e plano de DR
log("3. ana gera o ADR");
await generate(ana, "Redator de ADR");
const adrPath = await openProposal(ana);
await findings(ana);
await diagrams(ana);
await shot(ana, "04-adr-proposta");
log("4. ana gera o plano de DR");
await generate(ana, "Planejador de DR");
const drPath = await openProposal(ana);
await findings(ana);
await diagrams(ana);
await shot(ana, "05-dr-proposta");

// 4. bia aprova as três
log("5. bia aprova as três propostas");
const bia = await session("bia");
for (const path of [adrPath, diagramsPath, drPath]) await approve(bia, path);
await bia.goto(`${WEB}${adrPath}`);
await bia.locator(".facts .badge", { hasText: "Publicada no Confluence" }).waitFor();
await shot(bia, "06-adr-publicada");

// 5. a página publicada (local) e o comentário na issue
log("6. páginas publicadas no Confluence local e comentários na issue");
for (const title of ["ADR", "Diagramas de arquitetura", "Plano de DR"]) {
  const { page, files } = localPage(`] ${title} —`);
  log(`  ${page.title}: página ${page.id} v${page.version}, ${files.length} anexo(s), propriedades ${Object.keys(page.properties).join(", ")}`);
}
const viewer = await browser.newPage({ viewport: { width: 1200, height: 900 } });
await viewer.goto(pathToFileURL(localPage("] ADR —").file).href);
await viewer.screenshot({ path: join(SHOTS, "07-pagina-local-adr.png"), fullPage: true });
log("  tela 07-pagina-local-adr.png");
await viewer.goto(pathToFileURL(localPage("] Diagramas de arquitetura —").file).href);
await viewer.waitForLoadState("load");
await viewer.screenshot({ path: join(SHOTS, "08-pagina-local-diagramas.png"), fullPage: true });
log("  tela 08-pagina-local-diagramas.png");
const comments = JSON.parse(readFileSync(join(WORK, "jira-local", "comments", `${ISSUE}.json`), "utf8"));
log(`  comentários na ${ISSUE}: ${comments.length}`);
for (const comment of comments) log(`    #${comment.id}: ${comment.text.replace(/\n/g, " | ")}`);
const listing = `<!doctype html><meta charset="utf-8"><body style="font-family:system-ui;margin:24px">
<h1>Comentários na ${ISSUE} (Jira local)</h1>${comments
  .map((c) => `<pre style="background:#f4f4f4;padding:12px;white-space:pre-wrap">#${c.id}\n${c.text.replace(/</g, "&lt;")}</pre>`)
  .join("")}</body>`;
writeFileSync(join(WORK, "comentarios.html"), listing);
await viewer.goto(pathToFileURL(join(WORK, "comentarios.html")).href);
await viewer.screenshot({ path: join(SHOTS, "09-comentarios-na-issue.png"), fullPage: true });
log("  tela 09-comentarios-na-issue.png");

// 6. a página ligada muda; o ADR de novo mostra o diff contra a página publicada
log("7. a página ligada muda e ana gera o ADR de novo");
const linkedFile = join(WORK, "confluence-local", "pages", `${LINKED}.json`);
const linked = JSON.parse(readFileSync(linkedFile, "utf8"));
linked.body = "<p>Pedidos vai para o Postgres 16 no Aurora.</p><p>Risco: o backup do banco é diário.</p>";
linked.version += 1;
writeFileSync(linkedFile, JSON.stringify(linked, null, 2));
await generate(ana, "Redator de ADR");
await openProposal(ana);
const caption = await ana.locator(".diff-figure figcaption p").first().textContent();
const changed = await ana.locator(".diff-line.diff-removed, .diff-line.diff-added").allTextContents();
log(`  diff: ${caption}`);
for (const line of changed) log(`    ${line}`);
await shot(ana, "10-adr-de-novo-diff");

// 7. no navegador de verdade, o texto hostil do diagrama não executa
log("8. Mermaid com texto hostil no Chrome, pelo mesmo código da tela");
const hostile = [
  "flowchart TD",
  '  A["<script>window.__pwned=1</script>"] --> B["<img src=x onerror=window.__pwned=2>"]',
  "  click A call alert(document.cookie)",
].join("\n");
const result = await ana.evaluate(async (source) => {
  const ui = await import("/src/ui/MermaidDiagram.tsx");
  const svg = await ui.drawMermaid("hostil", source);
  const img = new Image();
  img.src = ui.svgDataUrl(svg);
  document.body.append(img);
  await img.decode();
  await new Promise((resolve) => setTimeout(resolve, 500));
  return {
    pwned: window.__pwned ?? null,
    script: /<script/i.test(svg),
    onerror: /onerror/i.test(svg),
    width: img.naturalWidth,
  };
}, hostile);
log(`  resultado: ${JSON.stringify(result)}`);
const invalid = await ana.evaluate(async () => {
  const ui = await import("/src/ui/MermaidDiagram.tsx");
  return ui.drawMermaid("invalido", "flowchart TD\n  A-->").then(
    () => "desenhou",
    (error) => String(error.message).split("\n")[0],
  );
});
log(`  Mermaid inválido: ${invalid}`);

log(`erros no console, na página ou diálogos: ${problems.length}`);
for (const problem of problems) log(`  ${problem}`);
await browser.close();
