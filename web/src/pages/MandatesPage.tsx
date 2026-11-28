import { useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useAgents, useCreateMandate, useImportRovo, useMandateList, useMandatesInForce, useMe } from "../api/queries";
import type { Loaded, MandateRecord, MandateStatus } from "../api/types";
import { useDebounced } from "../domain/debounce";
import { splitList } from "../domain/format";
import { parseRovoYaml } from "../domain/rovo";
import { MANDATE_CONFLICT, MANDATE_FIELD, MANDATE_STATUS, MANDATE_STATUSES, SEVERITY } from "../domain/vocab";
import { SelectField, TextArea, TextField } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";
import { isApiError } from "../api/errors";
import { AgentNames } from "./RunAgentPage";

export function MandateStatusBadge({ status }: { status: MandateStatus }) {
  const term = MANDATE_STATUS[status];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

/** Aviso de escrita recusada: o 409 com código vira a explicação no título. */
export function MandateError({ error, fallback }: { error: unknown; fallback: string }) {
  const title = (isApiError(error) && MANDATE_CONFLICT[error.code]) || fallback;
  return <ErrorNotice title={title} error={error} />;
}

/** Os agentes em que a regra vale, marcados na lista do registry. Um id que saiu do registry
 * continua na lista, desmarcável. */
export function AgentChoice({ value, onChange }: { value: string[]; onChange: (agents: string[]) => void }) {
  const agents = useAgents();
  const listed = agents.data ?? [];
  const choices = [
    ...listed.map((agent) => ({ id: agent.id, label: agent.name })),
    ...value
      .filter((id) => !listed.some((agent) => agent.id === id))
      .map((id) => ({ id, label: `${id} · agente que não existe na plataforma` })),
  ];
  return (
    <fieldset className="field">
      <legend>{MANDATE_FIELD.agents}</legend>
      <p className="hint">A regra só entra na avaliação e nos gabaritos dos agentes marcados.</p>
      {agents.isPending && <Loading />}
      {agents.isError && <ErrorNotice error={agents.error} />}
      {choices.map((choice) => (
        <label key={choice.id} className="checkbox">
          <input
            type="checkbox"
            checked={value.includes(choice.id)}
            onChange={(event) =>
              onChange(event.target.checked ? [...value, choice.id] : value.filter((id) => id !== choice.id))
            }
          />
          {choice.label}
        </label>
      ))}
    </fieldset>
  );
}

/** Quanto a busca espera a pessoa parar de digitar antes de consultar a API. */
const SEARCH_WAIT_MS = 300;

export function MandatesPage() {
  usePageTitle("Regras");
  const [status, setStatus] = useState<MandateStatus | null>(null);
  const [query, setQuery] = useState("");
  const [agent, setAgent] = useState<string | null>(null);
  const agents = useAgents();
  const search = useDebounced(query.trim(), SEARCH_WAIT_MS);
  const list = useMandateList(status, search, agent);
  const inForce = useMandatesInForce();
  const versionInForce = new Map((inForce.data ?? []).map((record) => [record.id, record.version]));

  return (
    <>
      <PageHeader
        title="Regras"
        subtitle="Regras corporativas (Mandates). Cada versão passa por revisão e aprovação; a avaliação usa só a versão aprovada e vigente."
        actions={
          <>
            <Link to="/regras/nova" className="button">
              Nova regra
            </Link>
            <Link to="/regras/importar" className="button secondary">
              Importar prompts Rovo
            </Link>
          </>
        }
      />
      <div className="filters">
        <SelectField
          label="Status da última versão"
          value={status ?? ""}
          onChange={(event) => setStatus((event.target.value || null) as MandateStatus | null)}
        >
          <option value="">Todos</option>
          {MANDATE_STATUSES.map((value) => (
            <option key={value} value={value}>
              {MANDATE_STATUS[value].label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Agente" value={agent ?? ""} onChange={(event) => setAgent(event.target.value || null)}>
          <option value="">Todos</option>
          {(agents.data ?? []).map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Buscar por id ou título"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </div>
      {list.isPending && <Loading />}
      {list.isError && <ErrorNotice error={list.error} />}
      {list.data &&
        (list.data.length ? (
          <MandateTable records={list.data} versionInForce={versionInForce} />
        ) : (
          <p className="muted">Nenhuma regra.</p>
        ))}
    </>
  );
}

function MandateTable({ records, versionInForce }: { records: MandateRecord[]; versionInForce: Map<string, number> }) {
  return (
    <div className="table-wrap">
      <table>
        <caption className="visually-hidden">Regras, com a última versão de cada uma</caption>
        <thead>
          <tr>
            <th scope="col">Regra</th>
            <th scope="col">Título</th>
            <th scope="col">Agentes</th>
            <th scope="col">Última versão</th>
            <th scope="col">Status</th>
            <th scope="col">Em vigor</th>
            <th scope="col">Severidade</th>
            <th scope="col">Atualizada em</th>
          </tr>
        </thead>
        <tbody>
          {records.map((record) => {
            const current = versionInForce.get(record.id);
            return (
              <tr key={record.id}>
                <td>
                  <Link to={`/regras/${record.id}`}>{record.id}</Link>
                </td>
                <td>{record.body.title}</td>
                <td>{record.body.agents?.length ? <AgentNames ids={record.body.agents} /> : "nenhum"}</td>
                <td>v{record.version}</td>
                <td>
                  <MandateStatusBadge status={record.status} />
                </td>
                <td>{current ? `v${current}` : "nenhuma"}</td>
                <td>{record.body.severity ? SEVERITY[record.body.severity] : "—"}</td>
                <td>
                  <Time value={record.updated_at} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function NewMandatePage() {
  usePageTitle("Nova regra");
  const me = useMe();
  const create = useCreateMandate();
  const navigate = useNavigate();
  const [values, setValues] = useState({ id: "", title: "", text: "", owners: "" });
  const [agents, setAgents] = useState<string[]>([]);
  const set = (key: keyof typeof values) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setValues((current) => ({ ...current, [key]: event.target.value }));

  function submit(event: FormEvent) {
    event.preventDefault();
    const id = values.id.trim();
    create.mutate(
      { id, title: values.title.trim(), text: values.text, agents, owners: splitList(values.owners), example: false },
      { onSuccess: () => navigate(`/regras/${id}`) },
    );
  }

  return (
    <>
      <PageHeader
        title="Nova regra"
        subtitle="A regra nasce como rascunho v1. Depois de criada, complete o escopo, os campos e a vigência no rascunho."
      />
      <form className="card stack" onSubmit={submit} aria-label="Nova regra">
        <TextField
          label="Identificador"
          hint="Letras, números, - e _, até 50 caracteres. Não muda depois. Exemplo: ARQ-030."
          value={values.id}
          onChange={set("id")}
          pattern="[A-Za-z0-9][A-Za-z0-9_\-]*"
          maxLength={50}
          required
          spellCheck={false}
        />
        <TextField label="Título" value={values.title} onChange={set("title")} required />
        <TextArea label="Texto" hint="O que a regra exige, como o avaliador vai ler." value={values.text} onChange={set("text")} rows={5} required />
        <AgentChoice value={agents} onChange={setAgents} />
        <TextField
          label="Outros owners"
          hint={
            <>
              Subjects separados por vírgula. Você ({me.data ? <code>{me.data.subject}</code> : "quem cria"}) já entra como
              primeiro owner. Owners aprovam, pedem mudança e aposentam versões.
            </>
          }
          value={values.owners}
          onChange={set("owners")}
          spellCheck={false}
        />
        {create.isError && <MandateError error={create.error} fallback="A regra não foi criada" />}
        <div className="actions">
          <button type="submit" className="button" disabled={create.isPending || agents.length === 0}>
            Criar rascunho
          </button>
          <Link to="/regras" className="button secondary">
            Cancelar
          </Link>
        </div>
      </form>
    </>
  );
}

const RESULT: Record<Loaded["result"], string> = {
  created: "Criado como rascunho",
  unchanged: "Já importado, nada mudou",
};

export function ImportRovoPage() {
  usePageTitle("Importar prompts Rovo");
  const [text, setText] = useState("");
  const [fileError, setFileError] = useState<string | null>(null);
  const [agent, setAgent] = useState("");
  const agents = useAgents();
  const importRovo = useImportRovo();
  const parsed = text.trim() ? parseRovoYaml(text) : null;

  async function readFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      setText(await file.text());
      setFileError(null);
    } catch (error) {
      setFileError(`Não deu para ler ${file.name}: ${String(error)}`);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (parsed?.ok) importRovo.mutate({ prompts: parsed.prompts, agent });
  }

  return (
    <>
      <PageHeader
        title="Importar prompts Rovo"
        subtitle="Cada prompt vira uma regra em rascunho, com a página do Confluence e o prompt original como origem. Nenhuma regra importada nasce aprovada."
      />
      <form className="card stack" onSubmit={submit} aria-label="Importar prompts Rovo">
        <SelectField
          label="Agente"
          hint="Regra nova vale para este agente. Versão nova de uma regra já importada mantém os agentes dela."
          value={agent}
          onChange={(event) => setAgent(event.target.value)}
          required
        >
          <option value="">Escolha o agente</option>
          {(agents.data ?? []).map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </SelectField>
        {agents.isError && <ErrorNotice error={agents.error} />}
        <TextArea
          label="YAML dos prompts"
          hint="Uma lista; cada item com confluence_url, page_title, prompt e captured_at, e id opcional. A mesma página com o mesmo prompt não cria nada de novo."
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={12}
          spellCheck={false}
        />
        <div className="field">
          <label htmlFor="arquivo-rovo">Ou envie o arquivo .yaml</label>
          <input id="arquivo-rovo" type="file" accept=".yaml,.yml,text/yaml,application/yaml" onChange={readFile} />
        </div>
        {fileError && <Notice tone="bad">{fileError}</Notice>}
        {parsed && !parsed.ok && (
          <div role="alert" className="notice notice-bad">
            <p className="notice-title">O YAML não serve para importar</p>
            <p>{parsed.error}</p>
          </div>
        )}
        {parsed?.ok && (
          <p role="status">
            {parsed.prompts.length} {parsed.prompts.length === 1 ? "prompt lido" : "prompts lidos"}:{" "}
            {parsed.prompts.map((prompt) => prompt.page_title).join("; ")}.
          </p>
        )}
        {importRovo.isError && <MandateError error={importRovo.error} fallback="A importação não foi feita" />}
        <div className="actions">
          <button type="submit" className="button" disabled={!parsed?.ok || !agent || importRovo.isPending}>
            {importRovo.isPending ? "Importando…" : "Importar"}
          </button>
          <Link to="/regras" className="button secondary">
            Voltar às regras
          </Link>
        </div>
      </form>
      {importRovo.data && <ImportResult loaded={importRovo.data} />}
    </>
  );
}

function ImportResult({ loaded }: { loaded: Loaded[] }) {
  const created = loaded.filter((item) => item.result === "created").length;
  const ignored = loaded.length - created;
  return (
    <section aria-labelledby="resultado" className="section">
      <h2 id="resultado">Resultado da importação</h2>
      <p role="status">
        {created} {created === 1 ? "criado" : "criados"} e {ignored} {ignored === 1 ? "ignorado" : "ignorados"}
        {ignored > 0 && ", já importados da mesma página com o mesmo prompt"}.
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Regra</th>
              <th scope="col">Versão</th>
              <th scope="col">Resultado</th>
            </tr>
          </thead>
          <tbody>
            {loaded.map((item) => (
              <tr key={`${item.mandate_id}:${item.version}`}>
                <td>
                  <Link to={`/regras/${item.mandate_id}`}>{item.mandate_id}</Link>
                </td>
                <td>v{item.version}</td>
                <td>{RESULT[item.result]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function NotFoundPage() {
  usePageTitle("Página não encontrada");
  return (
    <>
      <PageHeader title="Página não encontrada" />
      <p>
        <Link to="/">Voltar ao painel</Link>
      </p>
    </>
  );
}
