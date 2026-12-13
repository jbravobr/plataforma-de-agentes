import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { isApiError } from "../api/errors";
import {
  useApproveBuilder,
  useBuilderInfo,
  useBuilderRequest,
  useBuilderRequests,
  useSayToBuilder,
  useStartBuilder,
} from "../api/queries";
import type { BuilderDraft, BuilderRequestView, GitHubLink } from "../api/types";
import {
  BUILDER_ERROR,
  BUILDER_STATUS,
  LINK_STATE,
  RECOMMENDATION,
  canApprove,
  canTalk,
  fileDiffs,
} from "../domain/builder";
import { useIdempotencyKey } from "../domain/idempotency";
import { DiffLines } from "../ui/DiffLines";
import { TextArea } from "../ui/fields";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";

const SHORT = 12;
const REFUSED: Partial<Record<string, string>> = {
  diff_mismatch: "O rascunho mudou desde que a página carregou. Recarregue e confira de novo antes de aprovar.",
  not_approvable: "Este rascunho não pode ser aprovado.",
  invalid_transition: "O pedido já não aceita esta ação. Recarregue a página.",
  conversation_changed: "Outra mensagem entrou na conversa. Recarregue a página.",
  builder_unavailable: "O Construtor está indisponível neste ambiente.",
  secret_in_message: "Tire o segredo da mensagem: o Construtor não guarda nem envia token, chave ou senha.",
};

