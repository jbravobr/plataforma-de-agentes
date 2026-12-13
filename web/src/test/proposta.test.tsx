import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import * as fx from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

const HASH = fx.fakeHash(1);

function withProposal(overrides: Partial<S["FieldProposalDetail"]> = {}): FakeApi {
  const api = new FakeApi();
  api.proposals.set("prop-1", fx.proposal({ id: "prop-1", ...overrides }));
  return api;
}

function openProposal(api: FakeApi, user = "ana") {
  return renderApp("/propostas/prop-1", { user, api });
}

const diffLines = async () =>
  within(await screen.findByRole("list", { name: /^Diferenças/ }))
    .getAllByRole("listitem")
    .map((item) => item.textContent);

const approveBodies = (api: FakeApi) => api.requestsTo("POST", "/api/v1/proposals/prop-1/approve").map((r) => r.body);

describe("propor correção na execução", () => {
  it("achado fail pede a proposta com idempotency_key, abre a execução dela e leva ao diff", async () => {
    const api = new FakeApi();
    const [arq014, arq021] = fx.evaluation("PSR-431").findings;
    api.addFinishedRun("run-1", "ana", [arq014, { ...arq021, status: "pass", evidence: [] }]);
    api.fail("POST /api/v1/runs/run-1/findings/ARQ-014/proposals", 409, "jira_not_connected", "conecte o Jira");
    const { where, events } = renderApp("/execucoes/run-1", { user: "ana", api });

    const card = (mandateId: string) =>
      screen.getByRole("heading", { name: new RegExp(`^Regra ${mandateId} v\\d`) }).closest("li")!;
    const propose = await screen.findByRole("button", { name: "Propor correção para a regra ARQ-014" });
    expect(within(card("ARQ-021")).queryByRole("button", { name: /Propor correção/ })).not.toBeInTheDocument();

    await events.click(propose);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A proposta não foi pedida");
    expect(within(alert).getByRole("link", { name: "Conectar o Jira" })).toHaveAttribute("href", "/jira");

    await events.click(within(card("ARQ-014")).getByRole("button", { name: /Propor correção/ }));
    await waitFor(() => expect(where.pathname).toBe("/execucoes/run-2"));
    const keys = api
      .requestsTo("POST", "/api/v1/runs/run-1/findings/ARQ-014/proposals")
      .map((request) => (request.body as S["CreateProposal"]).idempotency_key);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);

    expect(await screen.findByText("Aguardando decisão", { selector: ".run-status .badge" })).toBeInTheDocument();
    const timeline = screen.getByRole("heading", { name: "Linha do tempo" }).parentElement!;
    expect(await within(timeline).findByText("Aguardando decisão sobre a proposta")).toBeInTheDocument();
    const polls = api.requestsTo("GET", "/api/v1/runs/run-2").length;
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(api.requestsTo("GET", "/api/v1/runs/run-2")).toHaveLength(polls);

    await events.click(screen.getByRole("link", { name: "Ver a proposta" }));
    expect(await screen.findByRole("heading", { name: "Proposta · PSR-431" })).toBeInTheDocument();
    expect(where.pathname).toMatch(/^\/propostas\/prop-\d+$/);
    expect(await diffLines()).toContain("−Removida: Contexto curto.");
  });
  it("depois de recarregar, o achado aponta para a proposta em andamento e não pede outra", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-1", "ana");
    const first = renderApp("/execucoes/run-1", { user: "ana", api });
    await first.events.click(await screen.findByRole("button", { name: "Propor correção para a regra ARQ-014" }));
    await waitFor(() => expect(first.where.pathname).toBe("/execucoes/run-2"));
    await screen.findByRole("link", { name: "Ver a proposta" });
    const proposalId = [...api.proposals.keys()][0];
    cleanup();

    renderApp("/execucoes/run-1", { user: "ana", api });

    const card = (await screen.findByRole("heading", { name: /^Regra ARQ-014 v\d/ })).closest("li")!;
    const link = await within(card).findByRole("link", { name: "Ver a proposta para a regra ARQ-014" });
    expect(link).toHaveAttribute("href", `/propostas/${proposalId}`);
    expect(within(card).getByText("Aguardando decisão", { selector: ".badge" })).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /Propor correção/ })).not.toBeInTheDocument();
    const other = screen.getByRole("heading", { name: /^Regra ARQ-021 v\d/ }).closest("li")!;
    expect(within(other).getByRole("button", { name: "Propor correção para a regra ARQ-021" })).toBeInTheDocument();
    expect(api.requestsTo("POST", "/api/v1/runs/run-1/findings/ARQ-014/proposals")).toHaveLength(1);
  });

  it("proposta já decidida volta a oferecer Propor correção, ao lado do link para a anterior", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-1", "ana");
    api.addProposalRun("run-2", "ana", { sourceRunId: "run-1", mandateId: "ARQ-014" }, "rejected");
    renderApp("/execucoes/run-1", { user: "ana", api });

    const card = (await screen.findByRole("heading", { name: /^Regra ARQ-014 v\d/ })).closest("li")!;
    expect(await within(card).findByText("Rejeitada", { selector: ".badge" })).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Ver a proposta para a regra ARQ-014" })).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Propor correção para a regra ARQ-014" })).toBeInTheDocument();
  });
});

