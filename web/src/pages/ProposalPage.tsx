import { useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { isApiError } from "../api/errors";
import { useApproveProposal, useJiraConnection, useMe, useProposal, useRejectProposal } from "../api/queries";
import type {
  FieldProposalDetail,
  Finding,
  PageProposalDetail,
  Person as PersonT,
  ProposalDetail,
  ProposalEvent,
  ProposalKind,
  ProposalStatus,
} from "../api/types";
import { lineDiff } from "../domain/diff";
import { artifactAgent, fileDataUrl, figures, type Figure } from "../domain/generation";
import { cannotApprove } from "../domain/roles";
import {
  ARTIFACT_FIELD,
  DECISION_CONFLICT,
  fieldLabel,
  verdictCounts,
  PROPOSAL_KIND,
  REASON,
  proposalError,
  proposalStatus,
} from "../domain/vocab";
import { Dialog } from "../ui/Dialog";
import { DiffLines, diffCounts } from "../ui/DiffLines";
import { MermaidDiagram } from "../ui/MermaidDiagram";
import { StorageView } from "../ui/StorageView";
import { TextArea } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice, PurgedNotice, VerdictBadge } from "../ui/status";
import { AgentNames } from "./RunAgentPage";

const SHORT_HASH = 12;

export function ProposalStatusBadge({ kind, status }: { kind: ProposalKind; status: ProposalStatus }) {
  const term = proposalStatus(kind, status);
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
  const term = proposalStatus(data.kind, data.status);
  const decisionError = approve.error ?? reject.error;
  const published = data.kind === "page_publish" && data.status === "applied" ? data.page_url : null;

  return (
    <>
      {data.kind === "page_publish" ? <PageFacts proposal={data} /> : <FieldFacts proposal={data} />}

      <Notice tone={term.tone}>
        <p>{term.explain}</p>
        {data.error_code && (
          <p>
            {proposalError(data.kind, data.error_code)}{" "}
            <span className="small muted">(código <code>{data.error_code}</code>)</span>
          </p>
        )}
        {published && (
          <p>
            <a href={published} target="_blank" rel="noreferrer">
              Ver a página publicada
            </a>
          </p>
        )}
      </Notice>

      {data.payload_purged_at && (
        <PurgedNotice at={data.payload_purged_at}>{PROPOSAL_KIND[data.kind].purged}</PurgedNotice>
      )}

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

      {data.kind === "page_publish" ? <PageContent proposal={data} /> : <FieldContent proposal={data} />}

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
        <Events kind={data.kind} events={data.events} />
      </section>

      {me.data?.id === data.requested_by.id &&
        (data.kind === "page_publish" ? (
          <p>
            <Link to={`/execucoes/${data.run_id}`}>Execução da geração</Link>
          </p>
        ) : (
          <p>
            <Link to={`/execucoes/${data.source_run_id}`}>Execução que encontrou o achado</Link> ·{" "}
            <Link to={`/execucoes/${data.run_id}`}>Execução da proposta</Link>
          </p>
        ))}
    </>
  );
}

function Requested({ proposal }: { proposal: ProposalDetail }) {
  return (
    <>
      Pedida em <Time value={proposal.created_at} /> por <Person person={proposal.requested_by} />
    </>
  );
}

function StatusAndHash({ proposal }: { proposal: ProposalDetail }) {
  return (
    <>
      <dt>Situação</dt>
      <dd aria-live="polite">
        <ProposalStatusBadge kind={proposal.kind} status={proposal.status} />
      </dd>
      <dt>Vence em</dt>
      <dd>
        <Time value={proposal.expires_at} />
      </dd>
      <dt>Código do conteúdo</dt>
      <dd>
        <code title={proposal.payload_hash}>{proposal.payload_hash.slice(0, SHORT_HASH)}</code>
      </dd>
    </>
  );
}

function FieldFacts({ proposal }: { proposal: FieldProposalDetail }) {
  return (
    <>
      <PageHeader title={`Proposta · ${proposal.payload.issue_key}`} subtitle={<Requested proposal={proposal} />} />
      <dl className="facts">
        <dt>Issue</dt>
        <dd>{proposal.payload.issue_key}</dd>
        <dt>Regra</dt>
        <dd>
          {proposal.mandate_id} v{proposal.mandate_version}
          {proposal.mandate && <span className="muted"> · {proposal.mandate.title}</span>}
        </dd>
        <dt>Campo</dt>
        <dd>{fieldLabel(proposal.field_name)}</dd>
        <StatusAndHash proposal={proposal} />
      </dl>
    </>
  );
}

