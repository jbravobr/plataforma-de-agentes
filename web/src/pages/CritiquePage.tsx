import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { useCritique, useMe, useResolveCritique, useSuite } from "../api/queries";
import type { Critique } from "../api/types";
import { isOwner } from "../domain/roles";
import { CRITIQUE_KIND, CRITIQUE_STATUS, VERDICT } from "../domain/vocab";
import { RadioGroup, TextArea } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";

function TargetLink({ critique }: { critique: Critique }) {
  switch (critique.target) {
    case "case":
      return <Link to={`/casos/${critique.target_id}`}>caso {critique.target_id}</Link>;
    case "mandate":
      return <Link to={`/regras/${critique.target_id}`}>regra {critique.target_id}</Link>;
    case "suite":
      return <Link to={`/gabaritos/${critique.target_id}`}>gabarito {critique.target_id}</Link>;
    case "label":
      return (
        <>
          rótulo <code>{critique.target_id}</code>
          {critique.case_id && (
            <>
              {" "}
              do <Link to={`/casos/${critique.case_id}`}>caso {critique.case_id}</Link>
            </>
          )}
        </>
      );
  }
}

export function CritiquePage() {
  const { critiqueId = "" } = useParams();
  usePageTitle("Crítica");
  const found = useCritique(critiqueId);
  const suite = useSuite(found.data?.suite_id);
  const me = useMe();

  if (found.isPending) return <Loading />;
  if (found.isError) return <ErrorNotice title="Não foi possível abrir a crítica" error={found.error} />;
  const critique = found.data;
  const status = CRITIQUE_STATUS[critique.status ?? "open"];
  const owner = suite.data ? isOwner(suite.data.suite, me.data?.subject) : false;

  return (
    <>
      <PageHeader
        title={`Crítica · ${CRITIQUE_KIND[critique.kind].label}`}
        subtitle={
          <>
            Gabarito{" "}
            <Link to={`/gabaritos/${critique.suite_id}/criticas`}>{suite.data?.suite.name ?? critique.suite_id}</Link> ·{" "}
            <Badge tone={status.tone}>{status.label}</Badge>
          </>
        }
      />
      <dl className="facts">
        <dt>Alvo</dt>
        <dd>
          <TargetLink critique={critique} />
        </dd>
        <dt>Aberta por</dt>
        <dd>
          <code>{critique.author}</code>, <Time value={critique.created_at} />
        </dd>
        {critique.proposed_verdict && (
          <>
            <dt>Veredito proposto</dt>
            <dd>{VERDICT[critique.proposed_verdict].label}</dd>
          </>
        )}
      </dl>
      <section aria-labelledby="corpo" className="section">
        <h2 id="corpo">Crítica</h2>
        <p className="prewrap">{critique.body}</p>
      </section>
      {critique.status !== "open" && critique.status !== undefined && (
        <section aria-labelledby="resolucao" className="section">
          <h2 id="resolucao">Resolução</h2>
          <p>
            {status.label} por <code>{critique.resolved_by}</code>, <Time value={critique.resolved_at} />.
          </p>
          <p className="prewrap">{critique.resolution_note}</p>
        </section>
      )}
      {(critique.status ?? "open") === "open" && owner && <ResolveForm critique={critique} />}
      {(critique.status ?? "open") === "open" && !owner && suite.data && (
        <Notice>Só um responsável pelo gabarito resolve críticas.</Notice>
      )}
    </>
  );
}

function ResolveForm({ critique }: { critique: Critique }) {
  const resolve = useResolveCritique(critique.suite_id);
  const [decision, setDecision] = useState<"accept" | "reject" | null>(null);
  const [note, setNote] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!decision) return;
    resolve.mutate({ id: critique.id, accept: decision === "accept", note: note.trim() });
  }

  return (
    <section aria-labelledby="resolver" className="section">
      <h2 id="resolver">Resolver</h2>
      <form className="card stack" onSubmit={submit} aria-label="Resolver a crítica">
        <p className="muted">{CRITIQUE_KIND[critique.kind].onAccept}</p>
        <RadioGroup
          legend="Decisão"
          name="decisao"
          options={[
            { value: "accept", label: "Aceitar" },
            { value: "reject", label: "Rejeitar" },
          ]}
          value={decision}
          onChange={setDecision}
          required
        />
        <TextArea label="Nota" hint="Obrigatória." value={note} onChange={(event) => setNote(event.target.value)} required />
        {resolve.isError && <ErrorNotice title="A crítica não foi resolvida" error={resolve.error} />}
        <div className="actions">
          <button type="submit" className="button" disabled={!decision || !note.trim() || resolve.isPending}>
            Resolver crítica
          </button>
        </div>
      </form>
    </section>
  );
}
