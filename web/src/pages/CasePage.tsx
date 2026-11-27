import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import {
  useAddLabel,
  useCase,
  useCaseAction,
  useConsensus,
  useCritiques,
  useMandatesInForce,
  useMe,
  useSuite,
} from "../api/queries";
import type { Case, Consensus, Label, Suite, Verdict } from "../api/types";
import { versionList } from "../domain/format";
import { labelTrails, type AuthorTrail } from "../domain/labels";
import { isOwner } from "../domain/roles";
import {
  CASE_ACTION_LABEL,
  CASE_ACTIONS,
  CASE_SOURCE,
  CASE_STATUS,
  CRITIQUE_KIND,
  CRITIQUE_STATUS,
  CRITIQUE_TARGET,
  fieldLabel,
  LABELABLE,
  VERDICT,
  VERDICTS,
} from "../domain/vocab";
import { RadioGroup, SelectField, TextArea } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, VerdictBadge } from "../ui/status";
import { CritiqueForm, type CritiqueTargetOption } from "./CritiqueForm";

export function CasePage() {
  const { caseId = "" } = useParams();
  const detail = useCase(caseId);
  const consensus = useConsensus(caseId);
  const suite = useSuite(detail.data?.case.suite_id);
  const me = useMe();
  usePageTitle(`Caso ${caseId}`);

  if (detail.isPending) return <Loading />;
  if (detail.isError) return <ErrorNotice title="Não foi possível abrir o caso" error={detail.error} />;
  const { case: item, labels } = detail.data;
  const status = CASE_STATUS[item.status];
  const owner = suite.data ? isOwner(suite.data.suite, me.data?.subject) : false;

  return (
    <>
      <PageHeader
        title={`Caso ${item.id}`}
        subtitle={
          <>
            Issue {item.snapshot.issue_key} · gabarito{" "}
            <Link to={`/gabaritos/${item.suite_id}`}>{suite.data?.suite.name ?? item.suite_id}</Link> ·{" "}
            <Badge tone={status.tone}>{status.label}</Badge>
          </>
        }
        actions={owner && <OwnerActions item={item} />}
      />
      {suite.isError && <ErrorNotice error={suite.error} />}

      <dl className="facts">
        <dt>Origem</dt>
        <dd>
          {CASE_SOURCE[item.source.kind]}
          {item.source.ref && (
            <span className="muted">
              {" "}
              (<code>{item.source.ref}</code>)
            </span>
          )}
        </dd>
        <dt>Proposto por</dt>
        <dd>
          <code>{item.created_by}</code>, <Time value={item.created_at} />
        </dd>
        <dt>Tags</dt>
        <dd>{item.tags?.length ? item.tags.join(", ") : "—"}</dd>
      </dl>

      <section aria-labelledby="snapshot" className="section">
        <h2 id="snapshot">Snapshot da issue</h2>
        <p className="muted small">
          Projeto {item.snapshot.project} · tipo {item.snapshot.issue_type} · lido em{" "}
          <Time value={item.snapshot.fetched_at} />
        </p>
        <dl className="snapshot">
          {Object.entries(item.snapshot.fields).map(([field, value]) => (
            <div key={field}>
              <dt>{fieldLabel(field)}</dt>
              <dd className="prewrap">{value ?? <span className="muted">(vazio)</span>}</dd>
            </div>
          ))}
        </dl>
      </section>

      {suite.data && (
        <>
          <RulesSection suite={suite.data.suite} labels={labels} consensus={consensus.data?.mandates} />
          {consensus.isError && <ErrorNotice error={consensus.error} />}
          {LABELABLE[item.status] && <LabelForm item={item} suite={suite.data.suite} />}
          <CaseCritiques item={item} suite={suite.data.suite} labels={labels} />
        </>
      )}
    </>
  );
}

function OwnerActions({ item }: { item: Case }) {
  const action = useCaseAction(item.id, item.suite_id);
  const available = CASE_ACTIONS[item.status];
  if (!available.length) return null;
  return (
    <div className="stack">
      <div className="actions">
        {available.map((name) => (
          <button
            key={name}
            type="button"
            className={name === "accept" ? "button" : "button secondary"}
            onClick={() => action.mutate(name)}
            disabled={action.isPending}
          >
            {CASE_ACTION_LABEL[name]}
          </button>
        ))}
      </div>
      {action.isError && <ErrorNotice title="A ação não foi aplicada" error={action.error} />}
    </div>
  );
}

function ConsensusView({ consensus }: { consensus: Consensus | undefined }) {
  if (!consensus) return <span className="muted">—</span>;
  switch (consensus.kind) {
    case "agreed":
      return (
        <>
          Acordo: <VerdictBadge verdict={consensus.verdict} />
        </>
      );
    case "disputed":
      return (
        <>
          <Badge tone="warn">Disputa</Badge>{" "}
          {Object.entries(consensus.votes).map(([author, verdict]) => (
            <span key={author} className="small">
              {" "}
              <code>{author}</code>: {VERDICT[verdict].label};
            </span>
          ))}
        </>
      );
    case "stale":
      return (
        <>
          <Badge tone="warn">Rotular de novo</Badge>{" "}
          <span className="small">os rótulos vigentes são da {versionList(consensus.versions)}, não da versão em vigor</span>
        </>
      );
    default:
      return <Badge tone="neutral">Sem rótulo</Badge>;
  }
}

