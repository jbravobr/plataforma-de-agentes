import { useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { isApiError } from "../api/errors";
import { useApproveProposal, useJiraConnection, useMe, useProposal, useRejectProposal } from "../api/queries";
import type { Person as PersonT, ProposalDetail, ProposalEvent, ProposalStatus } from "../api/types";
import { lineDiff, type DiffKind } from "../domain/diff";
import { jiraReadOnly } from "../domain/roles";
import { DECISION_CONFLICT, PROPOSAL_ERROR, PROPOSAL_STATUS } from "../domain/vocab";
import { Dialog } from "../ui/Dialog";
import { TextArea } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";

const SHORT_HASH = 12;

export function ProposalStatusBadge({ status }: { status: ProposalStatus }) {
  const term = PROPOSAL_STATUS[status];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

export function ProposalPage() {
  const { proposalId = "" } = useParams();
  const proposal = useProposal(proposalId);
  const me = useMe();
  const approve = useApproveProposal(proposalId);
  const reject = useRejectProposal(proposalId);
  usePageTitle(proposal.data ? `Proposta ${proposal.data.payload.issue_key}` : "Proposta");

  if (proposal.isPending) return <Loading />;
  if (proposal.isError) return <ErrorNotice title="Não foi possível abrir a proposta" error={proposal.error} />;
  const data = proposal.data;
  const term = PROPOSAL_STATUS[data.status];
  const decisionError = approve.error ?? reject.error;

  return (
    <>
      <PageHeader
        title={`Proposta · ${data.payload.issue_key}`}
        subtitle={
          <>
            Pedida em <Time value={data.created_at} /> por <Person person={data.requested_by} />
          </>
        }
      />
      <dl className="facts">
        <dt>Issue</dt>
        <dd>{data.payload.issue_key}</dd>
        <dt>Regra</dt>
        <dd>
          {data.mandate_id} v{data.mandate_version}
          {data.mandate && <span className="muted"> · {data.mandate.title}</span>}
        </dd>
        <dt>Campo</dt>
        <dd>{data.field_name}</dd>
        <dt>Status</dt>
        <dd aria-live="polite">
          <ProposalStatusBadge status={data.status} />
        </dd>
        <dt>Vence em</dt>
        <dd>
          <Time value={data.expires_at} />
        </dd>
        <dt>Hash do conteúdo</dt>
        <dd>
          <code title={data.payload_hash}>{data.payload_hash.slice(0, SHORT_HASH)}</code>
        </dd>
      </dl>

      <Notice tone={term.tone}>
        <p>{term.explain}</p>
        {data.error_code && (
          <p>
            {PROPOSAL_ERROR[data.error_code]} <span className="small muted">(código <code>{data.error_code}</code>)</span>
          </p>
        )}
      </Notice>

      {decisionError && (
        <ErrorNotice
          title={(isApiError(decisionError) && DECISION_CONFLICT[decisionError.code]) || "A decisão não foi registrada"}
          error={decisionError}
        />
      )}

      <section aria-labelledby="justificativa" className="section">
        <h2 id="justificativa">Justificativa do agente</h2>
        <p className="prewrap">{data.rationale}</p>
      </section>

      <section aria-labelledby="diferencas" className="section">
        <h2 id="diferencas">O que muda no campo {data.field_name}</h2>
        <DiffView before={data.base_text} after={data.payload.value} />
      </section>

      {data.status === "pending" && (
        <Decision
          proposal={data}
          approving={approve.isPending}
          rejecting={reject.isPending}
          onApprove={() => {
            reject.reset();
            approve.mutate(data.payload_hash);
          }}
          onReject={(note, done) => {
            approve.reset();
            reject.mutate(note, { onSettled: done });
          }}
        />
      )}

      <DecisionRecord proposal={data} />

      <section aria-labelledby="historico" className="section">
        <h2 id="historico">Histórico</h2>
        <Events events={data.events} />
      </section>

      {me.data?.id === data.requested_by.id && (
        <p>
          <Link to={`/execucoes/${data.source_run_id}`}>Execução que encontrou o achado</Link> ·{" "}
          <Link to={`/execucoes/${data.run_id}`}>Execução da proposta</Link>
        </p>
      )}
    </>
  );
}

function Person({ person }: { person: PersonT | null }) {
  const me = useMe();
  if (person === null) return <span>—</span>;
  return <span>{me.data?.id === person.id ? "você" : person.display_name}</span>;
}

const DIFF_LINE: Record<DiffKind, { sign: string; label: string }> = {
  same: { sign: " ", label: "Sem mudança" },
  removed: { sign: "−", label: "Removida" },
  added: { sign: "+", label: "Adicionada" },
};

/** Diff linha a linha. O texto vem do Jira e do modelo: é sempre texto, nunca HTML. O tipo da
 * linha vai no marcador visível (− e +) e num rótulo para leitor de tela, não só na cor. */
function DiffView({ before, after }: { before: string | null; after: string }) {
  const diff = useMemo(() => lineDiff(before, after), [before, after]);
  const removed = diff.filter((line) => line.kind === "removed").length;
  const added = diff.filter((line) => line.kind === "added").length;
  return (
    <figure className="diff-figure">
      <figcaption>
        <p>
          {removed} {removed === 1 ? "linha removida" : "linhas removidas"} e {added}{" "}
          {added === 1 ? "linha adicionada" : "linhas adicionadas"}.
          {before === null && " O campo estava vazio quando a proposta foi aberta."}
        </p>
        <p className="small muted">
          Legenda: <span className="diff-sign">−</span> linha do valor atual que sai; <span className="diff-sign">+</span>{" "}
          linha do valor proposto que entra; sem marcador, linha que fica.
        </p>
      </figcaption>
      <ol className="diff" aria-label={`Diferenças: ${removed} removidas, ${added} adicionadas`}>
        {diff.map((line, index) => (
          <li key={index} className={`diff-line diff-${line.kind}`}>
            <span className="diff-sign" aria-hidden="true">
              {DIFF_LINE[line.kind].sign}
            </span>
            <span className="visually-hidden">{DIFF_LINE[line.kind].label}: </span>
            <span className="diff-text">{line.text || <span className="visually-hidden">(linha vazia)</span>}</span>
          </li>
        ))}
      </ol>
    </figure>
  );
}

function Decision({
  proposal,
  approving,
  rejecting,
  onApprove,
  onReject,
}: {
  proposal: ProposalDetail;
  approving: boolean;
  rejecting: boolean;
  onApprove: () => void;
  onReject: (note: string, done: () => void) => void;
}) {
  const connection = useJiraConnection();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const readOnly = jiraReadOnly(connection.data);

  function submit(event: FormEvent) {
    event.preventDefault();
    onReject(note.trim(), () => setOpen(false));
  }

  return (
    <section aria-labelledby="decisao" className="section card stack">
      <h2 id="decisao">Decisão</h2>
      <p>
        Aprovar vale só para o conteúdo acima (hash <code>{proposal.payload_hash.slice(0, SHORT_HASH)}</code>). A
        plataforma escreve no Jira com o seu acesso e só se o campo ainda estiver como estava na proposta.
      </p>
      {readOnly && (
        <Notice tone="warn">
          A sua conexão com o Jira só permite leitura, então você não pode aprovar.{" "}
          <Link to="/jira">Reconectar o Jira</Link> com permissão de escrita.
        </Notice>
      )}
      <div className="actions">
        {!readOnly && (
          <button type="button" className="button" onClick={onApprove} disabled={approving || rejecting}>
            {approving ? "Aprovando…" : "Aprovar"}
          </button>
        )}
        <button type="button" className="button secondary" onClick={() => setOpen(true)} disabled={approving}>
          Rejeitar
        </button>
      </div>
      <Dialog open={open} title="Rejeitar a proposta" onClose={() => setOpen(false)}>
        <form className="stack" onSubmit={submit}>
          <TextArea
            label="Nota"
            hint="Diga por que a proposta não serve. Fica registrada na proposta."
            value={note}
            onChange={(event) => setNote(event.target.value)}
            maxLength={4000}
            required
          />
          <div className="actions">
            <button type="submit" className="button" disabled={!note.trim() || rejecting}>
              {rejecting ? "Rejeitando…" : "Rejeitar proposta"}
            </button>
            <button type="button" className="button secondary" onClick={() => setOpen(false)}>
              Cancelar
            </button>
          </div>
        </form>
      </Dialog>
    </section>
  );
}

function DecisionRecord({ proposal }: { proposal: ProposalDetail }) {
  if (!proposal.decided_at) return null;
  return (
    <section aria-labelledby="decidida" className="section">
      <h2 id="decidida">Decisão registrada</h2>
      <dl className="facts">
        <dt>Por</dt>
        <dd>
          <Person person={proposal.decided_by} />
        </dd>
        <dt>Em</dt>
        <dd>
          <Time value={proposal.decided_at} />
        </dd>
        {proposal.decision_note && (
          <>
            <dt>Nota</dt>
            <dd className="prewrap">{proposal.decision_note}</dd>
          </>
        )}
        {proposal.applied_at && (
          <>
            <dt>Aplicada em</dt>
            <dd>
              <Time value={proposal.applied_at} />
            </dd>
          </>
        )}
      </dl>
    </section>
  );
}

function Events({ events }: { events: ProposalEvent[] }) {
  if (!events.length) return <p className="muted">Nenhum evento ainda.</p>;
  return (
    <ol className="timeline">
      {events.map((event) => (
        <li key={event.id}>
          <Time value={event.at} /> · <strong>{PROPOSAL_STATUS[event.kind].label}</strong>
          {event.actor && (
            <>
              {" "}
              · <Person person={event.actor} />
            </>
          )}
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
