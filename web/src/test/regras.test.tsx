import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { FakeApi } from "./fakeApi";
import { generators, OWNER, T0 } from "./fixtures";
import { renderApp } from "./render";

type S = components["schemas"];

/** Os dois prompts fictícios que o backend usa nos testes do importador. */
const ROVO_YAML = readFileSync(resolve(__dirname, "../../../tests/fixtures/rovo/prompts.yaml"), "utf8");
const OBSERVABILITY = "https://exemplo.atlassian.net/wiki/spaces/ARQ/pages/1001/Observabilidade";

/** ROVO-1 importado por ana para o solution_architect; `changes` estrutura, muda status, owners
 * ou autor da edição. */
function rovo(changes: Partial<S["MandateRecord"]> = {}, body: Partial<S["MandateRecord"]["body"]> = {}): S["MandateRecord"] {
  return {
    id: "ROVO-1",
    version: 1,
    status: "draft",
    body: {
      title: "Observabilidade em serviços novos",
      text: "Verifique se a Story de um serviço novo diz como ele será observado.",
      source: OBSERVABILITY,
      agents: ["solution_architect"],
      example: false,
      ...body,
    },
    owners: ["ana"],
    created_by: "ana",
    edited_by: "ana",
    provenance: {
      kind: "rovo",
      confluence_url: OBSERVABILITY,
      page_title: "Observabilidade em serviços novos",
      prompt: "Verifique se a Story de um serviço novo diz como ele será observado.",
      captured_at: "2026-11-20T10:00:00Z",
      imported_by: "ana",
      imported_at: T0,
    },
    created_at: T0,
    updated_at: T0,
    ...changes,
  };
}

const STRUCTURED: Partial<S["MandateRecord"]["body"]> = {
  severity: "mandatory",
  scope: { projects: ["PSR"], issue_types: ["Story"] },
  fields: ["description"],
  valid_from: "2026-01-01",
  owner: "arquitetura",
};

/** API falsa com as versões dadas e os eventos que as levaram ao status de cada uma. */
function apiWith(...records: S["MandateRecord"][]): FakeApi {
  const api = new FakeApi();
  api.mandateVersions.push(...records);
  for (const record of records) {
    const kinds: S["MandateEvent"]["kind"][] = record.status === "draft" ? ["draft"] : ["draft", record.status];
    for (const kind of kinds) {
      const id = api.mandateEvents.length + 1;
      api.mandateEvents.push({ id, mandate_id: record.id, version: record.version, at: T0, kind, actor: "ana", note: null });
    }
  }
  return api;
}

const versionHeading = () => screen.findByRole("heading", { level: 2, name: /^Versão v\d+ · / });

