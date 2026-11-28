import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  useAgents,
  useCancelRun,
  useGiveFeedback,
  useMandatesInForce,
  useRequestProposal,
  useRun,
  useRunEvents,
  useSuites,
} from "../api/queries";
import type {
  Evidence,
  Finding,
  FindingFeedback,
  FindingProposal,
  IssueSnapshot,
  MandateRecord,
  RunDetail,
  RunEvent,
  Verdict,
} from "../api/types";
import { readContext } from "../domain/generation";
import { highlight } from "../domain/highlight";
import { useIdempotencyKey } from "../domain/idempotency";
import { cancellable, runEventLabel } from "../domain/workflows";
import {
  ERROR_ACTION,
  fieldLabel,
  JOB_KIND,
  NODE,
  REASON,
  RUN_ERROR,
  RUN_PURGED,
  RUN_STATUS,
  SEVERITY,
  SKIP_REASON,
  VERDICT,
  VERDICTS,
} from "../domain/vocab";
import { Dialog } from "../ui/Dialog";
import { RadioGroup, SelectField, TextArea } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { ErrorNotice, Loading, Notice, PurgedNotice, VerdictBadge } from "../ui/status";
import { ProposalStatusBadge } from "./ProposalPage";
import { AgentNames } from "./RunAgentPage";
import { RunStatusBadge } from "./RunsPage";
import { WorkflowName, WorkflowSteps } from "./WorkflowRun";