function StatusBadge({ request }: { request: Pick<BuilderRequestView, "status"> }) {
  const term = BUILDER_STATUS[request.status];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

function LinkBadge({ link }: { link: GitHubLink }) {
  const term = LINK_STATE[link.state];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

function Opened({ link }: { link: GitHubLink }) {
  const what = link.kind === "pull_request" ? `PR #${link.number}` : `Issue #${link.number}`;
  return (
    <>
      <a href={link.url} target="_blank" rel="noreferrer">
        {what}
      </a>{" "}
      <LinkBadge link={link} />
    </>
  );
}

/** Pedir ao Builder e ver os pedidos anteriores. */
export function BuilderPage() {
  usePageTitle("Construtor");
  const info = useBuilderInfo();
  const requests = useBuilderRequests();
  const start = useStartBuilder();
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();
  const [message, setMessage] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = message.trim();
    start.mutate(
      { message: text, idempotencyKey: keyFor(text) },
      { onSuccess: (request) => navigate(`/builder/${request.id}`) },
    );
  }

  if (info.isPending) return <Loading />;
  if (info.isError) return <ErrorNotice error={info.error} />;
  return (
    <>
      <PageHeader
        title="Construtor"
        subtitle="Descreva o fluxo ou o agente que você quer. O Construtor recomenda a mudança em TOML, valida, mostra as diferenças e, depois da sua aprovação, abre o Pull Request. A plataforma nunca faz merge."
      />
      {info.data.available ? (
        <p className="muted">
          PRs em <code>{info.data.repo}</code> sobre <code>{info.data.base_branch}</code>.
        </p>
      ) : (
        <Notice tone="warn">O Construtor está indisponível: {info.data.reason}.</Notice>
      )}
      <form className="card stack narrow" onSubmit={submit}>
        <TextArea
          label="O que você quer?"
          hint="Exemplo: quero um fluxo que gere só ADR e diagramas para Epics."
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          maxLength={4000}
          required
        />
        {start.isError && (
          <ErrorNotice
            title={(isApiError(start.error) && REFUSED[start.error.code]) || "O Construtor não respondeu"}
            error={start.error}
          />
        )}
        <button type="submit" className="button" disabled={!info.data.available || !message.trim() || start.isPending}>
          {start.isPending ? "O Construtor está pensando…" : "Pedir ao Construtor"}
        </button>
      </form>

      <section aria-labelledby="pedidos" className="section">
        <h2 id="pedidos">Seus pedidos</h2>
        {requests.isPending && <Loading />}
        {requests.isError && <ErrorNotice error={requests.error} />}
        {requests.data && !requests.data.length && <p className="empty">Nenhum pedido ainda. Descreva acima o fluxo ou o agente que você quer, em português.</p>}
        {requests.data && requests.data.length > 0 && (
          <table>
            <thead>
              <tr>
                <th scope="col">Pedido</th>
                <th scope="col">Situação</th>
                <th scope="col">No GitHub</th>
                <th scope="col">Atualizado</th>
              </tr>
            </thead>
            <tbody>
              {requests.data.map((item) => (
                <tr key={item.id}>
                  <td>
                    <Link to={`/builder/${item.id}`}>{item.title}</Link>
                  </td>
                  <td>
                    <StatusBadge request={item} />
                  </td>
                  <td>{item.link ? <Opened link={item.link} /> : "—"}</td>
                  <td>
                    <Time value={item.updated_at} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}

/** Um pedido: a conversa, a recomendação, a validação, o diff, a aprovação e o PR ou a issue. */
export function BuilderRequestPage() {
  const { requestId = "" } = useParams();
  const request = useBuilderRequest(requestId);
  const title = request.data?.draft?.title ?? "Pedido ao Construtor";
  usePageTitle(title);

  if (request.isPending) return <Loading />;
  if (request.isError) return <ErrorNotice title="Não foi possível abrir o pedido" error={request.error} />;
  const data = request.data;
  const term = BUILDER_STATUS[data.status];
  return (
    <>
      <PageHeader
        title={title}
        subtitle={
          <>
            Pedido em <Time value={data.created_at} /> · <Link to="/builder">Todos os pedidos</Link>
          </>
        }
      />
      <dl className="facts">
        <dt>Situação</dt>
        <dd aria-live="polite">
          <StatusBadge request={data} />
        </dd>
        {data.link && (
          <>
            <dt>{data.link.kind === "pull_request" ? "Pull Request" : "Issue"}</dt>
            <dd>
              <Opened link={data.link} /> <span className="small muted">· lido em <Time value={data.link.checked_at} /></span>
            </dd>
          </>
        )}
      </dl>
      <Notice tone={term.tone}>
        <p>{term.explain}</p>
        {data.error_code && (
          <p>
            {BUILDER_ERROR[data.error_code] ?? data.error_code}{" "}
            <span className="small muted">(código <code>{data.error_code}</code>)</span>
          </p>
        )}
      </Notice>
      {data.link && (
        <p>
          <button type="button" className="button secondary" onClick={() => request.refetch()} disabled={request.isFetching}>
            {request.isFetching ? "Lendo o GitHub…" : "Atualizar o estado no GitHub"}
          </button>
        </p>
      )}
      <Conversation request={data} />
      {data.draft && <DraftSections request={data} draft={data.draft} />}
    </>
  );
}

function Conversation({ request }: { request: BuilderRequestView }) {
  const say = useSayToBuilder(request.id);
  const [message, setMessage] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    say.mutate(message.trim(), { onSuccess: () => setMessage("") });
  }

  return (
    <section aria-labelledby="conversa" className="section">
      <h2 id="conversa">Conversa</h2>
      <ol className="list conversation" aria-label="Mensagens">
        {request.messages.map((message, index) => (
          <li key={index} className={`message message-${message.role}`}>
            <p className="small muted">
              {message.role === "person" ? "Você" : "Construtor"} · <Time value={message.at} />
            </p>
            <p className="prewrap">{message.text}</p>
          </li>
        ))}
      </ol>
      {canTalk(request) && (
        <form className="stack narrow" onSubmit={submit}>
          <TextArea
            label="Responder ao Construtor"
            hint="Uma mensagem nova refaz o rascunho sobre a ponta atual do branch base."
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            maxLength={4000}
            rows={2}
            required
          />
          {say.isError && (
            <ErrorNotice
              title={(isApiError(say.error) && REFUSED[say.error.code]) || "O Construtor não respondeu"}
              error={say.error}
            />
          )}
          <button type="submit" className="button secondary" disabled={!message.trim() || say.isPending}>
            {say.isPending ? "O Construtor está pensando…" : "Enviar"}
          </button>
        </form>
      )}
    </section>
  );
}

function DraftSections({ request, draft }: { request: BuilderRequestView; draft: BuilderDraft }) {
  return (
    <>
      <section aria-labelledby="recomendacao" className="section">
        <h2 id="recomendacao">Recomendação</h2>
        {draft.recommendation ? (
          <>
            <p>
              <strong>{RECOMMENDATION[draft.recommendation]}</strong>
            </p>
            {draft.message && <p className="prewrap">{draft.message}</p>}
          </>
        ) : (
          <p className="muted">A resposta do assistente foi recusada; nada dela foi guardado.</p>
        )}
        {draft.missing_skill && (
          <dl className="facts">
            <dt>Habilidade proposta</dt>
            <dd>
              <code>{draft.missing_skill.id}</code>
            </dd>
            <dt>Propósito</dt>
            <dd>{draft.missing_skill.purpose}</dd>
            <dt>Efeito</dt>
            <dd>
              <code>{draft.missing_skill.effect}</code>
            </dd>
            <dt>Contrato</dt>
            <dd>{draft.missing_skill.contract}</dd>
          </dl>
        )}
      </section>
      <Validation draft={draft} />
      {draft.diff && <DiffSection draft={draft} />}
      {canApprove(request) && <Approval request={request} draft={draft} />}
      {request.approved_at && (
        <p className="small muted">
          Aprovado em <Time value={request.approved_at} /> por {request.approved_by?.display_name}, código{" "}
          <code title={request.approved_hash ?? ""}>{request.approved_hash?.slice(0, SHORT)}</code>
        </p>
      )}
    </>
  );
}

function Validation({ draft }: { draft: BuilderDraft }) {
  const checked = draft.files.length > 0;
  return (
    <section aria-labelledby="validacao" className="section">
      <h2 id="validacao">Validação</h2>
      {draft.refused.length > 0 && (
        <Notice tone="bad">
          <p className="notice-title">A plataforma recusou a resposta do assistente</p>
          <ul>
            {draft.refused.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </Notice>
      )}
      {draft.problems.length > 0 && (
        <Notice tone="bad">
          <p className="notice-title">agents check e workflows check acharam problemas</p>
          <ul>
            {draft.problems.map((problem) => (
              <li key={problem}>
                <code>{problem}</code>
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {checked && !draft.problems.length && (
        <Notice tone="ok">
          <code>agents check</code> e <code>workflows check</code> sem problemas com os arquivos sobre o commit-base{" "}
          <code>{draft.base_sha?.slice(0, SHORT)}</code>.
        </Notice>
      )}
      {!checked && !draft.refused.length && <p className="muted">Nenhum arquivo para validar.</p>}
    </section>
  );
}

function DiffSection({ draft }: { draft: BuilderDraft }) {
  return (
    <section aria-labelledby="diff" className="section">
      <h2 id="diff">Diferenças contra o commit-base</h2>
      <p className="muted">
        Base <code>{draft.base_sha?.slice(0, SHORT)}</code>
        {draft.branch && (
          <>
            {" "}
            · a branch <code>{draft.branch}</code> nasce na aprovação
          </>
        )}
      </p>
      {fileDiffs(draft.diff).map((file) => (
        <article key={file.path} className="card stack" aria-label={file.path}>
          <h3>
            <code>{file.path}</code> {file.created && <Badge tone="info">novo</Badge>}
          </h3>
          <DiffLines diff={file.lines} />
        </article>
      ))}
    </section>
  );
}

function Approval({ request, draft }: { request: BuilderRequestView; draft: BuilderDraft }) {
  const approve = useApproveBuilder(request.id);
  const hash = draft.payload_hash ?? "";
  const issue = draft.target === "issue";
  return (
    <section aria-labelledby="aprovacao" className="section card stack">
      <h2 id="aprovacao">Aprovação</h2>
      <p>
        Aprovar vale só para {issue ? "esta solicitação" : "estas diferenças sobre este commit-base"} (código{" "}
        <code title={hash}>{hash.slice(0, SHORT)}</code>).{" "}
        {issue
          ? "A plataforma abre a solicitação de implementação (issue) no GitHub."
          : "A plataforma cria a branch e abre o Pull Request; a revisão e o merge ficam no GitHub."}
      </p>
      {approve.isError && (
        <ErrorNotice
          title={(isApiError(approve.error) && REFUSED[approve.error.code]) || "A aprovação não foi registrada"}
          error={approve.error}
        />
      )}
      <div className="actions">
        <button type="button" className="button" onClick={() => approve.mutate(hash)} disabled={approve.isPending}>
          {approve.isPending ? "Aprovando…" : issue ? "Aprovar e abrir a issue" : "Aprovar e abrir o PR"}
        </button>
      </div>
    </section>
  );
}
