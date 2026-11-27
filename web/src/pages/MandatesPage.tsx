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
        {(mandates.data ?? []).map((mandate) => (
          <li key={mandate.id} id={mandate.id} className="card" aria-labelledby={`titulo-${mandate.id}`}>
            <h2 id={`titulo-${mandate.id}`}>
              {mandate.id} v{mandate.version} · {mandate.title}
            </h2>
            <p>
              <Badge tone={MANDATE_STATUS[mandate.status].tone}>{MANDATE_STATUS[mandate.status].label}</Badge>{" "}
              <Badge tone={mandate.severity === "mandatory" ? "warn" : "neutral"}>{SEVERITY[mandate.severity]}</Badge>
              {mandate.example && <span className="muted small"> · exemplo da especificação</span>}
            </p>
            <p className="prewrap">{mandate.text}</p>
            <dl className="facts">
              <dt>Escopo</dt>
              <dd>
                Projetos {mandate.scope.projects?.join(", ") || "todos"} · tipos{" "}
                {mandate.scope.issue_types?.join(", ") || "todos"}
              </dd>
              <dt>Campos usados</dt>
              <dd>{mandate.fields.map(fieldLabel).join(", ") || "—"}</dd>
              <dt>Vigência</dt>
              <dd>
                desde {mandate.valid_from}
                {mandate.valid_to && ` até ${mandate.valid_to}`}
              </dd>
              <dt>Responsável</dt>
              <dd>
                <code>{mandate.owner}</code>
              </dd>
              <dt>Fonte</dt>
              <dd className="break">{mandate.source}</dd>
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