function PageFacts({ proposal }: { proposal: PageProposalDetail }) {
  const { payload } = proposal;
  return (
    <>
      <PageHeader
        title={`Proposta · ${payload.issue_key}`}
        subtitle={
          <>
            {PROPOSAL_KIND.page_publish.label} · <Requested proposal={proposal} />
          </>
        }
      />
      <dl className="facts">
        <dt>Issue</dt>
        <dd>{payload.issue_key}</dd>
        <dt>Agente</dt>
        <dd>
          <AgentNames ids={[artifactAgent(payload.artifact_id)]} />
        </dd>
        <dt>Título da página</dt>
        <dd>{payload.title}</dd>
        <dt>Espaço</dt>
        <dd>
          <code>{payload.space_key}</code> <span className="muted">· sob a página {payload.parent_id}</span>
        </dd>
        <dt>Página</dt>
        <dd>
          {payload.base_version === null ? "Nova: a publicação cria a página." : `Existente, na versão ${payload.base_version}.`}
          {payload.base_version !== null && proposal.page_url && proposal.status !== "applied" && (
            <>
              {" "}
              <a href={proposal.page_url} target="_blank" rel="noreferrer">
                Abrir a página atual
              </a>
            </>
          )}
        </dd>
        <dt>Páginas lidas</dt>
        <dd>
          <SourcePages sources={payload.sources ?? []} />
        </dd>
        <StatusAndHash proposal={proposal} />
      </dl>
    </>
  );
}

/** As páginas do Confluence que entraram no texto proposto. Só vê esta tela quem lê cada uma. */
function SourcePages({ sources }: { sources: NonNullable<PageProposalDetail["payload"]["sources"]> }) {
  if (sources.length === 0) return <span className="muted">Nenhuma: o texto vem só da issue.</span>;
  return (
    <ul className="inline-list">
      {sources.map((source) => (
        <li key={source.page_id}>
          <a href={source.url} target="_blank" rel="noreferrer">
            {source.title}
          </a>
        </li>
      ))}
    </ul>
  );
}

function FieldContent({ proposal }: { proposal: FieldProposalDetail }) {
  if (proposal.payload_purged_at) {
    return (
      <section aria-labelledby="valor-proposto" className="section">
        <h2 id="valor-proposto">Valor proposto para o campo {fieldLabel(proposal.field_name)}</h2>
        <pre className="page-text prewrap">{proposal.payload.value}</pre>
      </section>
    );
  }
  return (
    <section aria-labelledby="diferencas" className="section">
      <h2 id="diferencas">O que muda no campo {fieldLabel(proposal.field_name)}</h2>
      <DiffView before={proposal.base_text} after={proposal.payload.value} />
    </section>
  );
}

/** A página proposta: o diff contra a página atual quando ela existe, o texto novo, os
 * diagramas e, logo acima da decisão, o que as regras acharam. */
function PageContent({ proposal }: { proposal: PageProposalDetail }) {
  const exists = proposal.base_text !== null;
  return (
    <>
      {exists && (
        <section aria-labelledby="diferencas" className="section">
          <h2 id="diferencas">O que muda na página</h2>
          <DiffView before={proposal.base_text} after={proposal.new_text} />
        </section>
      )}
      <section aria-labelledby="conteudo" className="section">
        <h2 id="conteudo">Conteúdo novo da página</h2>
        <p className="muted small">
          Prévia aproximada: os links mostram o destino entre parênteses, e os diagramas ficam na seção abaixo.
        </p>
        <StorageView body={proposal.payload.body} label="Prévia da página proposta" />
        <details>
          <summary>Ver como texto puro</summary>
          <pre className="page-text prewrap">{proposal.new_text}</pre>
        </details>
      </section>
      <Figures attachments={proposal.attachments} />
      {!!proposal.payload.orphan_attachments?.length && (
        <section aria-labelledby="anexos-antigos" className="section">
          <h2 id="anexos-antigos">Anexos antigos que ficam na página</h2>
          <p className="muted">
            A plataforma subiu estes anexos numa publicação anterior. Esta versão não os usa, e a plataforma não apaga
            anexos: quem quiser, apaga no Confluence.
          </p>
          <ul>
            {proposal.payload.orphan_attachments.map((name) => (
              <li key={name}>
                <code>{name}</code>
              </li>
            ))}
          </ul>
        </section>
      )}
      <RuleFindings proposal={proposal} />
    </>
  );
}

/** Cada figura com o Mermaid desenhado, o código ao lado e os arquivos para baixar. */
function Figures({ attachments }: { attachments: PageProposalDetail["attachments"] }) {
  const items = useMemo(() => figures(attachments), [attachments]);
  if (!items.length) return null;
  return (
    <section aria-labelledby="diagramas" className="section">
      <h2 id="diagramas">Diagramas e anexos</h2>
      <p className="muted">
        Cada diagrama é desenhado aqui a partir do Mermaid da proposta. O texto vem do modelo; a tela mostra o desenho
        como imagem e não executa nada dele.
      </p>
      <div className="stack">
        {items.map((figure, index) => (
          <FigureCard key={figure.name} figure={figure} id={`diagrama-${index}`} />
        ))}
      </div>
    </section>
  );
}

