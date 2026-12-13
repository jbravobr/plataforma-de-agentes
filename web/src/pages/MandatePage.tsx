import { useMemo, useState, type FormEvent } from "react";
import { Link, Outlet, useOutletContext, useParams } from "react-router";
import {
  useAgents,
  useEditDraft,
  useKnownFields,
  useMandate,
  useMandateDecision,
  useMandateDiff,
  useMandatesInForce,
  useMe,
  useNewDraft,
} from "../api/queries";
import type { FieldChange, MandateAction, MandateDetail, MandateRecord } from "../api/types";
import { lineDiff } from "../domain/diff";
import { mandateValues, toMandatePatch, type MandateFormValues } from "../domain/mandateForm";
import {
  eventLabel,
  formatValue,
  fieldChoices,
  mandateView,
  provenanceGroups,
  safeHttpUrl,
  type MandateView,
} from "../domain/mandates";
import { MANDATE_ACTION, MANDATE_ACTIONS, MANDATE_FIELD, MANDATE_STATUS, PROVENANCE_KIND, SEVERITY } from "../domain/vocab";
import { Dialog } from "../ui/Dialog";
import { DiffLines, diffCounts } from "../ui/DiffLines";
import { SelectField, TextArea, TextField } from "../ui/fields";
import { PageHeader, Subjects, Tabs, Time, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading, Notice } from "../ui/status";
import { AgentChoice, MandateError, MandateStatusBadge } from "./MandatesPage";
import { AgentNames } from "./RunAgentPage";

type MandateOutlet = { detail: MandateDetail; view: MandateView; subject: string | undefined };

export function MandatePage() {
  const { mandateId = "" } = useParams();
  const detail = useMandate(mandateId);
  const inForce = useMandatesInForce();
  const me = useMe();
  usePageTitle(`Regra ${mandateId}`);

  if (detail.isPending) return <Loading />;
  if (detail.isError) return <ErrorNotice title="Não foi possível abrir a regra" error={detail.error} />;
  const view = mandateView(detail.data.versions);
  const current = inForce.data?.find((record) => record.id === mandateId);

  return (
    <>
      <PageHeader
        title={`${mandateId} · ${view.latest.body.title}`}
        subtitle={
          <>
            Última versão v{view.latest.version} · <MandateStatusBadge status={view.latest.status} /> · em vigor:{" "}
            {current ? `v${current.version}` : "nenhuma versão"} · <Link to="/regras">todas as regras</Link>
          </>
        }
      />
      <Tabs
        label="Seções da regra"
        items={[
          { to: ".", label: "Conteúdo", end: true },
          { to: "versoes", label: "Versões" },
          { to: "historico", label: "Histórico" },
          { to: "origem", label: "Origem" },
        ]}
      />
      <Outlet context={{ detail: detail.data, view, subject: me.data?.subject } satisfies MandateOutlet} />
    </>
  );
}

// -- Conteúdo -------------------------------------------------------------------

export function MandateContentTab() {
  const { view, subject } = useOutletContext<MandateOutlet>();
  const [editing, setEditing] = useState(false);
  const record = view.latest;
  const owner = subject !== undefined && record.owners.includes(subject);
  const keeper = owner || (subject !== undefined && record.created_by === subject);

  return (
    <section aria-labelledby="conteudo-versao" className="section stack">
      <h2 id="conteudo-versao">
        Versão v{record.version} · {MANDATE_STATUS[record.status].label}
      </h2>
      {record.review_note && (
        <Notice tone={record.status === "draft" ? "warn" : "info"}>
          <p>
            <strong>Nota da revisão:</strong> <span className="prewrap">{record.review_note}</span>
          </p>
        </Notice>
      )}
      {editing ? (
        <MandateForm record={record} owner={owner} onDone={() => setEditing(false)} />
      ) : (
        <>
          <VersionActions
            record={record}
            view={view}
            owner={owner}
            keeper={keeper}
            onEdit={() => setEditing(true)}
          />
          <MandateFacts record={record} />
        </>
      )}
    </section>
  );
}

