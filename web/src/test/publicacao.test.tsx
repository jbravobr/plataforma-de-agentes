import { cleanup, screen, waitFor, within } from "@testing-library/react";
import mermaid from "mermaid";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

const HASH = fx.fakeHash(3);

/** O jsdom não mede texto, então o Mermaid não desenha aqui: o render vira um SVG que repete o
 * texto do diagrama sem escapar nada, o pior renderizador possível. O parse é o de verdade. */
function fakeRender() {
  return vi.spyOn(mermaid, "render").mockImplementation(async (id: string, text: string) => ({
    svg: `<svg id="${id}" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 90"><text>${text}</text></svg>`,
    diagramType: "fake",
  }));
}

let render: ReturnType<typeof fakeRender>;
beforeEach(() => {
  render = fakeRender();
});

function withPage(overrides: Partial<S["PageProposalDetail"]> = {}): FakeApi {
  const api = new FakeApi();
  api.agents.push(...fx.generators.map((agent) => ({ ...agent })));
  api.proposals.set("prop-1", fx.pageProposal({ id: "prop-1", ...overrides }));
  return api;
}

const open = (api: FakeApi, user = "ana") => renderApp("/propostas/prop-1", { user, api });
const fact = (term: string) => screen.getByText(term, { selector: "dt" }).nextElementSibling!;
const section = (name: string) => screen.getByRole("heading", { level: 2, name }).closest("section")!;
const figure = (title: string) => screen.getByRole("heading", { level: 3, name: title }).closest("article")!;
const decode = (href: string) => decodeURIComponent(href.slice(href.indexOf(",") + 1));