function RulesSection({
  suite,
  labels,
  consensus,
}: {
  suite: Suite;
  labels: Label[];
  consensus: Record<string, Consensus> | undefined;
}) {
  const mandates = useMandatesInForce();
  const trails = labelTrails(labels);
  const title = (id: string) => mandates.data?.find((mandate) => mandate.id === id)?.body.title;
  return (
    <section aria-labelledby="rotulos" className="section">
      <h2 id="rotulos">Rótulos e consenso por regra</h2>
      {suite.mandate_ids.map((mandateId) => (
        <article key={mandateId} className="card" aria-labelledby={`regra-${mandateId}`}>
          <h3 id={`regra-${mandateId}`}>
            Regra {mandateId}
            {title(mandateId) && <span className="muted"> · {title(mandateId)}</span>}
          </h3>
          <p>
            Consenso: <ConsensusView consensus={consensus?.[mandateId]} />
          </p>
          <AuthorTrails trails={trails.get(mandateId) ?? []} />
        </article>
      ))}
    </section>
  );
}

function AuthorTrails({ trails }: { trails: AuthorTrail[] }) {
  if (!trails.length) return <p className="muted">Ninguém rotulou esta regra ainda.</p>;
  return (
    <ul className="list">
      {trails.map((trail) => (
        <li key={trail.author}>
          <code>{trail.author}</code>:{" "}
          {trail.current ? (
            <>
              <VerdictBadge verdict={trail.current.verdict} /> <span className="prewrap">{trail.current.rationale}</span>{" "}
              <span className="muted small">
                (v{trail.current.mandate_version}, <Time value={trail.current.created_at} />)
              </span>
            </>
          ) : (
            <span className="muted">sem rótulo vigente</span>
          )}
          {trail.previous.length > 0 && (
            <details>
              <summary>Histórico de {trail.author}</summary>
              <ul className="list">
                {trail.previous.map(({ label, replacedBy }) => (
                  <li key={label.id}>
                    <VerdictBadge verdict={label.verdict} /> {label.rationale}{" "}
                    <span className="muted small">
                      (<Time value={label.created_at} />
                      {replacedBy && (
                        <>
                          , substituído por <code>{replacedBy.author}</code>
                        </>
                      )}
                      )
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}

function LabelForm({ item, suite }: { item: Case; suite: Suite }) {
  const add = useAddLabel(item.id, item.suite_id);
  const [mandateId, setMandateId] = useState(suite.mandate_ids[0] ?? "");
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [rationale, setRationale] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!verdict) return;
    add.mutate(
      { mandate_id: mandateId, verdict, rationale: rationale.trim() },
      {
        onSuccess: () => {
          setVerdict(null);
          setRationale("");
        },
      },
    );
  }

  return (
    <section aria-labelledby="rotular" className="section">
      <h2 id="rotular">Rotular</h2>
      <form className="card stack" onSubmit={submit} aria-label="Rotular o caso">
        <p className="muted">Rotular de novo substitui o seu rótulo anterior; os rótulos dos outros ficam.</p>
        <SelectField label="Regra" value={mandateId} onChange={(event) => setMandateId(event.target.value)}>
          {suite.mandate_ids.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </SelectField>
        <RadioGroup
          legend="Veredito esperado"
          name="veredito-rotulo"
          options={VERDICTS.map((value) => ({ value, label: VERDICT[value].label }))}
          value={verdict}
          onChange={setVerdict}
          required
        />
        <TextArea
          label="Justificativa"
          value={rationale}
          onChange={(event) => setRationale(event.target.value)}
          required
        />
        {add.isError && <ErrorNotice title="O rótulo não foi gravado" error={add.error} />}
        {add.isSuccess && <p role="status">Rótulo gravado.</p>}
        <div className="actions">
          <button type="submit" className="button" disabled={!verdict || !rationale.trim() || add.isPending}>
            Gravar rótulo
          </button>
        </div>
      </form>
    </section>
  );
}

function CaseCritiques({ item, suite, labels }: { item: Case; suite: Suite; labels: Label[] }) {
  const critiques = useCritiques(suite.id, null);
  const mine = (critiques.data ?? []).filter((critique) => critique.case_id === item.id);
  const replaced = new Set(labels.flatMap((label) => (label.supersedes ? [label.supersedes] : [])));
  const targets: CritiqueTargetOption[] = [
    { target: "case", targetId: item.id, label: `Este caso (${item.id})` },
    ...labels
      .filter((label) => !replaced.has(label.id))
      .map((label) => ({
        target: "label" as const,
        targetId: label.id,
        label: `Rótulo de ${label.author} para ${label.mandate_id} (${VERDICT[label.verdict].label})`,
      })),
  ];

  return (
    <section aria-labelledby="criticas-caso" className="section">
      <h2 id="criticas-caso">Críticas deste caso</h2>
      {critiques.isError && <ErrorNotice error={critiques.error} />}
      {critiques.data && mine.length === 0 && <p className="muted">Nenhuma crítica sobre este caso.</p>}
      <ul className="list">
        {mine.map((critique) => (
          <li key={critique.id}>
            <Link to={`/gabaritos/${suite.id}/criticas/${critique.id}`}>
              {CRITIQUE_KIND[critique.kind].label} · {CRITIQUE_TARGET[critique.target].toLowerCase()}
            </Link>{" "}
            <Badge tone={CRITIQUE_STATUS[critique.status ?? "open"].tone}>
              {CRITIQUE_STATUS[critique.status ?? "open"].label}
            </Badge>{" "}
            <span className="muted small">
              por <code>{critique.author}</code>
            </span>
          </li>
        ))}
      </ul>
      <details className="section">
        <summary>Criticar este caso ou um rótulo</summary>
        <CritiqueForm suiteId={suite.id} targets={targets} />
      </details>
    </section>
  );
}