describe("importar prompts Rovo", () => {
  it("cola o YAML, cria os rascunhos e, importado de novo, ignora os dois", async () => {
    const { api, events } = renderApp("/regras", { user: "ana" });

    await events.click(await screen.findByRole("link", { name: "Importar prompts Rovo" }));
    await events.selectOptions(await screen.findByLabelText("Agente"), "Arquiteto de Soluções");
    await events.click(screen.getByLabelText("YAML dos prompts"));
    await events.paste(ROVO_YAML);
    expect(screen.getByRole("status")).toHaveTextContent(
      "2 prompts lidos: Observabilidade em serviços novos; Retenção de dados pessoais.",
    );
    await events.click(screen.getByRole("button", { name: "Importar" }));

    const result = (await screen.findByRole("heading", { name: "Resultado da importação" })).parentElement!;
    expect(within(result).getByRole("status")).toHaveTextContent("2 criados e 0 ignorados");
    expect(within(result).getByRole("row", { name: /ROVO-1/ })).toHaveTextContent("v1Criado como rascunho");
    expect(within(result).getByRole("row", { name: /ROVO-2/ })).toHaveTextContent("v1Criado como rascunho");
    const [sent] = api.requestsTo("POST", "/api/v1/mandates/import");
    expect(sent.body).toEqual([
      expect.objectContaining({ confluence_url: OBSERVABILITY, captured_at: "2026-11-20T10:00:00Z" }),
      expect.objectContaining({ page_title: "Retenção de dados pessoais" }),
    ]);
    expect((sent.body as S["RovoPrompt"][])[0].prompt).toMatch(/^Verifique se a Story de um serviço novo .* nenhum dos três\.$/);

    await events.click(screen.getByRole("button", { name: "Importar" }));
    await waitFor(() => expect(within(result).getByRole("status")).toHaveTextContent("0 criados e 2 ignorados"));
    expect(within(result).getByRole("row", { name: /ROVO-1/ })).toHaveTextContent("Já importado, nada mudou");
    expect(api.mandateVersions.filter((record) => record.id.startsWith("ROVO-"))).toHaveLength(2);

    await events.click(within(result).getByRole("link", { name: "ROVO-1" }));
    expect(await versionHeading()).toHaveTextContent("Versão v1 · Rascunho");
    await events.click(screen.getByRole("link", { name: "Origem" }));
    const origin = await screen.findByRole("heading", { name: "v1 · Importada de um prompt Rovo" });
    const card = within(origin.closest("article")!);
    expect(card.getByRole("link", { name: "Observabilidade em serviços novos" })).toHaveAttribute("href", OBSERVABILITY);
    expect(card.getByText(/^Verifique se a Story de um serviço novo/)).toBeInTheDocument();
  });

  it("lê o arquivo enviado e recusa YAML fora do formato antes de chamar a API", async () => {
    const { api, events } = renderApp("/regras/importar", { user: "ana" });

    const file = new File([ROVO_YAML], "prompts.yaml", { type: "text/yaml" });
    await events.upload(await screen.findByLabelText("Ou envie o arquivo .yaml"), file);
    expect(await screen.findByRole("status")).toHaveTextContent("2 prompts lidos");
    expect(screen.getByLabelText("YAML dos prompts")).toHaveValue(ROVO_YAML);

    fireEvent.change(screen.getByLabelText("YAML dos prompts"), {
      target: { value: "- confluence_url: https://x\n  page_title: Sem prompt\n  captured_at: 2026-11-20T10:00:00Z\n" },
    });
    expect(screen.getByRole("alert")).toHaveTextContent("O prompt 1 não tem prompt como texto.");
    expect(screen.getByRole("button", { name: "Importar" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("YAML dos prompts"), { target: { value: "a: [" } });
    expect(screen.getByRole("alert")).toHaveTextContent("O YAML não pôde ser lido");
    expect(api.requestsTo("POST", "/api/v1/mandates/import")).toHaveLength(0);
  });
});

describe("estruturar e enviar o rascunho", () => {
  it("enviar incompleto é recusado; ana estrutura, põe bia como owner e envia para revisão", async () => {
    const api = apiWith(rovo());
    const { events } = renderApp("/regras/ROVO-1", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Enviar para revisão" }));
    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent("Falta conteúdo para enviar à revisão.");
    expect(refused).toHaveTextContent("ROVO-1 v1 incompleto: severity, scope, fields, valid_from, owner");
    expect(refused).toHaveTextContent("incomplete_mandate");

    await events.click(screen.getByRole("button", { name: "Editar rascunho" }));
    const form = within(screen.getByRole("form", { name: "Rascunho v1" }));
    await events.selectOptions(form.getByLabelText("Severidade"), "Obrigatória");
    await events.type(form.getByLabelText("Projetos"), "PSR");
    await events.type(form.getByLabelText("Tipos de issue"), "Story");
    await events.click(await form.findByLabelText("Descrição (description) · todos os projetos"));
    expect(form.getByLabelText("Critérios de aceite (acceptance_criteria) · só PSR")).not.toBeChecked();
    fireEvent.change(form.getByLabelText("Válida desde"), { target: { value: "2026-01-01" } });
    await events.type(form.getByLabelText("Área responsável"), "arquitetura");
    const owners = form.getByLabelText("Responsáveis");
    await events.clear(owners);
    await events.type(owners, "ana, bia");
    await events.click(form.getByRole("button", { name: "Salvar rascunho" }));

    await waitFor(() => expect(screen.queryByRole("form", { name: "Rascunho v1" })).not.toBeInTheDocument());
    const [patch] = api.requestsTo("PATCH", "/api/v1/mandates/ROVO-1/versions/1");
    expect(patch.body).toEqual({
      title: "Observabilidade em serviços novos",
      text: "Verifique se a Story de um serviço novo diz como ele será observado.",
      source: OBSERVABILITY,
      agents: ["solution_architect"],
      valid_to: null,
      ...STRUCTURED,
      owners: ["ana", "bia"],
    });

    await events.click(screen.getByRole("button", { name: "Enviar para revisão" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v1 · Em revisão"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("Responsáveis").nextElementSibling).toHaveTextContent("ana, bia");
  });

  it("quem não é owner nem criou a versão não vê editar nem descartar, e lê quem pode", async () => {
    const api = apiWith(rovo({ owners: ["ana", "bia"] }));
    renderApp("/regras/ROVO-1", { user: "caio", api });

    expect(await screen.findByText(/editam e descartam este rascunho/)).toHaveTextContent(
      "Só os responsáveis (ana, bia) e quem criou a versão (ana) editam e descartam este rascunho.",
    );
    expect(screen.queryByRole("button", { name: "Editar rascunho" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Descartar rascunho" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enviar para revisão" })).toBeInTheDocument();
  });

  it("quem criou a versão sem ser owner edita o rascunho sem mandar owners", async () => {
    const api = apiWith(rovo({ owners: ["ana"], created_by: "caio" }));
    const { events } = renderApp("/regras/ROVO-1", { user: "caio", api });

    await events.click(await screen.findByRole("button", { name: "Editar rascunho" }));
    const form = within(screen.getByRole("form", { name: "Rascunho v1" }));
    expect(form.getByLabelText("Responsáveis")).toHaveAttribute("readonly");
    await events.type(form.getByLabelText("Título"), " (revisado)");
    await events.click(form.getByRole("button", { name: "Salvar rascunho" }));

    await waitFor(() => expect(api.requestsTo("PATCH", "/api/v1/mandates/ROVO-1/versions/1")).toHaveLength(1));
    expect(api.requestsTo("PATCH", "/api/v1/mandates/ROVO-1/versions/1")[0].body).not.toHaveProperty("owners");
    expect(await screen.findByRole("heading", { level: 3, name: "Observabilidade em serviços novos (revisado)" })).toBeInTheDocument();
  });

  it("salvar o rascunho entra no histórico como Rascunho editado, com quem editou", async () => {
    const api = apiWith(rovo({ owners: ["ana", "bia"] }));
    const { events } = renderApp("/regras/ROVO-1", { user: "bia", api });

    await events.click(await screen.findByRole("button", { name: "Editar rascunho" }));
    const form = within(screen.getByRole("form", { name: "Rascunho v1" }));
    await events.type(form.getByLabelText("Título"), " (revisado)");
    await events.click(form.getByRole("button", { name: "Salvar rascunho" }));
    await waitFor(() => expect(screen.queryByRole("form", { name: "Rascunho v1" })).not.toBeInTheDocument());

    await events.click(screen.getByRole("link", { name: "Histórico" }));
    const history = (await screen.findByRole("heading", { name: "Histórico", level: 2 })).closest("section")!;
    const lines = within(history).getAllByRole("listitem").map((item) => item.textContent);
    expect(lines.at(-1)).toMatch(/v1 · Rascunho editado por bia$/);
  });
});

describe("aprovar a regra", () => {
  it("ana, que criou a versão, recebe a recusa; bia, owner, aprova a versão que viu e a regra entra em vigor", async () => {
    const api = apiWith(rovo({ status: "review", owners: ["ana", "bia"] }, STRUCTURED));
    const { events } = renderApp("/regras/ROVO-1", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Aprovar" }));
    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent("Você criou ou editou esta versão. Outro responsável pela regra precisa aprovar.");
    expect(refused).toHaveTextContent("same_editor_cannot_approve");
    expect(await versionHeading()).toHaveTextContent("Em revisão");

    cleanup();
    const second = renderApp("/regras/ROVO-1", { user: "bia", api });
    await second.events.click(await screen.findByRole("button", { name: "Aprovar" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v1 · Aprovada"));
    expect(await screen.findByText(/em vigor: v1/)).toBeInTheDocument();
    expect(screen.getByText("Aprovada por").nextElementSibling).toHaveTextContent("bia");
    const approvals = api.requestsTo("POST", "/api/v1/mandates/ROVO-1/versions/1/approve");
    expect(approvals.at(-1)!.body).toEqual({ note: null, updated_at: T0 });

    await second.events.click(screen.getByRole("link", { name: "Histórico" }));
    const history = (await screen.findByRole("heading", { name: "Histórico", level: 2 })).closest("section")!;
    expect(history).toHaveTextContent("v1 · Aprovada por bia");
  });

  it("pedir mudança, só com o teclado, exige uma nota, volta para rascunho e mostra a nota", async () => {
    const api = apiWith(rovo({ status: "review", owners: ["ana", "bia"] }, STRUCTURED));
    const { events } = renderApp("/regras/ROVO-1", { user: "bia", api });

    (await screen.findByRole("button", { name: "Pedir mudança" })).focus();
    await events.keyboard("{Enter}");
    const dialog = within(screen.getByRole("dialog", { name: "Pedir mudança" }));
    const confirm = dialog.getByRole("button", { name: "Pedir mudança" });
    expect(confirm).toBeDisabled();
    dialog.getByLabelText("Nota").focus();
    await events.keyboard("Cite também os alertas.");
    await events.tab();
    expect(confirm).toHaveFocus();
    await events.keyboard("{Enter}");

    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v1 · Rascunho"));
    expect(screen.getByRole("note")).toHaveTextContent("Nota da revisão: Cite também os alertas.");
    const [sent] = api.requestsTo("POST", "/api/v1/mandates/ROVO-1/versions/1/request-changes");
    expect(sent.body).toEqual({ note: "Cite também os alertas.", updated_at: T0 });
    await events.click(screen.getByRole("link", { name: "Histórico" }));
    expect(await screen.findByText("Mudança pedida, voltou para rascunho")).toBeInTheDocument();
  });

  it("quem não é owner não vê aprovar nem pedir mudança, e lê quem pode", async () => {
    const api = apiWith(rovo({ status: "review", owners: ["ana", "bia"] }, STRUCTURED));
    renderApp("/regras/ROVO-1", { user: "caio", api });

    expect(await screen.findByText(/aprovam, pedem mudança ou aposentam esta regra/)).toHaveTextContent(
      "Só os responsáveis (ana, bia) aprovam",
    );
    expect(screen.queryByRole("button", { name: "Aprovar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pedir mudança" })).not.toBeInTheDocument();
  });

  type Race = {
    code: string;
    title: string;
    user: string;
    path: string;
    seed: S["MandateRecord"][];
    /** O que outra pessoa muda depois que a tela abriu. */
    meanwhile: (api: FakeApi) => void;
    button: string;
    after: string;
  };
  const races: Race[] = [
    {
      code: "not_owner",
      title: "Só os responsáveis pela regra aprovam, pedem mudança, aposentam ou trocam os responsáveis.",
      user: "bia",
      path: "/regras/ROVO-1",
      seed: [rovo({ status: "review", owners: ["ana", "bia"] }, STRUCTURED)],
      meanwhile: (api) => {
        api.mandateVersions = api.mandateVersions.map((r) => (r.id === "ROVO-1" ? { ...r, owners: ["ana", "caio"] } : r));
      },
      button: "Aprovar",
      after: "Versão v1 · Em revisão",
    },
    {
      code: "invalid_transition",
      title: "A versão mudou de situação desde que esta tela a mostrou. Veja a situação atualizada.",
      user: "bia",
      path: "/regras/ROVO-1",
      seed: [rovo({ status: "review", owners: ["ana", "bia", "caio"] }, STRUCTURED)],
      meanwhile: (api) => {
        api.mandateVersions = api.mandateVersions.map((r) =>
          r.id === "ROVO-1" ? { ...r, status: "approved", approved_by: "caio", approved_at: T0 } : r,
        );
      },
      button: "Aprovar",
      after: "Versão v1 · Aprovada",
    },
    {
      code: "mandate_changed",
      title: "A versão mudou desde que esta tela a mostrou. Leia o texto atualizado antes de aprovar.",
      user: "bia",
      path: "/regras/ROVO-1",
      seed: [rovo({ status: "review", owners: ["ana", "bia"] }, STRUCTURED)],
      meanwhile: (api) => {
        api.mandateVersions = api.mandateVersions.map((r) =>
          r.id === "ROVO-1"
            ? { ...r, body: { ...r.body, text: "Texto trocado depois da tela." }, updated_at: "2026-11-28T09:00:00Z" }
            : r,
        );
      },
      button: "Aprovar",
      after: "Versão v1 · Em revisão",
    },
    {
      code: "open_draft_exists",
      title: "Esta regra já tem uma versão aberta, em rascunho ou em revisão. Termine ou descarte essa versão antes.",
      user: "caio",
      path: "/regras/ARQ-014",
      seed: [],
      meanwhile: (api) => {
        const approved = api.mandateVersions.find((r) => r.id === "ARQ-014")!;
        api.mandateVersions.push({ ...approved, version: 4, status: "draft", created_by: "dani", edited_by: "dani" });
      },
      button: "Criar nova versão",
      after: "Versão v4 · Rascunho",
    },
    {
      code: "unknown_field",
      title: "Um campo lógico da regra não é lido por um dos agentes marcados",
      user: "ana",
      path: "/regras/ROVO-1",
      seed: [rovo({}, { ...STRUCTURED, scope: { projects: ["OPS"], issue_types: null }, fields: ["acceptance_criteria"] })],
      meanwhile: () => {},
      button: "Enviar para revisão",
      after: "Versão v1 · Rascunho",
    },
  ];

  it.each(races)("409 $code explica a recusa e a tela relê a regra", async (race) => {
    const api = apiWith(...race.seed);
    const { events } = renderApp(race.path, { user: race.user, api });
    const button = await screen.findByRole("button", { name: race.button });
    race.meanwhile(api);

    await events.click(button);

    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent(race.title);
    expect(refused).toHaveTextContent(`Código do erro ${race.code}`);
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent(race.after));
  });
});

describe("nova versão e diff", () => {
  it("caio cria a v4 de ARQ-014, o owner aprova, a v3 fica aposentada e o diff mostra o texto", async () => {
    const first = renderApp("/regras/ARQ-014", { user: "caio" });
    const api = first.api;

    await first.events.click(await screen.findByRole("button", { name: "Criar nova versão" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v4 · Rascunho"));
    expect(screen.getByText(/em vigor: v3/)).toBeInTheDocument();
    await first.events.click(screen.getByRole("button", { name: "Editar rascunho" }));
    const text = within(screen.getByRole("form", { name: "Rascunho v4" })).getByLabelText("Texto");
    await first.events.clear(text);
    await first.events.type(text, "A issue diz por que a mudança é necessária.{enter}E diz o que acontece sem ela.");
    await first.events.click(screen.getByRole("button", { name: "Salvar rascunho" }));
    await first.events.click(await screen.findByRole("button", { name: "Enviar para revisão" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v4 · Em revisão"));

    cleanup();
    const second = renderApp("/regras/ARQ-014", { user: OWNER, api });
    await second.events.click(await screen.findByRole("button", { name: "Aprovar" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v4 · Aprovada"));
    expect(await screen.findByText(/em vigor: v4/)).toBeInTheDocument();

    await second.events.click(screen.getByRole("link", { name: "Versões" }));
    expect(screen.getByRole("row", { name: /^v4/ })).toHaveTextContent("Aprovada");
    expect(screen.getByRole("row", { name: /^v3/ })).toHaveTextContent(/Aposentada.*v4$/);
    const diff = await screen.findByRole("list", { name: "Diferenças da v3 para a v4" });
    expect(screen.getByText(/1 campo mudou da v3 para a v4: Texto\./)).toBeInTheDocument();
    const lines = within(within(diff).getByRole("list", { name: /^Diferenças: 1 removidas, 2 adicionadas/ }));
    expect(lines.getByText("A issue precisa dizer por que a mudança é necessária.").parentElement).toHaveTextContent(
      "Removida:",
    );
    expect(lines.getByText("E diz o que acontece sem ela.").parentElement).toHaveTextContent("Adicionada:");
  });

  it("o diff por campo mostra escopo, campos lógicos e owners como texto", async () => {
    const v1 = rovo({ status: "retired", superseded_by: 2, owners: ["ana"] }, STRUCTURED);
    const v2 = rovo(
      { version: 2, status: "approved", owners: ["ana", "bia"] },
      { ...STRUCTURED, scope: { projects: null, issue_types: ["Story"] }, fields: ["description", "summary"] },
    );
    const { events } = renderApp("/regras/ROVO-1/versoes", { user: "ana", api: apiWith(v1, v2) });

    const diff = within(await screen.findByRole("list", { name: "Diferenças da v1 para a v2" }));
    const item = (name: string) => diff.getByRole("heading", { name, level: 4 }).closest("li")!;
    expect(item("Escopo")).toHaveTextContent("Na v1projetos PSR · tipos StoryNa v2projetos todos · tipos Story");
    expect(item("Campos lógicos")).toHaveTextContent(
      "Na v1Descrição (description)Na v2Descrição (description), Resumo (summary)",
    );
    expect(item("Responsáveis")).toHaveTextContent("Na v1anaNa v2ana, bia");

    await events.selectOptions(screen.getByLabelText("De"), "v2");
    expect(await screen.findByText("Escolha duas versões diferentes.")).toBeInTheDocument();
  });
});

describe("lista de regras", () => {
  it("mostra a última versão, a versão em vigor e filtra por status", async () => {
    const api = new FakeApi();
    const approved = api.mandateVersions.find((record) => record.id === "ARQ-014")!;
    api.mandateVersions.push({ ...approved, version: 4, status: "draft" }, rovo());
    const { events } = renderApp("/regras", { user: "ana", api });

    const row = (id: string) => screen.findByRole("row", { name: new RegExp(`^${id}`) });
    expect(await row("ARQ-014")).toHaveTextContent("v4Rascunhov3");
    expect(await row("ROVO-1")).toHaveTextContent("v1Rascunhonenhuma");

    await events.selectOptions(screen.getByLabelText("Situação da última versão"), "Aprovada");
    await waitFor(() => expect(screen.queryByRole("row", { name: /^ARQ-014/ })).not.toBeInTheDocument());
    expect(await row("ARQ-021")).toHaveTextContent("v2Aprovadav2");
    expect(api.requestsTo("GET", "/api/v1/mandates").at(-1)!.query.get("status")).toBe("approved");
  });

  it("a busca espera a pessoa parar de digitar e consulta a API uma vez, com o texto final", async () => {
    const { api, events } = renderApp("/regras", { user: "ana" });
    expect(await screen.findByRole("row", { name: /^ARQ-014/ })).toBeInTheDocument();

    await events.type(screen.getByLabelText("Buscar por id ou título"), "ARQ-021");

    await waitFor(() => expect(screen.queryByRole("row", { name: /^ARQ-014/ })).not.toBeInTheDocument());
    expect(screen.getByRole("row", { name: /^ARQ-021/ })).toBeInTheDocument();
    const searches = api.requestsTo("GET", "/api/v1/mandates").filter((request) => request.query.has("q"));
    expect(searches.map((request) => request.query.get("q"))).toEqual(["ARQ-021"]);
  });

  it("Nova regra cria o rascunho v1 com quem cria como primeiro owner e abre a regra", async () => {
    const { api, events, where } = renderApp("/regras", { user: "ana" });

    await events.click(await screen.findByRole("link", { name: "Nova regra" }));
    const form = within(screen.getByRole("form", { name: "Nova regra" }));
    await events.type(form.getByLabelText("Identificador"), "ARQ-030");
    await events.type(form.getByLabelText("Título"), "Riscos listados");
    await events.type(form.getByLabelText("Texto"), "A Story lista os riscos.");
    await events.type(form.getByLabelText("Outros responsáveis"), "bia");
    expect(form.getByRole("button", { name: "Criar rascunho" })).toBeDisabled();
    await events.click(await form.findByLabelText("Arquiteto de Soluções"));
    await events.click(form.getByRole("button", { name: "Criar rascunho" }));

    expect(await versionHeading()).toHaveTextContent("Versão v1 · Rascunho");
    expect(where.pathname).toBe("/regras/ARQ-030");
    expect(api.requestsTo("POST", "/api/v1/mandates")[0].body).toEqual({
      id: "ARQ-030",
      title: "Riscos listados",
      text: "A Story lista os riscos.",
      agents: ["solution_architect"],
      owners: ["bia"],
      example: false,
    });
    expect(screen.getByText("Responsáveis").nextElementSibling).toHaveTextContent("ana, bia");
  });
});

describe("versão da regra nas execuções", () => {
  it("o achado diz regra vN e leva à regra", async () => {
    const api = new FakeApi();
    api.addFinishedRun("run-1", "ana");
    renderApp("/execucoes/run-1", { user: "ana", api });

    const link = await screen.findByRole("link", { name: "Regra ARQ-014 v3" });
    expect(link).toHaveAttribute("href", "/regras/ARQ-014");
    expect(link.closest("h3")).toHaveTextContent("Regra ARQ-014 v3 · A descrição explica contexto e motivação");
  });
});

describe("regra de agente gerador", () => {
  it("marcar o Redator de ADR troca os campos do Jira pelas seções do artefato, e o envio passa", async () => {
    const api = apiWith(rovo({}, { ...STRUCTURED, fields: [] }));
    api.agents.push(...generators.map((agent) => ({ ...agent })));
    const { events } = renderApp("/regras/ROVO-1", { user: "ana", api });

    await events.click(await screen.findByRole("button", { name: "Editar rascunho" }));
    const form = within(screen.getByRole("form", { name: "Rascunho v1" }));
    const fields = () => within(form.getByRole("group", { name: "Campos lógicos" }));
    expect(await fields().findByLabelText("Descrição (description) · todos os projetos")).toBeInTheDocument();
    const agents = within(form.getByRole("group", { name: "Agentes" }));
    await events.click(agents.getByLabelText("Redator de ADR"));
    await events.click(agents.getByLabelText("Arquiteto de Soluções"));

    expect(fields().queryByLabelText(/\(description\)/)).not.toBeInTheDocument();
    expect(fields().getAllByRole("checkbox")).toHaveLength(8);
    await events.click(fields().getByLabelText("contexto · seção do artefato de Redator de ADR"));
    await events.click(form.getByRole("button", { name: "Salvar rascunho" }));

    await waitFor(() => expect(screen.queryByRole("form", { name: "Rascunho v1" })).not.toBeInTheDocument());
    const [patch] = api.requestsTo("PATCH", "/api/v1/mandates/ROVO-1/versions/1");
    expect(patch.body).toMatchObject({ fields: ["contexto"], agents: ["adr_writer"] });
    await events.click(screen.getByRole("button", { name: "Enviar para revisão" }));
    await waitFor(async () => expect(await versionHeading()).toHaveTextContent("Versão v1 · Em revisão"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
