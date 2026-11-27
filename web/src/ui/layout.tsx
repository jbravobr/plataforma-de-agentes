import { useEffect, type ReactNode } from "react";
import { NavLink } from "react-router";
import { formatDateTime } from "../domain/format";

export function usePageTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} · Plataforma de agentes`;
  }, [title]);
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </header>
  );
}

export function Time({ value }: { value: string | null | undefined }) {
  return value ? <time dateTime={value}>{formatDateTime(value)}</time> : <span>—</span>;
}

export function Tabs({ label, items }: { label: string; items: { to: string; label: string; end?: boolean }[] }) {
  return (
    <nav aria-label={label} className="tabs">
      {items.map((item) => (
        <NavLink key={item.to} to={item.to} end={item.end}>
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}

/** Lista de subjects (owners, autores): não há rota de nome, então o subject é a identidade. */
export function Subjects({ values }: { values: string[] }) {
  return (
    <>
      {values.map((value, index) => (
        <span key={value}>
          {index > 0 && ", "}
          <code>{value}</code>
        </span>
      ))}
    </>
  );
}

export function LoadMore({
  hasMore,
  loading,
  onClick,
}: {
  hasMore: boolean;
  loading: boolean;
  onClick: () => void;
}) {
  if (!hasMore) return null;
  return (
    <button type="button" className="button secondary" onClick={onClick} disabled={loading}>
      {loading ? "Carregando…" : "Carregar mais"}
    </button>
  );
}
