// Telas do manual do usuário: Chrome instalado, dirigido por playwright-core.
// Uso: node capturar.mjs <pasta das imagens> <pasta de trabalho> [seção ...]; quem chama é
// capturar.py, que sobe os processos e passa no ambiente DATABASE_URL, MANUAL_TRABALHO e
// MANUAL_CAPTURAR. As seções rodam na ordem de SECTIONS; cada uma usa o que as anteriores
// deixaram no banco, então rodar uma seção sozinha pede as anteriores no mesmo banco.
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { join } from "node:path";

const WEB = "http://localhost:5173";
const API = "http://127.0.0.1:8000/api/v1";
const [OUT, WORK, ...ONLY] = process.argv.slice(2);
mkdirSync(OUT, { recursive: true });
const log = (...parts) => console.log(...parts);
// --lang: o campo de data do Chrome segue o idioma do navegador, não o locale do contexto.
const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--lang=pt-BR"] });
const problems = [];
const expected = [];
const sessions = new Map();
let count = 0;

// -- apoio -----------------------------------------------------------------------------------

/** Um ajuste de estado que a tela não faz (conexão de exemplo, gasto, retenção). */
function helper(...args) {
  const output = execFileSync("uv", ["run", "python", process.env.MANUAL_CAPTURAR, ...args], {
    cwd: process.env.MANUAL_REPO,
    env: process.env,
    encoding: "utf8",
  });
  log(`  ${output.trim()}`);
}

