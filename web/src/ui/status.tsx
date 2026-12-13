import type { ReactNode } from "react";
import { Link } from "react-router";
import { ApiError } from "../api/errors";
import type { Verdict } from "../api/types";
import { ERROR_ACTION, ERROR_TERM, VERDICT, type Tone } from "../domain/vocab";
import { Time } from "./layout";

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const term = VERDICT[verdict];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

export function Loading({ label = "Carregando…" }: { label?: string }) {
  return (
    <p role="status" className="muted">
      {label}
    </p>
  );
}

/** Erro de uma chamada à API: mensagem, código estável e request_id para suporte. Um código de
 * ERROR_TERM tem o mesmo título e a mesma explicação em toda tela. */
export function ErrorNotice({ error, title = "Não deu certo" }: { error: unknown; title?: string }) {
  const apiError = error instanceof ApiError ? error : null;
  const action = apiError ? ERROR_ACTION[apiError.code] : undefined;
  const term = apiError ? ERROR_TERM[apiError.code] : undefined;
  const message = apiError?.message ?? (error instanceof Error ? error.message : String(error));
  return (
    <div role="alert" className="notice notice-bad">
      <p className="notice-title">{term?.title ?? title}</p>
      <p>{message}</p>
      {term?.explain && <p>{term.explain}</p>}
      {apiError && (
        <p className="small muted">
          Código do erro <code>{apiError.code}</code>, protocolo <code>{apiError.requestId}</code>
        </p>
      )}
      {action && (
        <p>
          <Link to={action.to}>{action.label}</Link>
        </p>
      )}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <div role="note" className={`notice notice-${tone}`}>
      {children}
    </div>
  );
}

/** Conteúdo que a retenção apagou: a data e, de quem chama, o que saiu e o que ficou. */
export function PurgedNotice({ at, children }: { at: string; children: ReactNode }) {
  return (
    <Notice>
      <p className="notice-title">
        Conteúdo expirado pela retenção em <Time value={at} />
      </p>
      <p>{children}</p>
    </Notice>
  );
}