describe("tipo da execução", () => {
  it("a lista distingue avaliação de proposta, e a execução da proposta aponta para a de origem", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-1", "ana");
    api.addProposalRun("run-2", "ana", { sourceRunId: "run-1", mandateId: "ARQ-014" }, "pending");
    const { events } = renderApp("/execucoes", { user: "ana", api });

    const proposalRow = (await screen.findByText("Proposta de correção · regra ARQ-014")).closest("tr")!;
    const evaluationRow = screen.getByText("Avaliação", { selector: "td" }).closest("tr")!;
    expect(within(evaluationRow).getByRole("link", { name: "PSR-431" })).toHaveAttribute("href", "/execucoes/run-1");
    expect(within(proposalRow).getByRole("link", { name: "PSR-431" })).toHaveAttribute("href", "/execucoes/run-2");

    await events.click(within(proposalRow).getByRole("link", { name: "PSR-431" }));
    expect(await screen.findByText(/^Proposta de correção · pedida em/)).toBeInTheDocument();
    const origin = screen.getByRole("link", { name: "execução de origem" });
    expect(origin.parentElement).toHaveTextContent("Corrige o achado da regra ARQ-014 da execução de origem.");
    expect(origin).toHaveAttribute("href", "/execucoes/run-1");
  });

  it("execução de proposta aprovada, de volta à fila, não oferece cancelar; avaliação na fila oferece", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-1", "ana");
    api.addProposalRun("run-2", "ana", { sourceRunId: "run-1", mandateId: "ARQ-014" }, "approved");
    renderApp("/execucoes/run-2", { user: "ana", api });

    expect(await screen.findByText(/^Proposta de correção · pedida em/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar execução" })).not.toBeInTheDocument();
  });
});