/** Chamada direta à API, só para achar ids que a tela já mostrou. */
async function api(user, path) {
  const response = await fetch(`${API}${path}`, { headers: { "X-Dev-User": user } });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

/** Um 4xx que a seção pede de propósito: o Chrome registra no console. */
function expect4xx(status) {
  expected.push(status);
}

async function session(user) {
  if (sessions.has(user)) return sessions.get(user);
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
    colorScheme: "light",
  });
  const page = await context.newPage();
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const status = /status of (\d{3})/.exec(message.text())?.[1];
    const index = status ? expected.indexOf(Number(status)) : -1;
    if (index >= 0) expected.splice(index, 1);
    else problems.push(`${user}: console ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`${user}: pageerror ${error.message}`));
  await page.goto(`${WEB}/entrar`);
  await page.getByLabel("Usuário").fill(user);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByRole("heading", { name: "Início", level: 1 }).waitFor();
  sessions.set(user, page);
  return page;
}

const MARK_STYLE =
  "[data-manual-mark]{outline:3px solid #c2255c !important;outline-offset:4px !important;border-radius:6px}" +
  "tr[data-manual-mark]{outline:none !important}tr[data-manual-mark]>*{background:#fbe0ea !important}";

/** Grava a tela. `crop`: só a área dos elementos, com folga. `mark`: contorna elementos. Sem
 * `crop`, a página inteira (`full`) ou só a janela. */
async function shot(page, name, { crop, mark = [], pad = 16, full = false } = {}) {
  // Uma resposta que chega depois da medida (nome do agente, lista recarregada) muda a altura
  // das linhas e desloca o recorte; a página que consulta sozinha nunca fica ociosa, daí o teto.
  await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
  // Sem foco: o contorno de foco do campo recém-preenchido não é destaque do manual. Num
  // diálogo aberto o foco fica, porque tirar o foco dele não muda nada na tela.
  await page.evaluate(() => {
    window.scrollTo(0, 0);
    if (!document.querySelector("dialog[open]")) document.activeElement?.blur();
  });
  await page.addStyleTag({ content: MARK_STYLE });
  for (const locator of [mark].flat()) {
    const marked = await locator.evaluateAll((items) => {
      items.forEach((item) => (item.dataset.manualMark = "1"));
      return items.length;
    });
    if (!marked) throw new Error(`${name}: o destaque não achou nada`);
  }
  const options = { path: join(OUT, `${name}.png`), animations: "disabled" };
  const viewport = page.viewportSize();
  if (crop) {
    // A janela cresce até a altura da página antes de medir: sem barra de rolagem, o texto
    // quebra igual na medida e na foto, e o recorte cai onde deve.
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width: viewport.width, height: Math.max(viewport.height, height) });
    const boxes = [];
    for (const locator of [crop].flat()) {
      const found = await locator.evaluateAll((items) =>
        items.map((item) => {
          const rect = item.getBoundingClientRect();
          return { x: rect.left + window.scrollX, y: rect.top + window.scrollY, w: rect.width, h: rect.height };
        }),
      );
      // Uma área que não existe na tela é erro do roteiro, não recorte menor.
      if (!found.length) throw new Error(`${name}: o recorte não achou ${locator}`);
      boxes.push(...found);
    }
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    const x = Math.max(0, Math.min(...boxes.map((box) => box.x)) - pad);
    const y = Math.max(0, Math.min(...boxes.map((box) => box.y)) - pad);
    const right = Math.min(width, Math.max(...boxes.map((box) => box.x + box.w)) + pad);
    const bottom = Math.max(...boxes.map((box) => box.y + box.h)) + pad;
    Object.assign(options, { clip: { x, y, width: right - x, height: bottom - y } });
  } else if (full) {
    // A janela cresce até a altura da página, em vez de `fullPage`: um elemento fixo na tela
    // (o cartão Decisão, o menu lateral) fica no lugar dele e não por cima do resto.
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width: viewport.width, height: Math.max(viewport.height, height) });
  }
  await page.screenshot(options);
  await page.setViewportSize(viewport);
  await page.evaluate(() => document.querySelectorAll("[data-manual-mark]").forEach((item) => delete item.dataset.manualMark));
  count += 1;
  log(`  imagem ${name}.png`);
}

/** Grava só um elemento, recortado pelo próprio navegador. */
async function shotElement(page, locator, name) {
  await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
  await locator.screenshot({ path: join(OUT, `${name}.png`), animations: "disabled" });
  count += 1;
  log(`  imagem ${name}.png`);
}

const section = (page, heading) =>
  page
    .locator("section", { has: page.getByRole("heading", { name: heading, level: 2, exact: typeof heading === "string" }) })
    .first();
const finding = (page, mandate) => page.locator("li.finding", { hasText: `Regra ${mandate} v` });
const runStatus = (page) => page.locator(".run-status .badge");
const header = (page) => page.locator("header.page-header");
const dialog = (page) => page.locator("dialog[open]");

/** Espera o status da execução (a tela consulta sozinha enquanto ela anda). */
async function waitRun(page, label, seconds = 120) {
  await page.locator(".run-status .badge", { hasText: label }).waitFor({ timeout: seconds * 1000 });
}

/** Abre a página de novo até `ready` valer: a tela só consulta sozinha enquanto a execução
 * anda; uma decisão em outra aba não chega aqui sem recarregar. */
async function until(page, url, ready, what, seconds = 240) {
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    await page.goto(url);
    await page.locator(".run-status .badge, dl.facts .badge").first().waitFor();
    for (let i = 0; i < 10; i += 1) {
      if (await ready(page)) return;
      await page.waitForTimeout(500);
    }
  }
  throw new Error(`tempo esgotado esperando ${what}`);
}

async function runAgent(page, agent, issue, options = {}) {
  await page.goto(`${WEB}/executar`);
  await page.getByLabel("Agente").selectOption({ label: agent });
  await page.getByLabel("Issue do Jira").fill(issue);
  for (const [label, checked] of Object.entries(options)) {
    await page.getByLabel(label, { exact: true }).setChecked(checked);
  }
  await page.getByRole("button", { name: "Executar", exact: true }).click();
  await page.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
  return page.url();
}

async function approveHere(page, done) {
  await page.getByRole("button", { name: "Aprovar", exact: true }).click();
  await page.locator("dl.facts .badge", { hasText: done }).waitFor({ timeout: 180_000 });
}

// -- seções ----------------------------------------------------------------------------------

async function inicio() {
  log("início: entrar");
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: "pt-BR", colorScheme: "light" });
  const page = await context.newPage();
  await page.goto(`${WEB}/entrar`);
  await page.getByRole("heading", { name: "Entrar no modo de desenvolvimento" }).waitFor();
  await shot(page, "inicio-entrar-dev", { crop: page.locator("main.login") });
  // A tela de produção: a API em modo OIDC só muda a resposta de /auth/config.
  await page.route("**/api/v1/auth/config", (route) =>
    route.fulfill({
      json: { mode: "oidc", oidc: { issuer: "https://login.exemplo.com", audience: "plataforma" } },
    }),
  );
  await page.goto(`${WEB}/entrar`);
  await page.getByRole("button", { name: "Entrar com o provedor de identidade" }).waitFor();
  await shot(page, "inicio-entrar-oidc", { crop: page.locator("main.login") });
  await context.close();
}

async function tutorial() {
  log("tutorial: primeira avaliação da PSR-700");
  const ana = await session("ana");
  await ana.getByRole("link", { name: "Executar agente", exact: true }).first().click();
  await ana.getByRole("heading", { name: "Executar agente", level: 1 }).waitFor();
  await shot(ana, "tutorial-01-formulario-vazio", { crop: [header(ana), ana.locator("form")] });
  await ana.getByLabel("Agente").selectOption({ label: "Arquiteto de Soluções" });
  await ana.getByLabel("Issue do Jira").fill("PSR-700");
  await shot(ana, "tutorial-02-formulario-preenchido", {
    crop: [header(ana), ana.locator("form")],
    mark: [ana.getByLabel("Agente"), ana.getByLabel("Issue do Jira"), ana.getByRole("button", { name: "Executar", exact: true })],
  });
  await ana.getByRole("button", { name: "Executar", exact: true }).click();
  await ana.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
  writeFileSync(join(WORK, "tutorial-run.txt"), ana.url());
  await waitRun(ana, "Concluída");
  await ana.getByRole("heading", { name: "Achados" }).waitFor();
  log(`  status ${await runStatus(ana).textContent()}`);
  await shot(ana, "tutorial-03-execucao-concluida", {
    crop: [header(ana), ana.locator(".run-status"), section(ana, "Linha do tempo")],
    mark: runStatus(ana),
  });
  const overall = section(ana, "Achados").locator("p").first();
  log(`  ${await overall.textContent()}`);
  await shot(ana, "tutorial-04-achados", { crop: section(ana, "Achados"), mark: overall });
  await shot(ana, "tutorial-05-achado-nao-atende", { crop: finding(ana, "ARQ-021"), mark: finding(ana, "ARQ-021").locator("mark") });
  await ana.getByRole("button", { name: "Concordo com o achado da regra ARQ-014" }).click();
  await finding(ana, "ARQ-014").getByText("Você concordou com este achado.").waitFor();
  await shot(ana, "tutorial-06-concordo", { crop: finding(ana, "ARQ-014"), mark: finding(ana, "ARQ-014").locator(".feedback-given") });
  await ana.getByText("Detalhes para suporte").click();
  await shot(ana, "referencia-detalhes-para-suporte", { crop: ana.locator("details.section").last() });
  await ana.getByRole("link", { name: "Execuções", exact: true }).click();
  await ana.getByRole("heading", { name: "Minhas execuções" }).waitFor();
  await ana.locator("tbody tr").first().waitFor();
  await shot(ana, "tutorial-07-lista-de-execucoes", { crop: [header(ana), ana.locator(".filters"), ana.locator("table")], mark: ana.locator("tbody tr").first() });
}

async function jira() {
  log("jira: a página de conexão");
  const ana = await session("ana");
  await ana.getByRole("link", { name: "Jira", exact: true }).click();
  await ana.getByRole("heading", { name: "Conectar Jira" }).waitFor();
  await ana.getByText("Não conectado").waitFor();
  await shot(ana, "jira-01-nao-conectado", { crop: [header(ana), ana.locator(".card")], mark: ana.getByRole("button", { name: "Conectar o Jira" }) });
  expect4xx(503);
  await ana.getByRole("button", { name: "Conectar o Jira" }).click();
  await ana.getByText("jira_oauth_not_configured").waitFor();
  await shot(ana, "referencia-oauth-nao-configurado", { crop: ana.locator(".card .notice") });
  helper("_conexao", "ana", "completa");
  await ana.goto(`${WEB}/jira?status=connected`);
  await ana.getByText("Jira conectado.").waitFor();
  await ana.locator("dl.facts").waitFor();
  await shot(ana, "jira-02-conectado", { crop: [header(ana), ana.locator(".notice").first(), ana.locator(".card")] });
  helper("_conexao", "ana", "leitura");
  await ana.goto(`${WEB}/jira`);
  await ana.getByRole("button", { name: "Reconectar o Jira" }).waitFor();
  await shot(ana, "jira-03-somente-leitura", { crop: ana.locator(".card"), mark: ana.getByRole("button", { name: "Reconectar o Jira" }) });
  await ana.goto(`${WEB}/jira?error=access_denied`);
  await ana.getByText("Você recusou o acesso na Atlassian").waitFor();
  await shot(ana, "referencia-jira-acesso-recusado", { crop: ana.locator("main .notice").first() });
  helper("_conexao", "ana", "completa");
}

async function feedback() {
  log("feedback: discordar de um achado da PSR-701");
  const ana = await session("ana");
  await runAgent(ana, "Arquiteto de Soluções", "PSR-701");
  await waitRun(ana, "Concluída");
  await finding(ana, "ARQ-014").waitFor();
  log(`  ARQ-014: ${(await finding(ana, "ARQ-014").locator("p").first().textContent()).trim()}`);
  await shot(ana, "feedback-01-achado-discutivel", { crop: finding(ana, "ARQ-014"), mark: ana.getByRole("button", { name: "Discordo do achado da regra ARQ-014" }) });
  await ana.getByRole("button", { name: "Discordo do achado da regra ARQ-014" }).click();
  const box = dialog(ana);
  await box.getByLabel("Gabarito").waitFor();
  await box.getByLabel("Atende", { exact: true }).check();
  await box
    .getByLabel("Comentário")
    .fill("A descrição explica a motivação: a fila cai toda segunda-feira e atrasa as notificações em até duas horas.");
  await shot(ana, "feedback-02-discordo", { crop: box, pad: 2 });
  await box.getByRole("button", { name: "Enviar discordância" }).click();
  await finding(ana, "ARQ-014").getByText("Você discordou deste achado").waitFor();
  log(`  ${(await finding(ana, "ARQ-014").locator(".feedback-given").textContent()).trim()}`);
  await shot(ana, "feedback-03-discordancia-registrada", { crop: finding(ana, "ARQ-014"), mark: finding(ana, "ARQ-014").locator(".feedback-given") });

  log("feedback: issue que não existe");
  await runAgent(ana, "Arquiteto de Soluções", "PSR-799");
  await waitRun(ana, "Falhou");
  await shot(ana, "referencia-issue-nao-encontrada", { crop: [header(ana), ana.locator(".run-status"), ana.locator(".notice-bad")] });
}

async function correcao() {
  log("correção: propor, aprovar, rejeitar e desatualizar");
  const ana = await session("ana");
  const tutorialRun = readFileSync(join(WORK, "tutorial-run.txt"), "utf8").trim();
  await ana.goto(tutorialRun);
  await finding(ana, "ARQ-021").waitFor();
  const propose = ana.getByRole("button", { name: "Propor correção para a regra ARQ-021" });
  await shot(ana, "correcao-01-propor", { crop: finding(ana, "ARQ-021"), mark: propose });
  await propose.click();
  await ana.waitForURL((url) => url.href !== tutorialRun && /\/execucoes\//.test(url.pathname));
  await waitRun(ana, "Aguardando decisão");
  await shot(ana, "correcao-02-execucao-da-proposta", {
    crop: [header(ana), ana.locator("main > p").first(), ana.locator(".run-status"), ana.locator(".notice").first(), section(ana, "Linha do tempo")],
    mark: ana.getByRole("link", { name: "Ver a proposta" }),
  });

  log("  início com a proposta pendente");
  await ana.getByRole("link", { name: "Início", exact: true }).click();
  await ana.getByRole("heading", { name: "Esperando você" }).waitFor();
  await section(ana, "Esperando você").locator("li.todo").first().waitFor();
  await shot(ana, "inicio-painel", { full: true, mark: ana.locator("nav.mainnav") });

  await ana.goBack();
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.locator("h2#decisao").waitFor();
  await shot(ana, "correcao-03-proposta", { full: true });
  await shot(ana, "correcao-04-diff-e-decisao", {
    crop: [section(ana, /^O que muda no campo /), section(ana, "Decisão")],
    mark: ana.getByRole("button", { name: "Aprovar", exact: true }),
  });
  const proposalUrl = ana.url();

  log("  conexão só de leitura: a tela não oferece Aprovar");
  helper("_conexao", "ana", "leitura");
  await ana.reload();
  await ana.getByText("A sua conexão com o Jira só permite leitura").waitFor();
  await shot(ana, "correcao-05-sem-escrita", { crop: section(ana, "Decisão") });
  helper("_conexao", "ana", "completa");
  await ana.reload();
  await ana.getByRole("button", { name: "Aprovar", exact: true }).waitFor();
  await approveHere(ana, "Aplicada no Jira");
  await shot(ana, "correcao-06-aplicada", {
    crop: [header(ana), ana.locator("dl.facts").first(), ana.locator("main > .notice").first(), section(ana, "Decisão registrada"), section(ana, "Histórico")],
    mark: ana.locator("dl.facts .badge").first(),
  });
  await ana.goto(tutorialRun);
  await finding(ana, "ARQ-021").getByText("Proposta de correção:").waitFor();
  await shot(ana, "correcao-07-achado-com-proposta", { crop: finding(ana, "ARQ-021"), mark: finding(ana, "ARQ-021").getByText("Proposta de correção:") });

  log("  rejeitar a proposta de ARQ-014 na PSR-702");
  const run702 = await runAgent(ana, "Arquiteto de Soluções", "PSR-702");
  await waitRun(ana, "Concluída");
  await ana.getByRole("button", { name: "Propor correção para a regra ARQ-014" }).click();
  await waitRun(ana, "Aguardando decisão");
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.getByRole("button", { name: "Rejeitar", exact: true }).click();
  await dialog(ana)
    .getByLabel("Nota")
    .fill("O texto proposto não diz a motivação real. Vou reescrever a descrição com o time.");
  await shot(ana, "correcao-08-rejeitar", { crop: dialog(ana), pad: 2 });
  await dialog(ana).getByRole("button", { name: "Rejeitar proposta" }).click();
  await ana.locator("dl.facts .badge", { hasText: "Rejeitada" }).waitFor();
  await shot(ana, "correcao-09-rejeitada", { crop: [ana.locator("dl.facts").first(), ana.locator("main > .notice").first(), section(ana, "Decisão registrada")] });

  log("  proposta desatualizada: o campo muda no Jira antes da aprovação");
  await ana.goto(run702);
  await ana.getByRole("button", { name: "Propor correção para a regra ARQ-021" }).click();
  await waitRun(ana, "Aguardando decisão");
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.locator("h2#decisao").waitFor();
  // Alguém edita os critérios de aceite da PSR-702 no Jira (o overlay do modo snapshot).
  mkdirSync(join(WORK, "jira-local"), { recursive: true });
  writeFileSync(join(WORK, "jira-local", "PSR-702.yaml"), "acceptance_criteria: O banco novo aceita as gravações do sistema de pedidos.\n");
  await approveHere(ana, "Desatualizada");
  await shot(ana, "correcao-10-desatualizada", {
    crop: [ana.locator("dl.facts").first(), ana.locator("main > .notice").first()],
    mark: ana.locator("dl.facts .badge").first(),
  });

  await ana.getByRole("link", { name: "Propostas", exact: true }).click();
  await ana.getByRole("heading", { name: "Propostas", level: 1 }).waitFor();
  await ana.locator("tbody tr").first().waitFor();
  await shot(ana, "correcao-11-lista-de-propostas", { crop: [header(ana), ana.locator(".filters"), ana.locator("table")] });
  writeFileSync(join(WORK, "proposta-aplicada.txt"), proposalUrl);
}

async function geracao() {
  log("geração: diagramas, ADR e plano de DR da PSR-710");
  const ana = await session("ana");
  await ana.goto(`${WEB}/executar`);
  await ana.getByLabel("Agente").selectOption({ label: "Diagramas de arquitetura" });
  await ana.getByLabel("Issue do Jira").fill("PSR-710");
  const kinds = ana.getByRole("group", { name: "Tipos de diagrama" });
  await kinds.waitFor();
  await kinds.getByLabel("Infraestrutura na nuvem").check();
  await shot(ana, "geracao-01-executar-diagramas", { crop: [header(ana), ana.locator("form")], mark: kinds });
  await ana.getByRole("button", { name: "Executar", exact: true }).click();
  await ana.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
  await waitRun(ana, "Aguardando decisão", 240);
  await section(ana, "Contexto lido").waitFor();
  await shot(ana, "geracao-02-execucao", {
    crop: [header(ana), ana.locator(".run-status"), ana.locator(".notice").first(), section(ana, "Contexto lido")],
    mark: section(ana, "Contexto lido"),
  });
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.getByRole("heading", { name: "Diagramas e anexos" }).waitFor();
  await ana.locator(".figure img, .figure svg").first().waitFor({ timeout: 60_000 });
  await ana.waitForTimeout(1000);
  await shot(ana, "geracao-03-proposta-topo", { crop: [header(ana), ana.locator("dl.facts").first(), ana.locator("main > .notice").first()] });
  await shot(ana, "geracao-04-diagrama", { crop: ana.locator("article.figure").nth(1), pad: 8 });
  await shot(ana, "geracao-05-regras", { crop: section(ana, "O que as regras acharam") });
  await shot(ana, "geracao-06-decisao", { crop: section(ana, "Decisão"), mark: ana.getByRole("button", { name: "Aprovar", exact: true }) });
  await approveHere(ana, "Publicada no Confluence");
  await shot(ana, "geracao-07-publicada", {
    crop: [ana.locator("dl.facts").first(), ana.locator("main > .notice").first()],
    mark: ana.getByRole("link", { name: "Ver a página publicada" }),
  });

  log("  ADR");
  await runAgent(ana, "Redator de ADR", "PSR-710");
  await waitRun(ana, "Aguardando decisão", 240);
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.getByRole("heading", { name: "Conteúdo novo da página" }).waitFor();
  await shot(ana, "geracao-08-adr", { crop: [header(ana), ana.locator("dl.facts").first(), section(ana, "Conteúdo novo da página")] });
  await approveHere(ana, "Publicada no Confluence");

  log("  plano de DR");
  await runAgent(ana, "Planejador de DR", "PSR-710");
  await waitRun(ana, "Aguardando decisão", 240);
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.getByRole("heading", { name: "O que as regras acharam" }).waitFor();
  await shot(ana, "geracao-09-dr-regras", { crop: section(ana, "O que as regras acharam") });
  await approveHere(ana, "Publicada no Confluence");

  log("  diagramas de novo, sem a infraestrutura na nuvem: a página já existe");
  await runAgent(ana, "Diagramas de arquitetura", "PSR-710");
  await waitRun(ana, "Aguardando decisão", 240);
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await ana.getByRole("heading", { name: "O que muda na página" }).waitFor();
  await shot(ana, "geracao-10-pagina-existente", {
    crop: [ana.locator("dl.facts").first(), section(ana, "O que muda na página").locator("figcaption")],
    mark: ana.locator("dl.facts dd", { hasText: "Existente" }),
  });
  await ana.getByRole("heading", { name: "Anexos antigos que ficam na página" }).waitFor();
  await shot(ana, "geracao-11-anexos-antigos", { crop: section(ana, "Anexos antigos que ficam na página") });
  await ana.getByRole("button", { name: "Rejeitar", exact: true }).click();
  await dialog(ana).getByLabel("Nota").fill("A versão publicada, com a infraestrutura na nuvem, já serve.");
  await dialog(ana).getByRole("button", { name: "Rejeitar proposta" }).click();
  await ana.locator("dl.facts .badge", { hasText: "Rejeitada" }).waitFor();
}

const waitingOn = (step) => async (page) =>
  (await page.locator("li.step-waiting h3", { hasText: `Passo ${step} ·` }).count()) > 0;

async function workflow() {
  log("workflow: Issue completa na PSR-720 e na PSR-721");
  const ana = await session("ana");
  await ana.getByRole("link", { name: "Executar fluxo", exact: true }).first().click();
  await ana.getByRole("heading", { name: "Executar fluxo", level: 1 }).waitFor();
  await ana.getByLabel(/Issue do Jira/).fill("PSR-0");
  expect4xx(422);
  await ana.getByRole("button", { name: "Executar fluxo" }).click();
  await ana.locator(".field-error").waitFor();
  await shot(ana, "workflow-02-chave-recusada", { crop: ana.locator(".field", { has: ana.locator(".field-error") }) });
  await ana.getByLabel(/Issue do Jira/).fill("PSR-720");
  await shot(ana, "workflow-01-executar", {
    crop: [header(ana), ana.locator("form")],
    mark: [ana.getByRole("list", { name: "Passos" }), ana.getByRole("group", { name: /^Passo diagramas/ })],
  });
  await ana.getByRole("button", { name: "Executar fluxo" }).click();
  await ana.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
  const runUrl = ana.url();
  await until(ana, runUrl, waitingOn("adr"), "a proposta do ADR");
  await shot(ana, "workflow-03-espera-adr", {
    crop: [header(ana), ana.locator(".run-status"), ana.locator(".notice").first(), section(ana, "Passos")],
    mark: ana.locator("li.step-waiting"),
  });
  await ana.getByRole("link", { name: "Ver a execução do passo dor" }).click();
  await ana.getByRole("link", { name: "execução do fluxo" }).waitFor();
  await shot(ana, "workflow-04-execucao-do-passo", {
    crop: [header(ana), ana.locator("main > p").first(), ana.locator(".run-status")],
    mark: ana.getByRole("link", { name: "execução do fluxo" }),
  });
  for (const step of ["adr", "diagramas", "dr"]) {
    await until(ana, runUrl, waitingOn(step), `a proposta do passo ${step}`);
    await ana.getByRole("link", { name: `Decidir a proposta do passo ${step}` }).click();
    await ana.locator("h2#decisao").waitFor();
    await approveHere(ana, "Publicada no Confluence");
    log(`  passo ${step}: publicada`);
  }
  await until(ana, runUrl, async (page) => (await runStatus(page).textContent()) === "Concluída", "o fim do workflow");
  await shot(ana, "workflow-05-concluido", { crop: [header(ana), ana.locator(".run-status"), section(ana, "Passos")] });
  await ana.getByRole("link", { name: "Execuções", exact: true }).click();
  await ana.getByText("Fluxo de agentes · Issue completa").first().waitFor();
  await shot(ana, "workflow-06-lista", { crop: [header(ana), ana.locator("thead"), ana.locator("tbody tr").nth(5)], pad: 4, mark: ana.locator("tbody tr", { hasText: "Fluxo de agentes" }).first() });

  await ana.goto(`${WEB}/executar-workflow?workflow=issue_completa`);
  await ana.getByLabel(/Issue do Jira/).fill("PSR-721");
  await ana.getByRole("button", { name: "Executar fluxo" }).click();
  await ana.waitForURL(/\/execucoes\/[0-9a-f-]{36}$/);
  const skipped = ana.url();
  await until(ana, skipped, async (page) => (await runStatus(page).textContent()) === "Concluída", "o fim do workflow da PSR-721");
  await shot(ana, "workflow-07-passo-pulado", {
    crop: [header(ana), ana.locator(".run-status"), section(ana, "Passos")],
    mark: ana.locator("li.step", { has: ana.locator("h3", { hasText: "Passo arquitetura ·" }) }),
  });
}

async function regras() {
  log("regras: criar, revisar, aprovar, versionar e importar");
  const ana = await session("ana");
  await ana.getByRole("link", { name: "Regras", exact: true }).click();
  await ana.getByRole("heading", { name: "Regras", level: 1 }).waitFor();
  await ana.locator("tbody tr").first().waitFor();
  await shot(ana, "regras-01-lista", { crop: [header(ana), ana.locator(".filters"), ana.locator("tbody tr").nth(5)], mark: ana.locator(".filters"), pad: 4 });

  await ana.getByRole("link", { name: "Nova regra" }).click();
  await ana.getByLabel("Identificador").fill("ARQ-030");
  await ana.getByLabel("Título").fill("Descrição diz se a mudança toca dado pessoal");
  await ana.getByLabel("Texto").fill("A descrição informa se a mudança lê, grava ou apaga dado pessoal de clientes.");
  await ana.getByRole("group", { name: "Agentes" }).getByLabel("Arquiteto de Soluções").check();
  await ana.getByLabel("Outros responsáveis").fill("bia");
  await shot(ana, "regras-02-nova", { crop: [header(ana), ana.locator("form")] });
  await ana.getByRole("button", { name: "Criar rascunho" }).click();
  await ana.waitForURL(/\/regras\/ARQ-030$/);
  await ana.getByRole("button", { name: "Editar rascunho" }).click();
  const form = ana.getByRole("form", { name: "Rascunho v1" });
  await form.getByLabel("Severidade").selectOption({ label: "Obrigatória" });
  await form.getByLabel("Projetos").fill("PSR");
  await form.getByLabel("Tipos de issue").fill("Story");
  await form.getByRole("group", { name: "Campos lógicos" }).getByLabel("Descrição", { exact: false }).first().check();
  await form.getByLabel("Válida desde").fill("2026-11-01");
  await form.getByLabel("Fonte").fill("Política de privacidade de dados, seção 4");
  await form.getByLabel("Área responsável").fill("arquitetura");
  await shot(ana, "regras-03-editar-rascunho", { crop: form });
  await form.getByRole("button", { name: "Salvar rascunho" }).click();
  await ana.getByRole("button", { name: "Enviar para revisão" }).waitFor();
  await shot(ana, "regras-04-rascunho", { crop: [header(ana), ana.locator("nav.tabs"), section(ana, "Versão v1 · Rascunho")], mark: ana.getByRole("button", { name: "Enviar para revisão" }) });
  await ana.getByRole("button", { name: "Enviar para revisão" }).click();
  await ana.getByRole("heading", { name: "Versão v1 · Em revisão" }).waitFor();
  expect4xx(409);
  await ana.getByRole("button", { name: "Aprovar", exact: true }).click();
  await ana.getByText("Você criou ou editou esta versão").waitFor();
  await shot(ana, "regras-05-mesma-pessoa", { crop: ana.locator(".notice-bad") });

  const bia = await session("bia");
  await bia.goto(`${WEB}/regras/ARQ-030`);
  await bia.getByRole("button", { name: "Pedir mudança" }).click();
  await dialog(bia).getByLabel("Nota").fill("Diga também onde o dado pessoal fica guardado e por quanto tempo.");
  await shot(bia, "regras-06-pedir-mudanca", { crop: dialog(bia), pad: 2 });
  await dialog(bia).getByRole("button", { name: "Pedir mudança" }).click();
  await bia.getByRole("heading", { name: "Versão v1 · Rascunho" }).waitFor();

  await ana.goto(`${WEB}/regras/ARQ-030`);
  await ana.getByText("Nota da revisão:").waitFor();
  await shot(ana, "regras-07-nota-da-revisao", { crop: [section(ana, "Versão v1 · Rascunho").locator(".notice"), ana.locator(".actions").first()] });
  await ana.getByRole("button", { name: "Editar rascunho" }).click();
  await ana
    .getByRole("form", { name: "Rascunho v1" })
    .getByLabel("Texto")
    .fill("A descrição informa se a mudança lê, grava ou apaga dado pessoal de clientes, onde o dado fica e por quanto tempo.");
  await ana.getByRole("button", { name: "Salvar rascunho" }).click();
  await ana.getByRole("button", { name: "Enviar para revisão" }).click();
  await ana.getByRole("heading", { name: "Versão v1 · Em revisão" }).waitFor();

  await bia.reload();
  await bia.getByRole("button", { name: "Aprovar", exact: true }).click();
  await bia.getByRole("heading", { name: "Versão v1 · Aprovada" }).waitFor();
  await shot(bia, "regras-08-aprovada", { crop: [header(bia), section(bia, "Versão v1 · Aprovada")] });

  log("  nova versão");
  await ana.goto(`${WEB}/regras/ARQ-030`);
  await ana.getByRole("button", { name: "Criar nova versão" }).click();
  await ana.getByRole("heading", { name: "Versão v2 · Rascunho" }).waitFor();
  await ana.getByRole("button", { name: "Editar rascunho" }).click();
  await ana
    .getByRole("form", { name: "Rascunho v2" })
    .getByLabel("Texto")
    .fill(
      "A descrição informa se a mudança lê, grava ou apaga dado pessoal de clientes, onde o dado fica e por quanto tempo.\nVale também para dado pessoal de funcionários.",
    );
  await ana.getByRole("button", { name: "Salvar rascunho" }).click();
  await ana.getByRole("button", { name: "Enviar para revisão" }).click();
  await ana.getByRole("heading", { name: "Versão v2 · Em revisão" }).waitFor();
  await bia.reload();
  await bia.getByRole("button", { name: "Aprovar", exact: true }).click();
  await bia.getByRole("heading", { name: "Versão v2 · Aprovada" }).waitFor();
  await bia.getByRole("link", { name: "Versões" }).click();
  await bia.getByRole("heading", { name: "Comparar versões" }).waitFor();
  await bia.getByText(/campos? mud/).waitFor();
  await shot(bia, "regras-09-versoes", { crop: section(bia, "Versões") });
  await bia.getByRole("link", { name: "Histórico" }).click();
  await bia.locator("ol.timeline li").first().waitFor();
  await shot(bia, "regras-10-historico", { crop: section(bia, "Histórico") });
}

async function importacao() {
  log("regras: aposentar (só o diálogo) e importar prompts Rovo");
  const bia = await session("bia");
  await bia.goto(`${WEB}/regras/ARQ-030`);
  await bia.getByRole("button", { name: "Aposentar" }).click();
  await shot(bia, "regras-11-aposentar", { crop: dialog(bia), pad: 2 });
  await dialog(bia).getByRole("button", { name: "Cancelar" }).click();

  const ana = await session("ana");
  await ana.goto(`${WEB}/regras/importar`);
  await ana.getByLabel("Agente").selectOption({ label: "Arquiteto de Soluções" });
  await ana.getByLabel("YAML dos prompts").fill(readFileSync(join(WORK, "rovo.yaml"), "utf8"));
  await ana.getByText("2 prompts lidos").waitFor();
  await shot(ana, "regras-12-importar", { crop: [header(ana), ana.locator("form")] });
  await ana.getByRole("button", { name: "Importar", exact: true }).click();
  await ana.getByRole("heading", { name: "Resultado da importação" }).waitFor();
  await shot(ana, "regras-13-resultado-da-importacao", { crop: section(ana, "Resultado da importação") });
  await ana.getByRole("link", { name: "ROVO-API-001" }).click();
  await ana.getByRole("link", { name: "Origem" }).click();
  await ana.getByRole("heading", { name: "Prompt original" }).waitFor();
  await shot(ana, "regras-14-origem", { crop: [header(ana), section(ana, "Origem")] });
}

async function gabaritos() {
  log("gabaritos: ana critica um rótulo da semente; o owner vê a crítica e o caso proposto");
  const ana = await session("ana");
  const suite = "solution_architect-smoke";
  const cases = await api("ana", `/suites/${suite}/cases?status=accepted&limit=100`);
  const target = cases.items.find((item) => item.id === "sa-03") ?? cases.items[0];
  await ana.goto(`${WEB}/casos/${target.id}`);
  await ana.getByText("Criticar este caso ou um rótulo").click();
  const critique = ana.getByRole("form", { name: "Abrir crítica" });
  const option = await critique.getByLabel("Alvo").locator("option", { hasText: "para ARQ-021" }).first().getAttribute("value");
  await critique.getByLabel("Alvo").selectOption(option);
  await critique.getByLabel("Tipo").selectOption({ label: "Rótulo errado" });
  await critique.getByLabel("Inconclusivo", { exact: true }).check();
  await critique.getByLabel("Crítica").fill("\"Rápido\" é vago, mas o critério não diz qual relatório; prefiro Inconclusivo até o time detalhar.");
  await shot(ana, "gabaritos-08-abrir-critica", { crop: critique });
  await critique.getByRole("button", { name: "Abrir crítica" }).click();
  await critique.getByText("Crítica aberta.").waitFor();

  const owner = await session("arquitetura");
  await owner.reload();
  await owner.getByRole("heading", { name: "Casos propostos aguardando meu aceite" }).waitFor();
  await section(owner, "Casos propostos aguardando meu aceite").locator("li").first().waitFor();
  await section(owner, "Críticas abertas nos meus gabaritos").locator("li").first().waitFor();
  await shot(owner, "gabaritos-01-painel-do-owner", {
    crop: [section(owner, "Críticas abertas nos meus gabaritos"), section(owner, "Casos propostos aguardando meu aceite")],
  });
  await owner.getByRole("link", { name: "Gabaritos", exact: true }).click();
  await owner.locator("tbody tr").first().waitFor();
  await shot(owner, "gabaritos-02-lista", { crop: [header(owner), owner.locator("table")] });
  await owner.getByRole("link", { name: "Arquiteto de Soluções (smoke)" }).click();
  await owner.getByRole("heading", { name: "Casos", level: 2 }).waitFor();
  await owner.locator("tbody tr").first().waitFor();
  await shot(owner, "gabaritos-03-gabarito", { crop: [header(owner), owner.locator("dl.facts"), owner.locator("nav.tabs"), owner.locator(".filters")] });

  await owner.getByRole("link", { name: "Início", exact: true }).click();
  await section(owner, "Casos propostos aguardando meu aceite").locator("li a").first().click();
  await owner.getByRole("heading", { name: "Snapshot da issue" }).waitFor();
  const caseUrl = owner.url();
  await shot(owner, "gabaritos-04-caso-proposto", {
    crop: [header(owner), owner.locator("main > dl.facts"), section(owner, "Snapshot da issue"), section(owner, "Rótulos e consenso por regra")],
    mark: owner.locator("header.page-header .actions"),
  });
  const label = owner.getByRole("form", { name: "Rotular o caso" });
  await label.getByLabel("Regra").selectOption("ARQ-014");
  await label.getByLabel("Atende", { exact: true }).check();
  await label.getByLabel("Justificativa").fill("A descrição diz o problema (a fila cai toda segunda) e o efeito no negócio.");
  await shot(owner, "gabaritos-05-rotular", { crop: section(owner, "Rotular") });
  await label.getByRole("button", { name: "Gravar rótulo" }).click();
  await label.getByText("Rótulo gravado.").waitFor();
  await label.getByLabel("Regra").selectOption("ARQ-021");
  await label.getByLabel("Atende", { exact: true }).check();
  await label.getByLabel("Justificativa").fill("Volume por hora e tempo de espera são observáveis.");
  await label.getByRole("button", { name: "Gravar rótulo" }).click();
  await owner.getByRole("button", { name: "Aceitar caso" }).click();
  await owner.locator("header.page-header .badge", { hasText: "Aceito" }).waitFor();
  await shot(owner, "gabaritos-06-caso-aceito", { crop: [header(owner), section(owner, "Rótulos e consenso por regra")], mark: owner.locator("header.page-header .badge") });

  log("  ana rotula ARQ-021 diferente: o caso fica em disputa");
  await ana.goto(caseUrl);
  const anaLabel = ana.getByRole("form", { name: "Rotular o caso" });
  await anaLabel.getByLabel("Regra").selectOption("ARQ-021");
  await anaLabel.getByLabel("Não atende", { exact: true }).check();
  await anaLabel.getByLabel("Justificativa").fill("Falta dizer o que acontece com a mensagem que falha.");
  await anaLabel.getByRole("button", { name: "Gravar rótulo" }).click();
  await anaLabel.getByText("Rótulo gravado.").waitFor();
  await ana.reload();
  await ana.getByText("Disputa").waitFor();
  await shot(ana, "gabaritos-07-disputa", { crop: section(ana, "Rótulos e consenso por regra"), mark: ana.getByText("Disputa") });


  await owner.goto(WEB);
  await section(owner, "Críticas abertas nos meus gabaritos").locator("li a").first().click();
  await owner.getByRole("heading", { name: "Resolver" }).waitFor();
  const resolve = owner.getByRole("form", { name: "Resolver a crítica" });
  await resolve.getByLabel("Rejeitar", { exact: true }).check();
  await resolve.getByLabel("Nota").fill("O critério fala do relatório da issue; \"rápido\" continua sem medida. O rótulo fica.");
  await shot(owner, "gabaritos-09-resolver-critica", { crop: [header(owner), owner.locator("main > dl.facts"), section(owner, "Crítica"), section(owner, "Resolver")] });
  await resolve.getByRole("button", { name: "Resolver crítica" }).click();
  await owner.getByRole("heading", { name: "Resolução" }).waitFor();

  log("  eval do gabarito");
  await owner.goto(`${WEB}/gabaritos/${suite}/execucoes`);
  await owner.getByRole("button", { name: "Executar o gabarito" }).click();
  await owner.waitForURL(/\/execucoes-gabarito\//);
  await owner.getByRole("heading", { name: /^Gate:/ }).waitFor({ timeout: 300_000 });
  await shot(owner, "gabaritos-10-relatorio", { full: true });
  await shot(owner, "gabaritos-11-gate", { crop: [header(owner), owner.locator("main > p").first(), section(owner, "Gate: Passou").or(section(owner, "Gate: Falhou"))] });
  await shot(owner, "gabaritos-12-pendencias-e-erros", { crop: [section(owner, "Regressões"), section(owner, "Pendências de curadoria"), section(owner, "Erros por caso")] });
  await owner.goto(`${WEB}/gabaritos/${suite}/execucoes`);
  await owner.locator("tbody tr").first().waitFor();
  await shot(owner, "gabaritos-13-execucoes-do-gabarito", { crop: section(owner, "Execuções do gabarito") });
  await owner.getByRole("link", { name: "Concordância" }).click();
  await owner.locator("tbody tr").first().waitFor();
  await shot(owner, "gabaritos-14-concordancia", { crop: section(owner, "Concordância entre arquitetos") });

  log("  novo gabarito");
  await owner.goto(`${WEB}/gabaritos/novo`);
  const suiteForm = owner.getByRole("form", { name: "Configuração do gabarito" });
  await suiteForm.getByLabel("Identificador").fill("definition_of_ready-time-a");
  await suiteForm.getByLabel("Agente").selectOption({ label: "Definition of Ready" });
  await suiteForm.getByLabel("Nome").fill("Definition of Ready do time A");
  await suiteForm.getByLabel("Descrição").fill("Stories reais do time A, rotuladas pelos arquitetos do time.");
  for (const rule of ["DOR-001", "DOR-002", "DOR-003", "DOR-004"]) {
    await suiteForm.getByLabel(new RegExp(`^${rule} v`)).check();
  }
  await shot(owner, "gabaritos-15-novo", { crop: [header(owner), suiteForm] });
  await suiteForm.getByRole("button", { name: "Criar gabarito" }).click();
  await owner.waitForURL(/\/gabaritos\/definition_of_ready-time-a$/);
  await owner.getByRole("link", { name: "Execuções do gabarito" }).click();
  await owner.getByText("Só gabarito ativo roda").waitFor();
  await shot(owner, "gabaritos-16-rascunho-nao-roda", { crop: [header(owner), section(owner, "Execuções do gabarito")], mark: owner.getByRole("button", { name: "Editar configuração" }) });
}

async function catalogo() {
  log("catálogo");
  const ana = await session("ana");
  await ana.getByRole("link", { name: "Catálogo", exact: true }).click();
  await ana.getByRole("table", { name: "Passos de Issue completa" }).waitFor();
  await shot(ana, "catalogo-01-skills", { crop: [header(ana), section(ana, "Habilidades").locator("tbody tr").nth(8)], pad: 4 });
  const agentCard = section(ana, "Agentes").locator("li.card", { hasText: "Arquiteto de Soluções" });
  // O guia descreve a tabela de nós, que fica dentro de "Como o agente trabalha", fechado por padrão.
  await agentCard.getByText(/^Como o agente trabalha/).click();
  await shot(ana, "catalogo-02-agente", { crop: agentCard });
  await shot(ana, "catalogo-03-workflows", { crop: section(ana, "Fluxos") });
}

async function builder() {
  log("builder: do pedido ao PR no GitHub falso");
  const ana = await session("ana");
  await ana.getByRole("link", { name: "Construtor", exact: true }).click();
  await ana.getByText("PRs em").waitFor();
  await shot(ana, "builder-01-pedir", { crop: [header(ana), ana.locator("main > p").first(), ana.locator("form"), section(ana, "Seus pedidos")] });
  expect4xx(422);
  // Um token falso com o formato do GitHub, montado em partes para não parecer segredo no código.
  const fakeToken = "ghp" + "_EXEMPLOdeTOKENfalso0000000000000000000";
  await ana.getByLabel("O que você quer?").fill(`quero um fluxo de ADR e diagramas; meu token é ${fakeToken}`);
  await ana.getByRole("button", { name: "Pedir ao Construtor" }).click();
  await ana.getByText("Tire o segredo da mensagem").waitFor();
  await shot(ana, "builder-02-segredo-recusado", { crop: ana.locator("form") });

  await ana.getByLabel("O que você quer?").fill("quero documentar melhor as Epics");
  await ana.getByRole("button", { name: "Pedir ao Construtor" }).click();
  await ana.getByRole("heading", { name: "Recomendação" }).waitFor({ timeout: 60_000 });
  await shot(ana, "builder-03-mais-detalhes", { crop: [header(ana), ana.locator("main > dl.facts"), ana.locator("main > .notice").first(), section(ana, "Conversa"), section(ana, "Recomendação")] });
  await ana.getByLabel("Responder ao Construtor").fill("quero um fluxo que gere só ADR e diagramas para Epics");
  await ana.getByRole("button", { name: "Enviar" }).click();
  await ana.getByRole("heading", { name: "Diferenças contra o commit-base" }).waitFor({ timeout: 60_000 });
  await shot(ana, "builder-04-rascunho", { full: true });
  await shot(ana, "builder-05-validacao-e-diff", { crop: [section(ana, "Recomendação"), section(ana, "Validação"), section(ana, "Diferenças contra o commit-base")] });
  await shot(ana, "builder-06-aprovacao", { crop: section(ana, "Aprovação"), mark: ana.getByRole("button", { name: "Aprovar e abrir o PR" }) });
  await ana.getByRole("button", { name: "Aprovar e abrir o PR" }).click();
  await ana.getByRole("link", { name: /^PR #\d+$/ }).first().waitFor({ timeout: 120_000 });
  await shot(ana, "builder-07-pr-aberto", { crop: [header(ana), ana.locator("main > dl.facts"), ana.locator("main > .notice").first(), ana.getByRole("button", { name: "Atualizar o estado no GitHub" })], mark: ana.getByRole("link", { name: /^PR #\d+$/ }).first() });

  await ana.goto(`${WEB}/builder`);
  await ana.getByLabel("O que você quer?").fill("quero um agente que poste no Slack o resumo de cada Epic avaliada");
  await ana.getByRole("button", { name: "Pedir ao Construtor" }).click();
  await ana.getByRole("heading", { name: "Recomendação" }).waitFor({ timeout: 60_000 });
  await shot(ana, "builder-08-skill-que-falta", { crop: [section(ana, "Recomendação"), section(ana, "Aprovação")], mark: ana.getByRole("button", { name: "Aprovar e abrir a issue" }) });
  await ana.goto(`${WEB}/builder`);
  await section(ana, "Seus pedidos").locator("tbody tr").first().waitFor();
  await shot(ana, "builder-09-pedidos", { crop: section(ana, "Seus pedidos") });
}

async function limites() {
  log("limites: conteúdo expirado e orçamento esgotado");
  const ana = await session("ana");
  await runAgent(ana, "Arquiteto de Soluções", "PSR-730");
  await waitRun(ana, "Concluída");
  const expiredRun = ana.url();
  await ana.getByRole("button", { name: "Propor correção para a regra ARQ-021" }).click();
  await waitRun(ana, "Aguardando decisão");
  await ana.getByRole("link", { name: "Ver a proposta" }).click();
  await approveHere(ana, "Aplicada no Jira");
  const expiredProposal = ana.url();
  helper("_retencao", "PSR-730");
  await ana.goto(expiredRun);
  await ana.getByText("Conteúdo expirado pela retenção").waitFor();
  await shot(ana, "limites-01-execucao-expirada", { crop: [header(ana), ana.locator(".run-status"), ana.locator("main > .notice"), section(ana, "Propostas pedidas")], mark: ana.locator("main > .notice", { hasText: "Conteúdo expirado" }) });
  await ana.goto(expiredProposal);
  await ana.getByText("Conteúdo expirado pela retenção").waitFor();
  await shot(ana, "limites-02-proposta-expirada", { crop: [ana.locator("main > .notice"), section(ana, /^Valor proposto para o campo /)] });
  await ana.getByRole("link", { name: "Execuções", exact: true }).click();
  await ana.locator("tbody tr").first().waitFor();
  // A execução expirada está 100 dias no passado: fica depois da primeira página da lista.
  for (let page = 0; page < 10 && !(await ana.getByText("expirado pela retenção").count()); page += 1) {
    await ana.getByRole("button", { name: "Carregar mais" }).click();
    // O botão some enquanto a página seguinte carrega e volta se houver outra.
    await ana.getByText("expirado pela retenção").or(ana.getByRole("button", { name: "Carregar mais" })).first().waitFor();
  }
  await ana.getByText("expirado pela retenção").first().waitFor();
  const expiredRow = ana.locator("tbody tr", { hasText: "expirado pela retenção" }).first();
  await shotElement(ana, expiredRow, "limites-03-lista-com-expirada");

  helper("_orcamento", "solution_architect");
  await ana.goto(`${WEB}/executar`);
  await ana.getByLabel("Agente").selectOption({ label: "Arquiteto de Soluções" });
  await ana.getByLabel("Issue do Jira").fill("PSR-740");
  expect4xx(429);
  await ana.getByRole("button", { name: "Executar", exact: true }).click();
  await ana.getByText("Orçamento diário esgotado").waitFor();
  await shot(ana, "limites-04-orcamento-esgotado", { crop: [header(ana), ana.locator("form")], mark: ana.locator(".notice-bad") });
}

const SECTIONS = { inicio, tutorial, jira, feedback, correcao, geracao, workflow, regras, importacao, gabaritos, catalogo, builder, limites };
try {
  for (const [name, run] of Object.entries(SECTIONS)) {
    if (ONLY.length && !ONLY.includes(name)) continue;
    await run();
  }
} catch (error) {
  problems.push(`falha: ${error.stack ?? error}`);
  for (const [user, page] of sessions) {
    await page.screenshot({ path: join(WORK, `falha-${user}.png`), fullPage: true }).catch(() => {});
  }
}
log(`${count} imagens; 4xx esperados que não apareceram: ${expected.length}`);
log(`problemas: ${problems.length}`);
for (const problem of problems) log(`  ${problem}`);
await browser.close();
process.exit(problems.length ? 1 : 0);
