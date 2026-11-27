import { Link } from "react-router";
import { useMandates } from "../api/queries";
import { fieldLabel, MANDATE_STATUS, SEVERITY } from "../domain/vocab";
import { PageHeader, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading } from "../ui/status";

export function MandatesPage() {
  usePageTitle("Regras");
  const mandates = useMandates();
  return (
    <>
      <PageHeader
        title="Regras"
        subtitle="Regras corporativas (Mandates) aprovadas, versionadas e citadas nas avaliações. Somente leitura."
      />
      {mandates.isPending && <Loading />}
      {mandates.isError && <ErrorNotice error={mandates.error} />}
      <ul className="cards">
        {(mandates.data ?? []).map(({ id, version, status, body, owners }) => (
          <li key={id} id={id} className="card" aria-labelledby={`titulo-${id}`}>
            <h2 id={`titulo-${id}`}>
              {id} v{version} · {body.title}
            </h2>
            <p>
              <Badge tone={MANDATE_STATUS[status].tone}>{MANDATE_STATUS[status].label}</Badge>{" "}
              {body.severity && (
                <Badge tone={body.severity === "mandatory" ? "warn" : "neutral"}>{SEVERITY[body.severity]}</Badge>
              )}
              {body.example && <span className="muted small"> · exemplo da especificação</span>}
            </p>
            <p className="prewrap">{body.text}</p>
            <dl className="facts">
              <dt>Escopo</dt>
              <dd>
                Projetos {body.scope?.projects?.join(", ") || "todos"} · tipos{" "}
                {body.scope?.issue_types?.join(", ") || "todos"}
              </dd>
              <dt>Campos usados</dt>
              <dd>{body.fields?.map(fieldLabel).join(", ") || "—"}</dd>
              <dt>Vigência</dt>
              <dd>
                {body.valid_from ? `desde ${body.valid_from}` : "—"}
                {body.valid_to && ` até ${body.valid_to}`}
              </dd>
              <dt>Owners</dt>
              <dd>
                <code>{owners.join(", ")}</code>
              </dd>
              <dt>Fonte</dt>
              <dd className="break">{body.source ?? "—"}</dd>
            </dl>
          </li>
        ))}
      </ul>
    </>
  );
}

export function NotFoundPage() {
  usePageTitle("Página não encontrada");
  return (
    <>
      <PageHeader title="Página não encontrada" />
      <p>
        <Link to="/">Voltar ao painel</Link>
      </p>
    </>
  );
}