export function RunPage() {
  const { runId = "" } = useParams();
  const run = useRun(runId);
  const events = useRunEvents(runId, run.data?.status, run.data?.attempts);
  const mandates = useMandatesInForce();
  const agents = useAgents();
  usePageTitle(run.data ? `Execução ${run.data.issue_key}` : "Execução");

  if (run.isPending) return <Loading />;
  if (run.isError) return <ErrorNotice title="Não foi possível abrir a execução" error={run.error} />;
  const data = run.data;
  const byId = new Map((mandates.data ?? []).map((mandate) => [mandate.id, mandate]));
  const errorAction = data.error ? ERROR_ACTION[data.error.code] : undefined;
  const proposes = agents.data?.find((agent) => agent.id === data.agent_id)?.proposals ?? false;
  const waitingStep = data.steps?.find((step) => step.status === "waiting");
  const proposalNotice = data.proposal_id && (data.kind !== "workflow" || data.status === "waiting");

  return (
    <>
      <PageHeader
        title={`Execução · ${data.issue_key}`}
        subtitle={
          <>
            {JOB_KIND[data.kind]} · pedida em <Time value={data.created_at} /> ·{" "}
            {data.workflow_id ? (
              <>
                workflow <WorkflowName id={data.workflow_id} />
              </>
            ) : (
              <>
                agente <AgentNames ids={[data.agent_id]} />
              </>
            )}
          </>
        }
        actions={cancellable(data) && <CancelButton runId={data.id} />}
      />
      {data.parent_run_id && (
        <p>
          Passo <code>{data.step_id}</code> da <Link to={`/execucoes/${data.parent_run_id}`}>execução do workflow</Link>.
        </p>
      )}
      {data.source_run_id && (
        <p>
          Corrige o achado da regra {data.mandate_id} da{" "}
          <Link to={`/execucoes/${data.source_run_id}`}>execução de origem</Link>.
        </p>
      )}
      <p aria-live="polite" className="run-status">
        Status: <RunStatusBadge status={data.status} />
        {data.finished_at && (
          <span className="muted">
            {" "}
            · terminou em <Time value={data.finished_at} />
          </span>
        )}
      </p>
      {proposalNotice && (
        <Notice tone={data.status === "waiting" ? "warn" : "info"}>
          {data.status === "waiting" && (
            <p>
              {data.kind === "workflow"
                ? `O passo ${waitingStep?.id ?? ""} abriu uma proposta de publicação no Confluence. O workflow segue depois da decisão.`
                : data.kind === "generation"
                ? "O agente gerou o artefato e abriu uma proposta de publicação no Confluence. Ela espera uma decisão."
                : "O agente abriu uma proposta de correção e ela espera uma decisão."}
            </p>
          )}
          <p>
            <Link to={`/propostas/${data.proposal_id}`}>
              {data.kind === "workflow" ? "Decidir a proposta" : "Ver a proposta"}
            </Link>
          </p>
        </Notice>
      )}
      {data.error && (
        <div role="alert" className="notice notice-bad">
          <p className="notice-title">{RUN_ERROR[data.error.code]}</p>
          <p>{data.error.message}</p>
          <p className="small muted">
            Código <code>{data.error.code}</code>
          </p>
          {errorAction && (
            <p>
              <Link to={errorAction.to}>{errorAction.label}</Link>
            </p>
          )}
        </div>
      )}

      {data.payload_purged_at && <PurgedNotice at={data.payload_purged_at}>{RUN_PURGED[data.kind]}</PurgedNotice>}

      {data.payload_purged_at && data.proposals.length > 0 && (
        <section aria-labelledby="propostas-pedidas" className="section">
          <h2 id="propostas-pedidas">Propostas pedidas</h2>
          <ul className="list">
            {data.proposals.map((request) => (
              <li key={request.run_id}>
                <Link to={`/regras/${request.mandate_id}`}>Regra {request.mandate_id}</Link>
                <FindingProposalLink request={request} />
              </li>
            ))}
          </ul>
        </section>
      )}

      {data.kind === "generation" && !data.payload_purged_at && events.data && <ContextRead events={events.data} />}

      {data.steps && (
        <section aria-labelledby="passos" className="section">
          <h2 id="passos">Passos</h2>
          <WorkflowSteps steps={data.steps} />
        </section>
      )}

      {!data.payload_purged_at && (
        <section aria-labelledby="linha-do-tempo" className="section">
          <h2 id="linha-do-tempo">Linha do tempo</h2>
          {events.isError && <ErrorNotice error={events.error} />}
          {events.data && <Timeline events={events.data} steps={data.steps} />}
        </section>
      )}

      {data.evaluation && (
        <section aria-labelledby="achados" className="section">
          <h2 id="achados">Achados</h2>
          <p>
            Veredito geral: <VerdictBadge verdict={data.evaluation.overall} />
            {data.evaluation.overall_reason && (
              <span className="muted"> · {REASON[data.evaluation.overall_reason]}</span>
            )}
          </p>
          <ul className="findings">
            {data.evaluation.findings.map((finding) => (
              <FindingCard
                key={finding.mandate_id}
                run={data}
                finding={finding}
                mandate={byId.get(finding.mandate_id)}
                feedback={data.feedback.find((item) => item.mandate_id === finding.mandate_id)}
                proposes={proposes}
              />
            ))}
          </ul>
        </section>
      )}

      <details className="section">
        <summary>Detalhes para suporte</summary>
        <dl className="facts">
          <dt>Identificador da execução</dt>
          <dd>
            <code>{data.id}</code>
          </dd>
          {data.workflow_id ? (
            <>
              <dt>Workflow</dt>
              <dd>
                <WorkflowName id={data.workflow_id} /> · <code>{data.workflow_id}</code>
              </dd>
            </>
          ) : (
            <>
              <dt>Agente</dt>
              <dd>
                <AgentNames ids={[data.agent_id]} /> · <code>{data.agent_id}</code>
              </dd>
            </>
          )}
          <dt>Tentativas</dt>
          <dd>{data.attempts}</dd>
          <dt>Modelo (alias)</dt>
          <dd>{data.model_alias ?? "—"}</dd>
          <dt>Versão do prompt</dt>
          <dd>{data.prompt_version ?? "—"}</dd>
          <dt>Tokens</dt>
          <dd>{data.usage ? `${data.usage.input_tokens} de entrada, ${data.usage.output_tokens} de saída` : "—"}</dd>
          <dt>Começou em</dt>
          <dd>
            <Time value={data.started_at} />
          </dd>
        </dl>
      </details>
    </>
  );
}