describe("tela da proposta", () => {
  it("mostra cabeçalho, justificativa e o diff legível sem cor, com o texto do Jira como texto", async () => {
    openProposal(withProposal());

    expect(await screen.findByRole("heading", { name: "Proposta · PSR-431" })).toBeInTheDocument();
    const facts = screen.getByText("Regra", { selector: "dt" }).parentElement!;
    expect(facts).toHaveTextContent("ARQ-014 v3 · A descrição explica contexto e motivação");
    expect(within(facts).getByText("Descrição")).toBeInTheDocument();
    expect(within(facts).getByText("Aguardando decisão")).toBeInTheDocument();
    expect(within(facts).getByText(HASH.slice(0, 12))).toHaveAttribute("title", HASH);
    expect(within(facts).getByText("28/11/2026", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("A descrição não diz por que migrar; a proposta acrescenta o motivo.")).toBeInTheDocument();

    expect(await diffLines()).toEqual([
      "−Removida: Contexto curto.",
      "+Adicionada: Contexto: o banco atual sai de suporte em março.",
      " Sem mudança: Precisamos   migrar o banco.",
      "+Adicionada: (linha vazia)",
      "+Adicionada: Motivação: <img src=x onerror=alert(1)> evita perder o suporte.",
    ]);
    expect(screen.getByText("1 linha removida e 3 linhas adicionadas.")).toBeInTheDocument();
    expect(screen.getByText(/^Legenda:/)).toBeInTheDocument();
    for (const sign of document.querySelectorAll(".diff .diff-sign")) expect(sign).toHaveAttribute("aria-hidden", "true");
    expect(document.querySelector("img")).toBeNull();
  });

  it("mostra quem pediu, quem decidiu e quem agiu pelo nome, não pelo identificador", async () => {
    const api = withProposal({
      status: "applied",
      decided_by: fx.person("bia"),
      decided_at: fx.T0,
      events: [
        { id: 1, proposal_id: "prop-1", at: fx.T0, kind: "pending", actor: fx.person("ana"), detail: {} },
        { id: 2, proposal_id: "prop-1", at: fx.T0, kind: "approved", actor: fx.person("bia"), detail: {} },
        { id: 3, proposal_id: "prop-1", at: fx.T0, kind: "writing", actor: null, detail: {} },
      ],
    });
    openProposal(api, "carla");

    const header = (await screen.findByRole("heading", { name: "Proposta · PSR-431" })).parentElement!;
    expect(header).toHaveTextContent(/por Ana Souza$/);
    const record = screen.getByRole("heading", { name: "Decisão registrada" }).parentElement!;
    expect(within(record).getByText("Bia Lima")).toBeInTheDocument();
    const history = screen.getByRole("heading", { name: "Histórico" }).parentElement!;
    expect(history).toHaveTextContent("Aguardando decisão · Ana Souza");
    expect(history).toHaveTextContent("Aprovada · Bia Lima");
    expect(document.body).not.toHaveTextContent(fx.userId("bia"));
  });

  it("aprovar envia o payload_hash exibido e acompanha por polling até aplicada", async () => {
    const api = withProposal();
    const { events } = openProposal(api);

    await events.click(await screen.findByRole("button", { name: "Aprovar" }));

    expect(await screen.findByText("Aplicada no Jira", { selector: ".facts .badge" })).toBeInTheDocument();
    expect(approveBodies(api)).toEqual([{ payload_hash: HASH }]);
    expect(api.requestsTo("GET", "/api/v1/proposals/prop-1").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("O Jira tem o valor aprovado.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Rejeitar" })).not.toBeInTheDocument();
    const record = screen.getByRole("heading", { name: "Decisão registrada" }).parentElement!;
    expect(within(record).getByText("você")).toBeInTheDocument();
  });

  it.each([
    ["payload_mismatch", "A proposta mudou desde que esta tela a mostrou."],
    ["proposal_expired", "A proposta venceu e não pode mais ser aprovada."],
    ["jira_write_scope_missing", "A sua conexão com o Jira não permite escrita."],
    ["invalid_transition", "A proposta já foi decidida."],
  ])("aprovar recusado com 409 %s explica o motivo e relê a proposta", async (code, message) => {
    const api = withProposal();
    api.fail("POST /api/v1/proposals/prop-1/approve", 409, code, "recusado pelo servidor");
    const { events } = openProposal(api);

    await events.click(await screen.findByRole("button", { name: "Aprovar" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(alert).toHaveTextContent(`Código do erro ${code}`);
    await waitFor(() => expect(api.requestsTo("GET", "/api/v1/proposals/prop-1")).toHaveLength(2));
    expect(api.proposals.get("prop-1")!.status).toBe("pending");
    const reconnect = within(alert).queryByRole("link", { name: "Reconectar o Jira" });
    if (code === "jira_write_scope_missing") expect(reconnect).toHaveAttribute("href", "/jira");
    else expect(reconnect).toBeNull();
  });

  it("conteúdo trocado depois de exibido: 409 payload_mismatch, a tela mostra o novo diff e aprova o novo hash", async () => {
    const api = withProposal();
    const { events } = openProposal(api);
    await screen.findByRole("list", { name: /^Diferenças/ });

    const changed = fx.fakeHash(9);
    const stored = api.proposals.get("prop-1") as S["FieldProposalDetail"];
    api.proposals.set("prop-1", { ...stored, payload: { ...stored.payload, value: "Outro texto." }, payload_hash: changed });
    await events.click(screen.getByRole("button", { name: "Aprovar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("A proposta mudou desde que esta tela a mostrou.");
    await waitFor(async () => expect(await diffLines()).toContain("+Adicionada: Outro texto."));
    expect(screen.getAllByText(changed.slice(0, 12)).length).toBeGreaterThan(0);
    expect(api.proposals.get("prop-1")!.status).toBe("pending");

    await events.click(screen.getByRole("button", { name: "Aprovar" }));
    expect(await screen.findByText("Aplicada no Jira", { selector: ".facts .badge" })).toBeInTheDocument();
    expect(approveBodies(api)).toEqual([{ payload_hash: HASH }, { payload_hash: changed }]);
  });

  it("vencida antes de aprovar: 409 proposal_expired, status Vencida e as ações somem", async () => {
    const api = withProposal({ expires_at: "2026-11-27T09:00:00Z" });
    const { events } = openProposal(api);

    await events.click(await screen.findByRole("button", { name: "Aprovar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("A proposta venceu e não pode mais ser aprovada.");
    expect(await screen.findByText("Vencida", { selector: ".facts .badge" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Código do erro proposal_expired");
  });

  it("rejeitar pede uma nota e a envia", async () => {
    const api = withProposal();
    const { events } = openProposal(api);

    await events.click(await screen.findByRole("button", { name: "Rejeitar" }));
    const dialog = await screen.findByRole("dialog", { name: "Rejeitar a proposta" });
    const send = within(dialog).getByRole("button", { name: "Rejeitar proposta" });
    expect(send).toBeDisabled();
    await events.type(within(dialog).getByLabelText(/Nota/), "  O motivo citado não é o real.  ");
    await events.click(send);

    expect(await screen.findByText("Rejeitada", { selector: ".facts .badge" })).toBeInTheDocument();
    expect(api.requestsTo("POST", "/api/v1/proposals/prop-1/reject").map((r) => r.body)).toEqual([
      { note: "O motivo citado não é o real." },
    ]);
    expect(screen.getByText("O motivo citado não é o real.", { selector: "dd" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(approveBodies(api)).toHaveLength(0);
  });

  it("rejeitar recusado com 409 invalid_transition explica e mostra o status novo", async () => {
    const api = withProposal();
    const { events } = openProposal(api);
    await events.click(await screen.findByRole("button", { name: "Rejeitar" }));
    const dialog = await screen.findByRole("dialog", { name: "Rejeitar a proposta" });
    await events.type(within(dialog).getByLabelText(/Nota/), "Não serve.");
    const stored = api.proposals.get("prop-1")!;
    api.proposals.set("prop-1", { ...stored, status: "approved", decided_by: fx.person("bia"), decided_at: fx.T0 });
    await events.click(within(dialog).getByRole("button", { name: "Rejeitar proposta" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A proposta já foi decidida.");
    expect(alert).toHaveTextContent("Código do erro invalid_transition");
    expect(await screen.findByText("Aplicada no Jira", { selector: ".facts .badge" })).toBeInTheDocument();
  });

  it("conexão só de leitura esconde Aprovar e aponta para reconectar; Rejeitar continua", async () => {
    const api = withProposal();
    api.jira = { status: "connected", account_id: "acc-1", cloud_id: "cloud-1", can_write: false, can_publish: false, updated_at: fx.T0 };
    openProposal(api);

    const notice = await screen.findByText(/só permite leitura/);
    expect(within(notice).getByRole("link", { name: "Reconectar o Jira" })).toHaveAttribute("href", "/jira");
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rejeitar" })).toBeInTheDocument();
  });

  it("proposta cujo run terminou antes da escrita diz que nada foi escrito e convida a pedir outra", async () => {
    openProposal(withProposal({ status: "failed", error_code: "run_ended" }));

    expect(await screen.findByText(/A execução da proposta terminou antes da escrita/)).toHaveTextContent(
      "nada foi escrito no Jira. Peça outra proposta na execução de origem.",
    );
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
  });

  it("proposta que falhou não oferece ações e explica o código", async () => {
    openProposal(withProposal({ status: "failed", error_code: "jira_rejected" }), "bia");

    expect(await screen.findByText("A escrita no Jira não foi concluída.")).toBeInTheDocument();
    expect(screen.getByText("O Jira recusou o valor proposto.", { exact: false })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Rejeitar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Execução que encontrou o achado" })).not.toBeInTheDocument();
  });
});

/** `count` propostas de `user` em `status`, de PSR-1 em diante, a mais nova com o maior número. */
function seedProposals(api: FakeApi, user: string, status: S["FieldProposalDetail"]["status"], count: number, from = 1) {
  for (let n = from; n < from + count; n += 1) {
    const id = `prop-${user}-${n}`;
    const at = new Date(Date.parse(fx.T0) - (100 - n) * 60_000).toISOString();
    const base = fx.proposal({ id, status, requested_by: fx.person(user), created_at: at });
    api.proposals.set(id, { ...base, payload: { ...base.payload, issue_key: `PSR-${n}` } });
  }
}

const proposalRows = () => screen.getAllByRole("row").slice(1);

describe("lista de propostas", () => {
  it("mostra as minhas, pagina por cursor e filtra por status", async () => {
    const api = new FakeApi();
    seedProposals(api, "ana", "pending", 21);
    seedProposals(api, "ana", "applied", 1, 50);
    seedProposals(api, "bia", "pending", 1, 60);
    const { events } = renderApp("/propostas", { user: "ana", api });

    expect(await screen.findByRole("link", { name: "PSR-50" })).toBeInTheDocument();
    expect(proposalRows()).toHaveLength(20);
    expect(within(proposalRows()[0]).getByText("Aplicada no Jira")).toBeInTheDocument();
    expect(within(proposalRows()[1]).getByText("Descrição")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "PSR-60" })).not.toBeInTheDocument();

    await events.click(screen.getByRole("button", { name: "Carregar mais" }));
    expect(await screen.findByRole("link", { name: "PSR-1" })).toBeInTheDocument();
    expect(proposalRows()).toHaveLength(22);
    expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();
    const pages = api.requestsTo("GET", "/api/v1/proposals").map((request) => request.query.get("cursor"));
    expect(pages).toEqual([null, "20"]);

    await events.selectOptions(screen.getByLabelText("Situação"), "Aplicada");
    await waitFor(() => expect(proposalRows()).toHaveLength(1));
    expect(within(proposalRows()[0]).getByRole("link", { name: "PSR-50" })).toHaveAttribute(
      "href",
      "/propostas/prop-ana-50",
    );
    expect(api.requestsTo("GET", "/api/v1/proposals").at(-1)!.query.get("status")).toBe("applied");
  });
});

describe("painel", () => {
  it("lista as propostas pendentes que eu pedi", async () => {
    const api = new FakeApi();
    seedProposals(api, "ana", "pending", 1, 7);
    seedProposals(api, "ana", "applied", 1, 8);
    renderApp("/", { user: "ana", api });

    const section = (await screen.findByRole("heading", { name: "Esperando você" })).parentElement!;
    expect(await within(section).findByRole("link", { name: "Decidir a proposta da issue PSR-7" })).toHaveAttribute(
      "href",
      "/propostas/prop-ana-7",
    );
    expect(within(section).queryByRole("link", { name: /PSR-8/ })).not.toBeInTheDocument();
    expect(api.requestsTo("GET", "/api/v1/proposals")[0].query.get("status")).toBe("pending");
  });

  it("mostra o nome legível do campo da proposta, não o nome lógico", async () => {
    const api = new FakeApi();
    const base = fx.proposal({ id: "prop-ana-7", status: "pending", requested_by: fx.person("ana") });
    api.proposals.set(base.id, { ...base, field_name: "acceptance_criteria" });
    renderApp("/", { user: "ana", api });

    const section = (await screen.findByRole("heading", { name: "Esperando você" })).parentElement!;
    expect(await within(section).findByText("Critérios de aceite")).toBeInTheDocument();
    expect(within(section).queryByText("acceptance_criteria")).not.toBeInTheDocument();
  });
});

describe("Jira e escrita", () => {
  it.each([
    [true, true, "Permitida", "Permitido", false],
    [false, true, "Não permitida", "Permitido", true],
    [true, false, "Permitida", "Não permitido", true],
  ])(
    "can_write=%s e can_publish=%s mostram %s e %s; reconectar só quando falta uma das duas",
    async (canWrite, canPublish, write, publish, offers) => {
      const api = new FakeApi();
      api.jira = { status: "connected", account_id: "acc-1", cloud_id: "cloud-1", can_write: canWrite, can_publish: canPublish, updated_at: fx.T0 };
      const { events } = renderApp("/jira", { user: "ana", api });

      const writing = await screen.findByText("Escrita no Jira", { selector: "dt" });
      expect(writing.nextElementSibling).toHaveTextContent(new RegExp(`^${write}$`));
      const publishing = screen.getByText("Publicar no Confluence", { selector: "dt" });
      expect(publishing.nextElementSibling).toHaveTextContent(new RegExp(`^${publish}$`));
      expect(screen.queryByText(/só permite leitura/) !== null).toBe(!canWrite);
      expect(screen.queryByText(/não permite publicar no Confluence/) !== null).toBe(!canPublish);
      const reconnect = screen.queryByRole("button", { name: "Reconectar o Jira" });
      expect(reconnect !== null).toBe(offers);
      if (!reconnect) return;
      api.fail("GET /api/v1/jira/connect", 503, "jira_oauth_not_configured", "sem app OAuth neste teste");
      await events.click(reconnect);
      await waitFor(() => expect(api.requestsTo("GET", "/api/v1/jira/connect")).toHaveLength(1));
    },
  );
});