describe("proposta de publicação no Confluence", () => {
  it("o cabeçalho diz a issue, o agente, a página, o espaço, se ela é nova, as páginas lidas, o status, o prazo e o hash", async () => {
    open(withPage());

    expect(await screen.findByRole("heading", { name: "Proposta · PSR-2" })).toBeInTheDocument();
    expect(screen.getByText(/^Publicação no Confluence · Pedida em/)).toBeInTheDocument();
    expect(fact("Issue")).toHaveTextContent("PSR-2");
    await waitFor(() => expect(fact("Agente")).toHaveTextContent("Diagramas de arquitetura"));
    expect(fact("Título da página")).toHaveTextContent(fx.PAGE_TITLE);
    expect(fact("Espaço")).toHaveTextContent("ARQ · sob a página 426096");
    expect(fact("Página")).toHaveTextContent("Nova: a publicação cria a página.");
    expect(within(fact("Páginas lidas") as HTMLElement).getByRole("link", { name: "Visão de pedidos" })).toHaveAttribute(
      "href",
      "https://org.atlassian.net/wiki/spaces/ARQ/pages/1001",
    );
    expect(within(fact("Situação") as HTMLElement).getByText("Aguardando decisão")).toBeInTheDocument();
    expect(fact("Vence em")).toHaveTextContent("28/11/2026");
    expect(within(fact("Código do conteúdo") as HTMLElement).getByText(HASH.slice(0, 12))).toHaveAttribute("title", HASH);
    expect(screen.getByText(/Nada foi publicado. Revise a página/)).toBeInTheDocument();
    expect(section("Conteúdo novo da página")).toHaveTextContent("C4 nível 1 (contexto): Sistema de pedidos");
    expect(screen.queryByRole("heading", { name: "O que muda na página" })).not.toBeInTheDocument();
  });

  it("os achados ficam acima dos botões, o fail primeiro e em destaque, e a aprovação vai com o hash exibido", async () => {
    const api = withPage();
    const { events } = open(api);

    const findings = await screen.findByRole("heading", { level: 2, name: "O que as regras acharam" });
    const approve = screen.getByRole("button", { name: "Aprovar" });
    expect(findings.compareDocumentPosition(approve) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const cards = within(section("O que as regras acharam")).getAllByRole("listitem");
    expect(cards.map((card) => card.querySelector("h3")!.textContent)).toEqual([
      "Regra DIA-004 v1 · Infraestrutura on-premises diz o ambiente",
      "Regra DIA-001 v1 · C4 nível 1 mostra quem usa o sistema",
    ]);
    expect(cards[0]).toHaveClass("finding-fail");
    expect(cards[0]).toHaveTextContent("Não atende");
    expect(cards[0]).toHaveTextContent("Infraestrutura on-premises: ausente ou vazio no artefato.");
    expect(within(section("O que as regras acharam")).getByRole("note")).toHaveTextContent(
      "1 regra não atendidaA publicação não é bloqueada.",
    );
    expect(approve).toBeEnabled();

    await events.click(approve);

    expect(api.requestsTo("POST", "/api/v1/proposals/prop-1/approve").map((request) => request.body)).toEqual([
      { payload_hash: HASH },
    ]);
    expect(await screen.findByText("Publicada no Confluence", { selector: ".facts .badge" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver a página publicada" })).toHaveAttribute("href", api.pageUrl);
    expect(screen.getByText("A página está no Confluence e a issue tem um comentário com o link.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
  });

  it("com a página já no Confluence, mostra o diff linha a linha e o link da página atual", async () => {
    open(
      withPage({
        payload: { ...fx.pageProposal({ id: "x" }).payload, base_version: 3 },
        base_text: "Diagramas gerados a partir da issue PSR-2.\nC4 nível 1 (contexto): Sistema antigo",
        page_url: "https://org.atlassian.net/wiki/spaces/ARQ/pages/655361",
      }),
    );

    const diff = await screen.findByRole("list", { name: /^Diferenças/ });
    expect(within(diff).getAllByRole("listitem").map((line) => line.textContent)).toEqual([
      " Sem mudança: Diagramas gerados a partir da issue PSR-2.",
      "−Removida: C4 nível 1 (contexto): Sistema antigo",
      "+Adicionada: C4 nível 1 (contexto): Sistema de pedidos",
    ]);
    expect(fact("Página")).toHaveTextContent("Existente, na versão 3.");
    expect(screen.getByRole("link", { name: "Abrir a página atual" })).toHaveAttribute(
      "href",
      "https://org.atlassian.net/wiki/spaces/ARQ/pages/655361",
    );
  });

  it("cada .mmd vira imagem com o código ao lado e os anexos para baixar", async () => {
    const { events } = open(withPage());

    const c4 = await screen.findByRole("heading", { level: 3, name: "C4 nível 1 (contexto)" });
    const card = c4.closest("article")!;
    const image = await within(card).findByRole("img", { name: "Diagrama: C4 nível 1 (contexto)" });
    expect(image.getAttribute("src")).toMatch(/^data:image\/svg\+xml;charset=utf-8,/);
    expect(image).toHaveStyle({ maxWidth: "320px" });
    await events.click(within(card).getByRole("button", { name: "Ver em tamanho real" }));
    expect(image).toHaveStyle({ width: "320px", maxWidth: "none" });
    expect(within(card).getByRole("button", { name: "Ajustar à largura" })).toBeInTheDocument();
    expect(within(card).getByText("Código Mermaid").closest("figure")!.querySelector("code")!.textContent).toBe(
      fx.C4_CONTEXT_MMD,
    );
    const links = within(card).getAllByRole("link");
    expect(links.map((link) => link.getAttribute("download"))).toEqual([
      "PSR-2-c4_context.mmd",
      "PSR-2-c4_context.drawio",
      "PSR-2-c4_context.svg",
    ]);
    const drawio = within(card).getByRole("link", { name: "PSR-2-c4_context.drawio" });
    expect(drawio.getAttribute("href")).toMatch(/^data:application\/vnd\.jgraph\.mxfile;charset=utf-8,/);
    expect(decode(drawio.getAttribute("href")!)).toBe("<mxfile><diagram/></mxfile>");

    const sequence = figure("Diagrama de sequência");
    expect(await within(sequence).findByRole("img", { name: "Diagrama: Diagrama de sequência" })).toBeInTheDocument();
    expect(within(sequence).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "PSR-2-sequence.mmd",
      "PSR-2-sequence.drawio",
    ]);
    expect(render).toHaveBeenCalledTimes(2);
  });

  it("lista os anexos antigos que ficam na página, e some quando não há nenhum", async () => {
    const proposal = fx.pageProposal({ id: "prop-1" });
    const orphans = ["PSR-950-c4_context.mmd", "PSR-950-c4_context.drawio", "PSR-950-c4_context.svg"];
    open(withPage({ payload: { ...proposal.payload, orphan_attachments: orphans } }));

    const heading = await screen.findByRole("heading", { level: 2, name: "Anexos antigos que ficam na página" });
    const orphanSection = heading.closest("section")!;
    expect(orphanSection).toHaveTextContent("a plataforma não apaga anexos");
    expect(within(orphanSection).getAllByRole("listitem").map((item) => item.textContent)).toEqual(orphans);
    cleanup();

    open(withPage({ payload: { ...proposal.payload, orphan_attachments: [] } }));
    await screen.findByRole("heading", { level: 2, name: "Diagramas e anexos" });
    expect(screen.queryByRole("heading", { name: "Anexos antigos que ficam na página" })).not.toBeInTheDocument();
  });

  it("uma diretiva no texto do diagrama não troca o tema, o CSS nem as fontes da tela", async () => {
    const initialize = vi.spyOn(mermaid, "initialize");
    open(withPage());

    await screen.findByRole("img", { name: "Diagrama: C4 nível 1 (contexto)" });
    expect(initialize).toHaveBeenCalledWith(
      expect.objectContaining({
        secure: expect.arrayContaining(["secure", "securityLevel", "themeCSS", "themeVariables", "fontFamily", "altFontFamily"]),
      }),
    );
  });

  it("mostra a página proposta formatada, com o texto puro recolhido", async () => {
    open(withPage());

    const page = await screen.findByRole("article", { name: "Prévia da página proposta" });
    expect(within(page).getByRole("heading", { name: "C4 nível 1 (contexto)", level: 2 })).toBeInTheDocument();
    expect(within(page).getByText("Sistema de pedidos")).toBeInTheDocument();
    expect(screen.getByText("Ver como texto puro")).toBeInTheDocument();
  });

  it("o texto do diagrama não executa script: Mermaid em strict e o desenho entra como imagem", async () => {
    const initialize = vi.spyOn(mermaid, "initialize");
    const hostile = [
      "flowchart TD",
      '  A["<script>window.__pwned=2</script>"] --> B["<img src=x onerror=window.__pwned=1>"]',
      "  click A call alert()",
    ].join("\n");
    const proposal = fx.pageProposal({ id: "prop-1" });
    open(
      withPage({
        attachments: [{ name: "PSR-2-workflow.mmd", media_type: "text/plain", content: hostile }],
        payload: { ...proposal.payload, attachments: proposal.payload.attachments.slice(0, 1) },
      }),
    );

    const image = await screen.findByRole("img", { name: "Diagrama: Fluxo numerado" });
    expect(initialize).toHaveBeenCalledWith(expect.objectContaining({ securityLevel: "strict" }));
    expect(decode(image.getAttribute("src")!)).toContain("<script>");
    expect(document.querySelectorAll("script, iframe, object, embed")).toHaveLength(0);
    expect(document.querySelectorAll("[onerror]")).toHaveLength(0);
    expect(figure("Fluxo numerado").querySelector("svg")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
    expect(within(figure("Fluxo numerado")).getByText(/onerror=window.__pwned=1/, { selector: "code" })).toBeInTheDocument();
  });

  it("Mermaid inválido: a figura diz que não deu para desenhar, com a mensagem, e o código continua", async () => {
    const proposal = fx.pageProposal({ id: "prop-1" });
    const [, ...others] = proposal.attachments;
    open(
      withPage({
        attachments: [{ name: "PSR-2-c4_context.mmd", media_type: "text/plain", content: "flowchart TD\n  A-->" }, ...others],
      }),
    );

    const c4 = await screen.findByRole("heading", { level: 3, name: "C4 nível 1 (contexto)" });
    const alert = await within(c4.closest("article")!).findByRole("alert");
    expect(alert).toHaveTextContent("Não foi possível desenhar o diagrama");
    expect(alert).toHaveTextContent(/Parse error on line \d+/);
    expect(within(c4.closest("article")!).queryByRole("img")).not.toBeInTheDocument();
    expect(within(c4.closest("article")!).getByText(/A-->/, { selector: "code" })).toBeInTheDocument();
    expect(within(c4.closest("article")!).getByRole("link", { name: "PSR-2-c4_context.drawio" })).toBeInTheDocument();
    expect(await within(figure("Diagrama de sequência")).findByRole("img")).toBeInTheDocument();
    expect(render).toHaveBeenCalledTimes(1);
  });

  it("conexão sem permissão de publicar: esconde Aprovar e manda reconectar", async () => {
    const api = withPage();
    api.jira = { status: "connected", account_id: "acc-1", cloud_id: "cloud-1", can_write: true, can_publish: false, updated_at: fx.T0 };
    open(api);

    const decision = (await screen.findByRole("heading", { name: "Decisão" })).closest("section")!;
    await waitFor(() => expect(within(decision).getByRole("note")).toHaveTextContent("não permite publicar no Confluence"));
    expect(within(decision).queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(within(decision).getByRole("link", { name: "Reconectar o Jira" })).toHaveAttribute("href", "/jira");
    expect(within(decision).getByRole("button", { name: "Rejeitar" })).toBeEnabled();
  });

  it("409 confluence_scope_missing ao aprovar: explica e oferece reconectar", async () => {
    const api = withPage();
    api.fail("POST /api/v1/proposals/prop-1/approve", 409, "confluence_scope_missing", "reconecte para publicar");
    const { events } = open(api);

    await events.click(await screen.findByRole("button", { name: "Aprovar" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A sua conexão com a Atlassian não permite publicar no Confluence.");
    expect(within(alert).getByRole("link", { name: "Reconectar o Jira" })).toHaveAttribute("href", "/jira");
    expect(api.proposals.get("prop-1")!.status).toBe("pending");
  });

  it.each([
    ["stale", null, "Desatualizada", "A página mudou no Confluence depois da proposta, então nada foi publicado"],
    ["failed", "confluence_forbidden", "Falhou", "O Confluence não deixa quem aprovou publicar neste espaço."],
    ["failed", "confluence_rejected", "Falhou", "O Confluence recusou a página proposta."],
    ["failed", "write_unconfirmed", "Falhou", "Não deu para confirmar a publicação. Confira a página no Confluence"],
  ] as const)("%s %s: a tela diz o que aconteceu com a página", async (status, code, badge, message) => {
    open(withPage({ status, error_code: code }));

    expect(await screen.findByText(badge, { selector: ".facts .badge" })).toBeInTheDocument();
    expect(screen.getByText(new RegExp(message.replace(/[.()]/g, "\\$&")))).toBeInTheDocument();
    if (code) expect(screen.getByText(code, { selector: "code" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ver a página publicada" })).not.toBeInTheDocument();
  });
});