function CancelButton({ runId }: { runId: string }) {
  const cancel = useCancelRun(runId);
  return (
    <div className="stack">
      <button type="button" className="button secondary" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
        Cancelar execução
      </button>
      {cancel.isError && <ErrorNotice title="Não foi possível cancelar" error={cancel.error} />}
    </div>
  );
}

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** O que a geração leu do Confluence, pelo evento do nó load_context: as páginas usadas, as
 * cortadas pelo limite de texto e as ignoradas, com o motivo. */
function ContextRead({ events }: { events: RunEvent[] }) {
  const context = readContext(events);
  if (!context) return null;
  const cut = new Set(context.truncated);
  return (
    <section aria-labelledby="contexto" className="section">
      <h2 id="contexto">Contexto lido</h2>
      <p>
        {context.pages.length + context.skipped.length === 0
          ? "Nenhuma página do Confluence ligada à issue: o agente usou só a issue."
          : `${count(context.pages.length, "página do Confluence usada", "páginas do Confluence usadas")}, com ${count(context.chars, "caractere", "caracteres")} de texto; ${count(context.skipped.length, "ignorada", "ignoradas")}.`}
      </p>
      {context.pages.length > 0 && (
        <ul className="list" aria-label="Páginas usadas">
          {context.pages.map((page) => (
            <li key={page}>
              Página <code>{page}</code>
              {cut.has(page) && " · cortada pelo limite de texto"}
            </li>
          ))}
        </ul>
      )}
      {context.skipped.length > 0 && (
        <ul className="list" aria-label="Páginas ignoradas">
          {context.skipped.map((item) => (
            <li key={item.ref}>
              <code>{item.ref}</code>: {SKIP_REASON[item.reason] ?? item.reason}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Timeline({ events, steps }: { events: RunEvent[]; steps: RunDetail["steps"] }) {
  if (!events.length) return <p className="muted">Nenhum evento ainda.</p>;
  return (
    <ol className="timeline">
      {events.map((event) => (
        <li key={event.id}>
          <Time value={event.at} /> · <strong>{runEventLabel(event, steps)}</strong>
          {event.node && <> · {NODE[event.node] ?? event.node}</>}
          {Object.entries(event.detail).map(([key, value]) => (
            <span key={key} className="muted small">
              {" "}
              · {key}: {String(value)}
            </span>
          ))}
        </li>
      ))}
    </ol>
  );
}

function FindingCard({
  run,
  finding,
  mandate,
  feedback,
  proposes,
}: {
  run: RunDetail;
  finding: Finding;
  mandate: MandateRecord | undefined;
  feedback: FindingFeedback | undefined;
  /** O agente da execução oferece propor correção (`proposals` no TOML dele). */
  proposes: boolean;
}) {
  const headingId = `achado-${finding.mandate_id}`;
  const latest = run.proposals.filter((item) => item.mandate_id === finding.mandate_id).at(-1);
  const live = latest !== undefined && RUN_STATUS[latest.run_status].phase !== "final";
  return (
    <li className="card finding" aria-labelledby={headingId}>
      <h3 id={headingId}>
        <Link to={`/regras/${finding.mandate_id}`}>
          Regra {finding.mandate_id} v{finding.mandate_version}
        </Link>
        {mandate?.version === finding.mandate_version && <span className="muted"> · {mandate.body.title}</span>}
        {mandate && mandate.version !== finding.mandate_version && (
          <span className="muted"> · em vigor agora: v{mandate.version}</span>
        )}
      </h3>
      <p>
        <VerdictBadge verdict={finding.status} />
        {mandate?.body.severity && <span className="muted small"> · {SEVERITY[mandate.body.severity]}</span>}
        {finding.reason && <span className="muted"> · {REASON[finding.reason]}</span>}
      </p>
      <p className="prewrap">{finding.rationale}</p>
      {finding.evidence && finding.evidence.length > 0 && (
        <div className="evidence">
          <h4>Evidência</h4>
          {finding.evidence.map((evidence, index) => (
            <EvidenceView key={index} evidence={evidence} snapshot={run.snapshot} />
          ))}
        </div>
      )}
      <FeedbackControls run={run} finding={finding} feedback={feedback} />
      {latest && <FindingProposalLink request={latest} />}
      {proposes && run.status === "succeeded" && finding.status === "fail" && !live && (
        <ProposeButton runId={run.id} mandateId={finding.mandate_id} />
      )}
    </li>
  );
}

/** O último pedido de proposta do achado: a proposta, se o run já a abriu, ou o run que a prepara. */
function FindingProposalLink({ request }: { request: FindingProposal }) {
  const rule = `para a regra ${request.mandate_id}`;
  if (request.proposal_id && request.status) {
    return (
      <p>
        Proposta de correção: <ProposalStatusBadge kind="field_update" status={request.status} />{" "}
        <Link to={`/propostas/${request.proposal_id}`} aria-label={`Ver a proposta ${rule}`}>
          Ver a proposta
        </Link>
      </p>
    );
  }
  return (
    <p>
      Pedido de proposta de correção: <RunStatusBadge status={request.run_status} />{" "}
      <Link to={`/execucoes/${request.run_id}`} aria-label={`Ver a execução da proposta ${rule}`}>
        Ver a execução da proposta
      </Link>
    </p>
  );
}

/** Pede ao agente um novo texto para o campo que falhou e abre a execução da proposta. */
function ProposeButton({ runId, mandateId }: { runId: string; mandateId: string }) {
  const request = useRequestProposal(runId);
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();

  function propose() {
    request.mutate(
      { mandateId, idempotencyKey: keyFor({ runId, mandateId }) },
      { onSuccess: ({ data }) => navigate(`/execucoes/${data.run_id}`) },
    );
  }

  return (
    <div className="feedback stack">
      <div className="actions">
        <button
          type="button"
          className="button"
          aria-label={`Propor correção para a regra ${mandateId}`}
          onClick={propose}
          disabled={request.isPending}
        >
          {request.isPending ? "Pedindo…" : "Propor correção"}
        </button>
      </div>
      {request.isError && <ErrorNotice title="A proposta não foi pedida" error={request.error} />}
    </div>
  );
}

function EvidenceView({ evidence, snapshot }: { evidence: Evidence; snapshot: IssueSnapshot | null }) {
  if (evidence.kind === "absent") {
    return (
      <p>
        <strong>{fieldLabel(evidence.field)}</strong>: ausente ou vazio na issue.
      </p>
    );
  }
  const text = snapshot?.fields[evidence.field] ?? null;
  const segments = text ? highlight(text, evidence.excerpt) : null;
  return (
    <figure className="quote">
      <figcaption>
        <strong>{fieldLabel(evidence.field)}</strong>
        {!segments && <span className="muted small"> · trecho citado (não localizado no snapshot)</span>}
      </figcaption>
      <blockquote className="prewrap">
        {segments
          ? segments.map((segment, index) => (segment.mark ? <mark key={index}>{segment.text}</mark> : segment.text))
          : evidence.excerpt}
      </blockquote>
    </figure>
  );
}

function FeedbackControls({
  run,
  finding,
  feedback,
}: {
  run: RunDetail;
  finding: Finding;
  feedback: FindingFeedback | undefined;
}) {
  const agree = useGiveFeedback(run.id);
  const [disagreeing, setDisagreeing] = useState(false);
  if (feedback) return <FeedbackGiven feedback={feedback} />;
  if (run.status !== "succeeded") return null;
  return (
    <div className="feedback">
      <div className="actions">
        <button
          type="button"
          className="button secondary"
          aria-label={`Concordo com o achado da regra ${finding.mandate_id}`}
          onClick={() => agree.mutate({ mandateId: finding.mandate_id, body: { agree: true, comment: "" } })}
          disabled={agree.isPending}
        >
          Concordo
        </button>
        <button
          type="button"
          className="button secondary"
          aria-label={`Discordo do achado da regra ${finding.mandate_id}`}
          onClick={() => setDisagreeing(true)}
        >
          Discordo
        </button>
      </div>
      {agree.isError && <ErrorNotice title="O feedback não foi registrado" error={agree.error} />}
      <Dialog
        open={disagreeing}
        title={`Discordar do achado da regra ${finding.mandate_id}`}
        onClose={() => setDisagreeing(false)}
      >
        <DisagreeForm run={run} finding={finding} onDone={() => setDisagreeing(false)} />
      </Dialog>
    </div>
  );
}

function FeedbackGiven({ feedback }: { feedback: FindingFeedback }) {
  if (feedback.agree) return <p className="feedback-given">Você concordou com este achado.</p>;
  return (
    <p className="feedback-given">
      Você discordou deste achado
      {feedback.verdict && <> (veredito correto: {VERDICT[feedback.verdict].label})</>}.
      {feedback.case_id && (
        <>
          {" "}
          <Link to={`/casos/${feedback.case_id}`}>Caso proposto {feedback.case_id}</Link>
          {feedback.suite_id && <> no gabarito {feedback.suite_id}</>}.
        </>
      )}
    </p>
  );
}

function DisagreeForm({ run, finding, onDone }: { run: RunDetail; finding: Finding; onDone: () => void }) {
  const suites = useSuites();
  const give = useGiveFeedback(run.id);
  const eligible = (suites.data ?? []).filter(
    (suite) =>
      suite.agent_id === run.agent_id && suite.status !== "archived" && suite.mandate_ids.includes(finding.mandate_id),
  );
  const [chosen, setChosen] = useState("");
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [comment, setComment] = useState("");
  const suiteId = chosen || eligible[0]?.id || "";

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!verdict) return;
    give.mutate(
      {
        mandateId: finding.mandate_id,
        body: { agree: false, verdict, comment: comment.trim(), suite_id: suiteId },
      },
      { onSuccess: onDone },
    );
  }

  if (suites.isPending) return <Loading />;
  if (suites.isError) return <ErrorNotice error={suites.error} />;
  return (
    <form className="stack" onSubmit={submit}>
      <p>
        O agente disse <VerdictBadge verdict={finding.status} /> para a regra {finding.mandate_id}. Diga qual é o
        veredito correto e por quê.
      </p>
      {eligible.length === 0 ? (
        <Notice tone="warn">
          Nenhum gabarito do agente cobre a regra {finding.mandate_id}. Peça a um owner para incluir a regra em um
          gabarito.
        </Notice>
      ) : (
        <SelectField label="Gabarito" value={suiteId} onChange={(event) => setChosen(event.target.value)} required>
          {eligible.map((suite) => (
            <option key={suite.id} value={suite.id}>
              {suite.name}
            </option>
          ))}
        </SelectField>
      )}
      <RadioGroup
        legend="Veredito correto"
        name={`veredito-${finding.mandate_id}`}
        options={VERDICTS.map((value) => ({ value, label: VERDICT[value].label }))}
        value={verdict}
        onChange={setVerdict}
        required
      />
      <TextArea
        label="Comentário"
        hint="Vira a justificativa do seu rótulo no caso proposto."
        value={comment}
        onChange={(event) => setComment(event.target.value)}
        maxLength={4000}
        required
      />
      <Notice tone="warn">
        <strong>Compartilhamento.</strong> Ao enviar, o snapshot da issue {run.issue_key}, com todos os campos lidos
        do Jira, vira um caso proposto no gabarito e fica visível a todos os arquitetos.
      </Notice>
      {give.isError && <ErrorNotice title="A discordância não foi registrada" error={give.error} />}
      <div className="actions">
        <button
          type="submit"
          className="button"
          disabled={!suiteId || !verdict || !comment.trim() || give.isPending}
        >
          Enviar discordância
        </button>
        <button type="button" className="button secondary" onClick={onDone}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
