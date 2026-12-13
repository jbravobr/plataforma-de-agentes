import { useState, type FormEvent } from "react";
import { Link, Outlet, useNavigate, useOutletContext, useParams } from "react-router";
import {
  useAddCase,
  useAgreement,
  useCaseList,
  useCritiques,
  useEvalRuns,
  useMe,
  useRequestEval,
  useSuite,
  useUpdateSuite,
} from "../api/queries";
import type { CaseStatus, CritiqueStatus, Suite, SuiteDetail } from "../api/types";
import { formatRate, splitList } from "../domain/format";
import { useIdempotencyKey } from "../domain/idempotency";
import { isOwner } from "../domain/roles";
import { suiteValues, toSuitePatch } from "../domain/suiteForm";
import {
  CASE_SOURCE,
  CASE_STATUS,
  CASE_STATUSES,
  CRITIQUE_KIND,
  CRITIQUE_STATUS,
  CRITIQUE_STATUSES,
  CRITIQUE_TARGET,
  SUITE_STATUS,
  THRESHOLDS,
} from "../domain/vocab";
import { SelectField, TextArea, TextField } from "../ui/fields";
import { LoadMore, PageHeader, Subjects, Tabs, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";
import { CritiqueForm } from "./CritiqueForm";
import { AgentNames } from "./RunAgentPage";
import { RunStatusBadge } from "./RunsPage";
import { SuiteForm } from "./SuiteForm";

type SuiteOutlet = { suite: Suite; owner: boolean };

export function SuitePage() {
  const { suiteId = "" } = useParams();
  const detail = useSuite(suiteId);
  const me = useMe();
  const [editing, setEditing] = useState(false);
  usePageTitle(detail.data ? `Gabarito ${detail.data.suite.name}` : "Gabarito");

  if (detail.isPending) return <Loading />;
  if (detail.isError) return <ErrorNotice title="Não foi possível abrir o gabarito" error={detail.error} />;
  const suite = detail.data.suite;
  const owner = isOwner(suite, me.data?.subject);
  const status = SUITE_STATUS[suite.status ?? "draft"];

  return (
    <>
      <PageHeader
        title={suite.name}
        subtitle={
          <>
            Gabarito <code>{suite.id}</code> · agente <AgentNames ids={[suite.agent_id]} /> ·{" "}
            <Badge tone={status.tone}>{status.label}</Badge>
          </>
        }
        actions={
          owner &&
          !editing && (
            <button type="button" className="button secondary" onClick={() => setEditing(true)}>
              Editar configuração
            </button>
          )
        }
      />
      {editing ? <SuiteEditor suite={suite} onDone={() => setEditing(false)} /> : <SuiteConfig detail={detail.data} />}
      <Tabs
        label="Seções do gabarito"
        items={[
          { to: ".", label: "Casos", end: true },
          { to: "criticas", label: "Críticas" },
          { to: "execucoes", label: "Execuções do gabarito" },
          { to: "concordancia", label: "Concordância" },
        ]}
      />
      <Outlet context={{ suite, owner } satisfies SuiteOutlet} />
    </>
  );
}

function SuiteConfig({ detail }: { detail: SuiteDetail }) {
  const { suite, case_counts } = detail;
  return (
    <section aria-labelledby="configuracao" className="section">
      <h2 id="configuracao" className="visually-hidden">
        Configuração
      </h2>
      {suite.description && <p className="prewrap">{suite.description}</p>}
      <dl className="facts">
        <dt>Responsáveis</dt>
        <dd>
          <Subjects values={suite.owners} />
        </dd>
        <dt>Regras</dt>
        <dd>
          {suite.mandate_ids.map((id, index) => (
            <span key={id}>
              {index > 0 && ", "}
              <Link to={`/regras/${id}`}>{id}</Link>
            </span>
          ))}
        </dd>
        <dt>Metas do gate</dt>
        <dd>
          <ul className="inline-list">
            {THRESHOLDS.map((item) => {
              const value = suite.thresholds[item.key] ?? 0;
              return (
                <li key={item.key}>
                  {item.label}: {item.kind === "rate" ? formatRate(value) : value}
                </li>
              );
            })}
          </ul>
        </dd>
        <dt>Casos</dt>
        <dd>
          {CASE_STATUSES.map((status) => `${CASE_STATUS[status].label}: ${case_counts[status] ?? 0}`).join(" · ")}
        </dd>
      </dl>
    </section>
  );
}

function SuiteEditor({ suite, onDone }: { suite: Suite; onDone: () => void }) {
  const update = useUpdateSuite(suite.id);
  return (
    <SuiteForm
      mode="edit"
      initial={suiteValues(suite)}
      pending={update.isPending}
      error={update.error}
      onSubmit={(values) => update.mutate(toSuitePatch(values), { onSuccess: onDone })}
      onCancel={onDone}
    />
  );
}

// -- aba Casos ----------------------------------------------------------------------

export function SuiteCasesTab() {
  const { suite } = useOutletContext<SuiteOutlet>();
  const [status, setStatus] = useState<CaseStatus | null>(null);
  const [tagDraft, setTagDraft] = useState("");
  const [tag, setTag] = useState<string | null>(null);
  const cases = useCaseList(suite.id, status, tag);
  const items = cases.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <section aria-labelledby="casos" className="section">
      <h2 id="casos">Casos</h2>
      <form
        className="filters"
        onSubmit={(event) => {
          event.preventDefault();
          setTag(tagDraft.trim() || null);
        }}
      >
        <SelectField
          label="Situação"
          value={status ?? ""}
          onChange={(event) => setStatus((event.target.value || null) as CaseStatus | null)}
        >
          <option value="">Todos</option>
          {CASE_STATUSES.map((value) => (
            <option key={value} value={value}>
              {CASE_STATUS[value].label}
            </option>
          ))}
        </SelectField>
        <TextField label="Tag" value={tagDraft} onChange={(event) => setTagDraft(event.target.value)} />
        <button type="submit" className="button secondary">
          Filtrar
        </button>
      </form>
      {cases.isPending && <Loading />}
      {cases.isError && <ErrorNotice error={cases.error} />}
      {cases.data &&
        (items.length === 0 ? (
          <p className="muted">Nenhum caso com esse filtro.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Caso</th>
                  <th scope="col">Issue</th>
                  <th scope="col">Situação</th>
                  <th scope="col">Tags</th>
                  <th scope="col">Origem</th>
                  <th scope="col">Proposto por</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link to={`/casos/${item.id}`}>{item.id}</Link>
                    </td>
                    <td>{item.issue_key}</td>
                    <td>
                      <Badge tone={CASE_STATUS[item.status].tone}>{CASE_STATUS[item.status].label}</Badge>
                    </td>
                    <td>{item.tags.join(", ") || "—"}</td>
                    <td>{CASE_SOURCE[item.source.kind]}</td>
                    <td>
                      <code>{item.created_by}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      <LoadMore hasMore={cases.hasNextPage} loading={cases.isFetchingNextPage} onClick={() => cases.fetchNextPage()} />
      {suite.status !== "archived" && (
        <details className="section">
          <summary>Propor um caso à mão</summary>
          <CaseForm suiteId={suite.id} />
        </details>
      )}
    </section>
  );
}

function CaseForm({ suiteId }: { suiteId: string }) {
  const add = useAddCase(suiteId);
  const navigate = useNavigate();
  const [issueKey, setIssueKey] = useState("");
  const [issueType, setIssueType] = useState("Story");
  const [summary, setSummary] = useState("");
  const [description, setDescription] = useState("");
  const [criteria, setCriteria] = useState("");
  const [tags, setTags] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const key = issueKey.trim().toUpperCase();
    const text = (value: string) => value.trim() || null;
    add.mutate(
      {
        snapshot: {
          issue_key: key,
          project: key.split("-")[0] ?? "",
          issue_type: issueType.trim(),
          fetched_at: new Date().toISOString(),
          fields: {
            summary: text(summary),
            description: text(description),
            acceptance_criteria: text(criteria),
          },
        },
        tags: splitList(tags),
      },
      { onSuccess: (created) => navigate(`/casos/${created.id}`) },
    );
  }

  return (
    <form className="card stack" onSubmit={submit} aria-label="Propor caso">
      <p className="muted">O caso nasce proposto e só entra na métrica depois do aceite de um responsável.</p>
      <div className="grid-2">
        <TextField label="Issue" value={issueKey} onChange={(event) => setIssueKey(event.target.value)} required />
        <TextField label="Tipo da issue" value={issueType} onChange={(event) => setIssueType(event.target.value)} required />
      </div>
      <TextField label="Resumo" value={summary} onChange={(event) => setSummary(event.target.value)} />
      <TextArea label="Descrição" value={description} onChange={(event) => setDescription(event.target.value)} />
      <TextArea label="Critérios de aceite" value={criteria} onChange={(event) => setCriteria(event.target.value)} />
      <TextField label="Tags" hint="Separadas por vírgula." value={tags} onChange={(event) => setTags(event.target.value)} />
      {add.isError && <ErrorNotice title="O caso não foi criado" error={add.error} />}
      <div className="actions">
        <button type="submit" className="button" disabled={add.isPending}>
          Propor caso
        </button>
      </div>
    </form>
  );
}

// -- aba Críticas -------------------------------------------------------------------

export function SuiteCritiquesTab() {
  const { suite } = useOutletContext<SuiteOutlet>();
  const [status, setStatus] = useState<CritiqueStatus | null>("open");
  const critiques = useCritiques(suite.id, status);
  const targets = [
    { target: "suite" as const, targetId: suite.id, label: `O gabarito ${suite.name}` },
    ...suite.mandate_ids.map((id) => ({ target: "mandate" as const, targetId: id, label: `A regra ${id}` })),
  ];

  return (
    <section aria-labelledby="criticas" className="section">
      <h2 id="criticas">Críticas</h2>
      <div className="filters">
        <SelectField
          label="Situação"
          value={status ?? ""}
          onChange={(event) => setStatus((event.target.value || null) as CritiqueStatus | null)}
        >
          <option value="">Todas</option>
          {CRITIQUE_STATUSES.map((value) => (
            <option key={value} value={value}>
              {CRITIQUE_STATUS[value].label}
            </option>
          ))}
        </SelectField>
      </div>
      {critiques.isPending && <Loading />}
      {critiques.isError && <ErrorNotice error={critiques.error} />}
      {critiques.data &&
        (critiques.data.length === 0 ? (
          <p className="muted">Nenhuma crítica com esse filtro.</p>
        ) : (
          <ul className="list">
            {critiques.data.map((critique) => (
              <li key={critique.id}>
                <Link to={`/gabaritos/${suite.id}/criticas/${critique.id}`}>
                  {CRITIQUE_KIND[critique.kind].label} · {CRITIQUE_TARGET[critique.target].toLowerCase()}{" "}
                  {critique.target_id}
                </Link>{" "}
                <Badge tone={CRITIQUE_STATUS[critique.status ?? "open"].tone}>
                  {CRITIQUE_STATUS[critique.status ?? "open"].label}
                </Badge>{" "}
                <span className="muted small">
                  por <code>{critique.author}</code>, <Time value={critique.created_at} />
                </span>
              </li>
            ))}
          </ul>
        ))}
      <details className="section">
        <summary>Criticar o gabarito ou uma regra</summary>
        <CritiqueForm suiteId={suite.id} targets={targets} />
      </details>
    </section>
  );
}

// -- aba Execuções do gabarito ------------------------------------------------------

export function SuiteEvalRunsTab() {
  const { suite } = useOutletContext<SuiteOutlet>();
  const runs = useEvalRuns(suite.id);
  const request = useRequestEval(suite.id);
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();

  function start() {
    request.mutate(keyFor({ suite: suite.id }), {
      onSuccess: ({ data }) => navigate(`/execucoes-gabarito/${data.run_id}`),
    });
  }

  return (
    <section aria-labelledby="execucoes-gabarito" className="section">
      <h2 id="execucoes-gabarito">Execuções do gabarito</h2>
      {suite.status === "active" ? (
        <div className="actions">
          <button type="button" className="button" onClick={start}>
            Executar o gabarito
          </button>
        </div>
      ) : (
        <Notice>Só gabarito ativo roda. Este está {SUITE_STATUS[suite.status ?? "draft"].label.toLowerCase()}.</Notice>
      )}
      {request.isError && <ErrorNotice title="A execução do gabarito não foi criada" error={request.error} />}
      {runs.isPending && <Loading />}
      {runs.isError && <ErrorNotice error={runs.error} />}
      {runs.data &&
        (runs.data.length === 0 ? (
          <p className="muted">O gabarito ainda não rodou.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Pedida em</th>
                  <th scope="col">Situação</th>
                  <th scope="col">Gate</th>
                  <th scope="col">Casos pontuados</th>
                </tr>
              </thead>
              <tbody>
                {runs.data.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <Link to={`/execucoes-gabarito/${run.id}`}>
                        <Time value={run.created_at} />
                      </Link>
                    </td>
                    <td>
                      <RunStatusBadge status={run.status} />
                    </td>
                    <td>
                      {run.gate_passed === null ? (
                        "—"
                      ) : (
                        <Badge tone={run.gate_passed ? "ok" : "bad"}>{run.gate_passed ? "Passou" : "Falhou"}</Badge>
                      )}
                    </td>
                    <td>{run.cases_scored ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
    </section>
  );
}

// -- aba Concordância ---------------------------------------------------------------

export function SuiteAgreementTab() {
  const { suite } = useOutletContext<SuiteOutlet>();
  const agreement = useAgreement(suite.id);
  return (
    <section aria-labelledby="concordancia" className="section">
      <h2 id="concordancia">Concordância entre arquitetos</h2>
      <p className="muted">Por regra, entre casos aceitos rotulados por dois ou mais arquitetos.</p>
      {agreement.isPending && <Loading />}
      {agreement.isError && <ErrorNotice error={agreement.error} />}
      {agreement.data && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Regra</th>
                <th scope="col">Casos com 2+ autores</th>
                <th scope="col">Concordância</th>
                <th scope="col">Disputados</th>
              </tr>
            </thead>
            <tbody>
              {agreement.data.mandates.map((row) => (
                <tr key={row.mandate_id}>
                  <th scope="row">{row.mandate_id}</th>
                  <td>{row.cases_with_multiple_authors}</td>
                  <td>{formatRate(row.agreement_rate)}</td>
                  <td>
                    {row.disputed.length === 0
                      ? "—"
                      : row.disputed.map((id, index) => (
                          <span key={id}>
                            {index > 0 && ", "}
                            <Link to={`/casos/${id}`}>{id}</Link>
                          </span>
                        ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