function FigureCard({ figure, id }: { figure: Figure; id: string }) {
  return (
    <article className="card figure" aria-labelledby={`${id}-titulo`}>
      <h3 id={`${id}-titulo`}>{figure.title}</h3>
      {figure.mermaid !== null && (
        <div className="figure-grid">
          <MermaidDiagram id={id} source={figure.mermaid} title={figure.title} />
          <figure className="figure-source">
            <figcaption className="small muted">Código Mermaid</figcaption>
            <pre>
              <code>{figure.mermaid}</code>
            </pre>
          </figure>
        </div>
      )}
      <p className="actions">
        <span>Baixar:</span>
        {figure.files.map((file) => (
          <a key={file.name} className="button secondary" href={fileDataUrl(file)} download={file.name}>
            {file.name}
          </a>
        ))}
      </p>
    </article>
  );
}

const ORDER: Record<Finding["status"], number> = { fail: 0, inconclusive: 1, pass: 2 };

/** O que as regras do agente acharam do artefato, fail primeiro e em destaque. Fail não
 * bloqueia a aprovação: quem aprova decide sabendo dele. */
function RuleFindings({ proposal }: { proposal: PageProposalDetail }) {
  const byId = new Map(proposal.mandates.map((mandate) => [mandate.id, mandate]));
  const sorted = [...proposal.findings].sort((a, b) => ORDER[a.status] - ORDER[b.status]);
  const failed = sorted.filter((finding) => finding.status === "fail").length;
  return (
    <section aria-labelledby="achados" className="section">
      <h2 id="achados">O que as regras acharam</h2>
      {!sorted.length && <p className="muted">Nenhuma regra do agente se aplica a este artefato.</p>}
      {failed > 0 && (
        <Notice tone="bad">
          <p className="notice-title">
            {failed === 1 ? "1 regra não atendida" : `${failed} regras não atendidas`}
          </p>
          <p>A publicação não é bloqueada. Aprove só se o que a regra pede não fizer falta aqui; senão, rejeite.</p>
        </Notice>
      )}
      <ul className="findings">
        {sorted.map((finding) => {
          const mandate = byId.get(finding.mandate_id);
          const headingId = `achado-${finding.mandate_id}`;
          return (
            <li key={finding.mandate_id} className={`card finding finding-${finding.status}`} aria-labelledby={headingId}>
              <h3 id={headingId}>
                Regra {finding.mandate_id} v{finding.mandate_version}
                {mandate && <span className="muted"> · {mandate.title}</span>}
              </h3>
              <p>
                <VerdictBadge verdict={finding.status} />
                {finding.reason && <span className="muted"> · {REASON[finding.reason]}</span>}
              </p>
              <p className="prewrap">{finding.rationale}</p>
              {finding.evidence?.map((evidence, index) =>
                evidence.kind === "absent" ? (
                  <p key={index}>
                    <strong>{ARTIFACT_FIELD[evidence.field] ?? evidence.field}</strong>: ausente ou vazio no artefato.
                  </p>
                ) : (
                  <figure key={index} className="quote">
                    <figcaption>
                      <strong>{ARTIFACT_FIELD[evidence.field] ?? evidence.field}</strong>
                    </figcaption>
                    <blockquote className="prewrap">{evidence.excerpt}</blockquote>
                  </figure>
                ),
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Person({ person }: { person: PersonT | null }) {
  const me = useMe();
  if (person === null) return <span>—</span>;
  return <span>{me.data?.id === person.id ? "você" : person.display_name}</span>;
}

/** Diff linha a linha do valor atual para o proposto. O texto vem do Jira, do Confluence e do
 * modelo. */
function DiffView({ before, after }: { before: string | null; after: string }) {
  const diff = useMemo(() => lineDiff(before, after), [before, after]);
  const { removed, added } = diffCounts(diff);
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
      <DiffLines diff={diff} />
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
  const blocked = cannotApprove(proposal.kind, connection.data);
  const terms = PROPOSAL_KIND[proposal.kind];

  function submit(event: FormEvent) {
    event.preventDefault();
    onReject(note.trim(), () => setOpen(false));
  }

  return (
    <section aria-labelledby="decisao" className="section card stack decision-bar">
      <h2 id="decisao">Decisão</h2>
      {"findings" in proposal && proposal.findings.length > 0 && (
        <p className="decision-summary">
          Regras: {verdictCounts(proposal.findings.map((finding) => finding.status))}.
        </p>
      )}
      <p>
        Aprovar vale só para o conteúdo acima (código <code>{proposal.payload_hash.slice(0, SHORT_HASH)}</code>).{" "}
        {terms.consequence}
      </p>
      {blocked && (
        <Notice tone="warn">
          {terms.missingScope} <Link to="/jira">Reconectar o Jira</Link> {terms.reconnectFor}.
        </Notice>
      )}
      <div className="actions">
        {!blocked && (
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

function Events({ kind, events }: { kind: ProposalKind; events: ProposalEvent[] }) {
  if (!events.length) return <p className="muted">Nenhum evento ainda.</p>;
  return (
    <ol className="timeline">
      {events.map((event) => (
        <li key={event.id}>
          <Time value={event.at} /> · <strong>{proposalStatus(kind, event.kind).label}</strong>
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