function MandateFacts({ record }: { record: MandateRecord }) {
  const body = record.body;
  return (
    <div className="card stack">
      <h3>{body.title}</h3>
      <p className="prewrap">{body.text}</p>
      <dl className="facts">
        <dt>{MANDATE_FIELD.severity}</dt>
        <dd>{body.severity ? SEVERITY[body.severity] : "não definida"}</dd>
        <dt>{MANDATE_FIELD.scope}</dt>
        <dd>{body.scope ? formatValue("scope", body.scope) : "não definido"}</dd>
        <dt>{MANDATE_FIELD.fields}</dt>
        <dd>{body.fields?.length ? formatValue("fields", body.fields) : "nenhum"}</dd>
        <dt>{MANDATE_FIELD.agents}</dt>
        <dd>{body.agents?.length ? <AgentNames ids={body.agents} /> : "nenhum"}</dd>
        <dt>Vigência</dt>
        <dd>
          {body.valid_from ? `desde ${body.valid_from}` : "início não definido"}
          {body.valid_to ? ` até ${body.valid_to}` : ", sem fim"}
        </dd>
        <dt>{MANDATE_FIELD.source}</dt>
        <dd className="break">{formatValue("source", body.source)}</dd>
        <dt>{MANDATE_FIELD.owner}</dt>
        <dd>{formatValue("owner", body.owner)}</dd>
        <dt>{MANDATE_FIELD.owners}</dt>
        <dd>
          <Subjects values={record.owners} />
        </dd>
        <dt>Criada por</dt>
        <dd>
          <code>{record.created_by}</code> em <Time value={record.created_at} />
        </dd>
        <dt>Última edição</dt>
        <dd>
          <code>{record.edited_by}</code> em <Time value={record.updated_at} />
        </dd>
        {record.approved_by && (
          <>
            <dt>Aprovada por</dt>
            <dd>
              <code>{record.approved_by}</code> em <Time value={record.approved_at} />
            </dd>
          </>
        )}
        {record.superseded_by && (
          <>
            <dt>Substituída pela</dt>
            <dd>v{record.superseded_by}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

/** Ações da versão por status e papel: `keeper` é owner ou quem criou a versão. O backend
 * confere de novo transição, papel, a regra de duas pessoas e a versão exibida; a recusa (409)
 * aparece com a explicação do código. */
function VersionActions({
  record,
  view,
  owner,
  keeper,
  onEdit,
}: {
  record: MandateRecord;
  view: MandateView;
  owner: boolean;
  keeper: boolean;
  onEdit: () => void;
}) {
  const decision = useMandateDecision(record.id, record.version);
  const newDraft = useNewDraft(record.id);
  const [asking, setAsking] = useState<MandateAction | null>(null);
  const [note, setNote] = useState("");
  const actions = MANDATE_ACTIONS[record.status];
  const can = { anyone: true, owner, keeper };
  const allowed = actions.filter((action) => can[MANDATE_ACTION[action].who]);
  const hidden = actions.length > allowed.length;

  function decide(action: MandateAction, withNote?: string) {
    newDraft.reset();
    decision.mutate(
      { action, note: withNote, updatedAt: record.updated_at },
      {
        onSuccess: () => {
          setAsking(null);
          setNote("");
        },
      },
    );
  }

  function click(action: MandateAction) {
    if (MANDATE_ACTION[action].ask === "none") decide(action);
    else setAsking(action);
  }

  function confirm(event: FormEvent) {
    event.preventDefault();
    if (asking) decide(asking, note.trim());
  }

  const busy = decision.isPending || newDraft.isPending;
  const asked = asking ? MANDATE_ACTION[asking] : null;
  return (
    <div className="stack">
      <div className="actions">
        {record.status === "draft" && keeper && (
          <button type="button" className="button secondary" onClick={onEdit} disabled={busy}>
            Editar rascunho
          </button>
        )}
        {allowed.map((action) => (
          <button
            key={action}
            type="button"
            className={action === "approve" || action === "submit" ? "button" : "button secondary"}
            onClick={() => click(action)}
            disabled={busy}
          >
            {MANDATE_ACTION[action].label}
          </button>
        ))}
        {view.canBranch && (
          <button
            type="button"
            className="button secondary"
            onClick={() => {
              decision.reset();
              newDraft.mutate(undefined);
            }}
            disabled={busy}
          >
            Criar nova versão
          </button>
        )}
      </div>
      {hidden &&
        (record.status === "draft" ? (
          <p className="muted small">
            Só os responsáveis (<Subjects values={record.owners} />) e quem criou a versão (<code>{record.created_by}</code>)
            editam e descartam este rascunho.
          </p>
        ) : (
          <p className="muted small">
            Só os responsáveis (<Subjects values={record.owners} />) aprovam, pedem mudança ou aposentam esta regra.
          </p>
        ))}
      {view.canBranch && (
        <p className="muted small">
          A nova versão nasce como rascunho v{record.version + 1}, copiada da última versão aprovada. A versão em vigor
          continua valendo até a nova ser aprovada.
        </p>
      )}
      {decision.isError && <MandateError error={decision.error} fallback="A decisão não foi registrada" />}
      {newDraft.isError && <MandateError error={newDraft.error} fallback="A nova versão não foi criada" />}
      <Dialog open={asking !== null} title={asked?.label ?? ""} onClose={() => setAsking(null)}>
        <form className="stack" onSubmit={confirm}>
          {asked?.ask === "note" ? (
            <TextArea
              label="Nota"
              hint="Diga o que precisa mudar. A nota fica na versão e no histórico."
              value={note}
              onChange={(event) => setNote(event.target.value)}
              maxLength={4000}
              required
            />
          ) : (
            <p>{asked?.confirm}</p>
          )}
          <div className="actions">
            <button type="submit" className="button" disabled={busy || (asked?.ask === "note" && !note.trim())}>
              {asked?.label}
            </button>
            <button type="button" className="button secondary" onClick={() => setAsking(null)}>
              Cancelar
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}

function MandateForm({ record, owner, onDone }: { record: MandateRecord; owner: boolean; onDone: () => void }) {
  const [values, setValues] = useState<MandateFormValues>(() => mandateValues(record));
  const known = useKnownFields();
  const edit = useEditDraft(record.id, record.version);
  const set = <K extends keyof MandateFormValues>(key: K, value: MandateFormValues[K]) =>
    setValues((current) => ({ ...current, [key]: value }));
  const agents = useAgents();
  const choices = useMemo(
    () => fieldChoices(known.data ?? [], agents.data ?? [], values.agents, record.body.fields ?? []),
    [known.data, agents.data, values.agents, record.body.fields],
  );

  function toggle(field: string, checked: boolean) {
    set("fields", checked ? [...values.fields, field] : values.fields.filter((item) => item !== field));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    edit.mutate(toMandatePatch(values, record), { onSuccess: onDone });
  }

  return (
    <form className="card stack" onSubmit={submit} aria-label={`Rascunho v${record.version}`}>
      <p className="muted">
        O rascunho aceita campos em branco. Para enviar à revisão, a regra precisa de tudo: severidade, escopo, campos
        lógicos, agentes, vigência, fonte e área responsável.
      </p>
      <TextField label={MANDATE_FIELD.title} value={values.title} onChange={(event) => set("title", event.target.value)} required />
      <TextArea
        label={MANDATE_FIELD.text}
        value={values.text}
        onChange={(event) => set("text", event.target.value)}
        rows={6}
        required
      />
      <SelectField
        label={MANDATE_FIELD.severity}
        value={values.severity}
        onChange={(event) => set("severity", event.target.value as MandateFormValues["severity"])}
      >
        <option value="">Não definida</option>
        {Object.entries(SEVERITY).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </SelectField>
      <fieldset className="field grid-2">
        <legend>{MANDATE_FIELD.scope}</legend>
        <TextField
          label="Projetos"
          hint="Chaves separadas por vírgula. Vazio vale para todos os projetos."
          value={values.projects}
          onChange={(event) => set("projects", event.target.value)}
          spellCheck={false}
        />
        <TextField
          label="Tipos de issue"
          hint="Separados por vírgula, como no Jira. Vazio vale para todos os tipos."
          value={values.issue_types}
          onChange={(event) => set("issue_types", event.target.value)}
          spellCheck={false}
        />
      </fieldset>
      <fieldset className="field">
        <legend>{MANDATE_FIELD.fields}</legend>
        <p className="hint">
          No agente de avaliação, os campos da issue como config/jira_fields.toml os mapeia; no agente gerador, as
          seções do artefato dele. A regra só vai para revisão com campos que todo agente marcado lê.
        </p>
        {known.isPending && <Loading />}
        {known.isError && <ErrorNotice error={known.error} />}
        {choices.map((choice) => (
          <label key={choice.field} className="checkbox">
            <input
              type="checkbox"
              checked={values.fields.includes(choice.field)}
              onChange={(event) => toggle(choice.field, event.target.checked)}
            />
            {choice.label}
          </label>
        ))}
      </fieldset>
      <AgentChoice value={values.agents} onChange={(agents) => set("agents", agents)} />
      <fieldset className="field grid-2">
        <legend>Vigência</legend>
        <TextField
          label={MANDATE_FIELD.valid_from}
          type="date"
          value={values.valid_from}
          onChange={(event) => set("valid_from", event.target.value)}
        />
        <TextField
          label={MANDATE_FIELD.valid_to}
          hint="Vazio: sem fim."
          type="date"
          value={values.valid_to}
          onChange={(event) => set("valid_to", event.target.value)}
        />
      </fieldset>
      <TextField
        label={MANDATE_FIELD.source}
        hint="De onde a regra vem: a página, o documento ou a decisão."
        value={values.source}
        onChange={(event) => set("source", event.target.value)}
      />
      <TextField
        label={MANDATE_FIELD.owner}
        hint="A área que responde pela regra. Exemplo: arquitetura."
        value={values.owner}
        onChange={(event) => set("owner", event.target.value)}
      />
      <TextField
        label={MANDATE_FIELD.owners}
        hint={
          owner
            ? "Usuários separados por vírgula. Os responsáveis aprovam, pedem mudança e aposentam; quem fez a última edição não aprova."
            : "Só um responsável troca os responsáveis."
        }
        value={values.owners}
        onChange={(event) => set("owners", event.target.value)}
        readOnly={!owner}
        required
        spellCheck={false}
      />
      {edit.isError && <MandateError error={edit.error} fallback="O rascunho não foi salvo" />}
      <div className="actions">
        <button type="submit" className="button" disabled={edit.isPending}>
          Salvar rascunho
        </button>
        <button type="button" className="button secondary" onClick={onDone}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

// -- Versões e diff -------------------------------------------------------------

export function MandateVersionsTab() {
  const { detail } = useOutletContext<MandateOutlet>();
  const versions = detail.versions;
  return (
    <section aria-labelledby="versoes" className="section stack">
      <h2 id="versoes">Versões</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Versão</th>
              <th scope="col">Situação</th>
              <th scope="col">Título</th>
              <th scope="col">Criada por</th>
              <th scope="col">Aprovada por</th>
              <th scope="col">Substituída pela</th>
            </tr>
          </thead>
          <tbody>
            {[...versions].reverse().map((record) => (
              <tr key={record.version}>
                <th scope="row">v{record.version}</th>
                <td>
                  <MandateStatusBadge status={record.status} />
                </td>
                <td>{record.body.title}</td>
                <td>
                  <code>{record.created_by}</code>
                </td>
                <td>
                  {record.approved_by ? (
                    <>
                      <code>{record.approved_by}</code> em <Time value={record.approved_at} />
                    </>
                  ) : (
                    "—"
                  )}
                </td>
                <td>{record.superseded_by ? `v${record.superseded_by}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {versions.length > 1 ? (
        <VersionDiff mandateId={detail.id} versions={versions.map((record) => record.version)} />
      ) : (
        <p className="muted">Só há uma versão; as diferenças aparecem quando houver outra.</p>
      )}
    </section>
  );
}

function VersionDiff({ mandateId, versions }: { mandateId: string; versions: number[] }) {
  const [from, setFrom] = useState(versions[versions.length - 2]);
  const [to, setTo] = useState(versions[versions.length - 1]);
  const diff = useMandateDiff(mandateId, from, to);
  const options = versions.map((version) => (
    <option key={version} value={version}>
      v{version}
    </option>
  ));
  return (
    <section aria-labelledby="comparar" className="card stack">
      <h3 id="comparar">Comparar versões</h3>
      <div className="filters">
        <SelectField label="De" value={from} onChange={(event) => setFrom(Number(event.target.value))}>
          {options}
        </SelectField>
        <SelectField label="Para" value={to} onChange={(event) => setTo(Number(event.target.value))}>
          {options}
        </SelectField>
      </div>
      {from === to && <p className="muted">Escolha duas versões diferentes.</p>}
      {diff.isError && <ErrorNotice error={diff.error} />}
      {diff.isFetching && from !== to && <Loading />}
      {diff.data && from !== to && <FieldChanges changes={diff.data} from={from} to={to} />}
    </section>
  );
}

function FieldChanges({ changes, from, to }: { changes: FieldChange[]; from: number; to: number }) {
  if (!changes.length) return <p>As versões v{from} e v{to} têm o mesmo conteúdo e os mesmos responsáveis.</p>;
  return (
    <>
      <p aria-live="polite">
        {changes.length} {changes.length === 1 ? "campo mudou" : "campos mudaram"} da v{from} para a v{to}:{" "}
        {changes.map((change) => MANDATE_FIELD[change.field] ?? change.field).join(", ")}.
      </p>
      <ul className="list" aria-label={`Diferenças da v${from} para a v${to}`}>
        {changes.map((change) => (
          <li key={change.field} className="stack">
            <h4>{MANDATE_FIELD[change.field] ?? change.field}</h4>
            {change.field === "text" ? (
              <TextChange before={change.before as string} after={change.after as string} />
            ) : (
              <dl className="facts">
                <dt>Na v{from}</dt>
                <dd className="prewrap">{formatValue(change.field, change.before)}</dd>
                <dt>Na v{to}</dt>
                <dd className="prewrap">{formatValue(change.field, change.after)}</dd>
              </dl>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

function TextChange({ before, after }: { before: string; after: string }) {
  const diff = useMemo(() => lineDiff(before, after), [before, after]);
  const { removed, added } = diffCounts(diff);
  return (
    <figure className="diff-figure">
      <figcaption className="small muted">
        {removed} {removed === 1 ? "linha removida" : "linhas removidas"} e {added}{" "}
        {added === 1 ? "linha adicionada" : "linhas adicionadas"}. Legenda: <span className="diff-sign">−</span> linha
        que sai; <span className="diff-sign">+</span> linha que entra; sem marcador, linha que fica.
      </figcaption>
      <DiffLines diff={diff} />
    </figure>
  );
}

// -- Histórico e origem ----------------------------------------------------------

export function MandateHistoryTab() {
  const { detail } = useOutletContext<MandateOutlet>();
  const events = detail.events;
  return (
    <section aria-labelledby="historico" className="section">
      <h2 id="historico">Histórico</h2>
      <p className="muted small">Cada mudança de situação e cada edição de rascunho, em ordem.</p>
      <ol className="timeline">
        {events.map((event, index) => (
          <li key={event.id}>
            <Time value={event.at} /> · v{event.version} · <strong>{eventLabel(event, events.slice(0, index))}</strong>{" "}
            por <code>{event.actor}</code>
            {event.note && <span className="prewrap"> · nota: {event.note}</span>}
          </li>
        ))}
      </ol>
    </section>
  );
}

export function MandateOriginTab() {
  const { detail } = useOutletContext<MandateOutlet>();
  return (
    <section aria-labelledby="origem" className="section stack">
      <h2 id="origem">Origem</h2>
      <p className="muted small">A origem é gravada quando a versão nasce e não muda. Um rascunho novo herda a da versão de onde saiu.</p>
      {provenanceGroups(detail.versions).map(({ provenance, versions }) => {
        const link = safeHttpUrl(provenance.confluence_url);
        const label = versions.length === 1 ? `v${versions[0]}` : `v${versions[0]} a v${versions[versions.length - 1]}`;
        return (
          <article key={label} className="card stack" aria-labelledby={`origem-${label}`}>
            <h3 id={`origem-${label}`}>
              {label} · {PROVENANCE_KIND[provenance.kind]}
            </h3>
            <dl className="facts">
              {provenance.kind === "rovo" && (
                <>
                  <dt>Página do Confluence</dt>
                  <dd className="break">
                    {link ? (
                      <a href={link} target="_blank" rel="noopener noreferrer">
                        {provenance.page_title ?? link}
                      </a>
                    ) : (
                      <>
                        {provenance.page_title} · <code>{provenance.confluence_url}</code>
                      </>
                    )}
                  </dd>
                  <dt>Capturado em</dt>
                  <dd>
                    <Time value={provenance.captured_at} />
                  </dd>
                </>
              )}
              <dt>{provenance.kind === "manual" ? "Criada por" : "Importada por"}</dt>
              <dd>
                <code>{provenance.imported_by}</code> em <Time value={provenance.imported_at} />
              </dd>
            </dl>
            {provenance.prompt && (
              <>
                <h4>Prompt original</h4>
                <pre className="prewrap">{provenance.prompt}</pre>
              </>
            )}
          </article>
        );
      })}
    </section>
  );
}
