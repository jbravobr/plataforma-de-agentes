import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { isApiError } from "../api/errors";
import { useJiraConnect, useJiraConnection, useJiraDisconnect } from "../api/queries";
import { JIRA_STATUS, jiraReturn } from "../domain/vocab";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";

export function JiraPage() {
  usePageTitle("Conectar Jira");
  const [params, setParams] = useSearchParams();
  const [returned] = useState(() => jiraReturn(params));
  const connection = useJiraConnection();
  const connect = useJiraConnect();
  const disconnect = useJiraDisconnect();

  useEffect(() => {
    if (returned) setParams({}, { replace: true });
  }, [returned, setParams]);

  function start() {
    connect.mutate(undefined, { onSuccess: ({ authorization_url }) => window.location.assign(authorization_url) });
  }

  return (
    <>
      <PageHeader
        title="Conectar Jira"
        subtitle="A plataforma lê as issues com a sua permissão no Jira (escopo read:jira-work) e não escreve nada."
      />
      {returned && (
        <Notice tone={returned.tone}>
          <p>{returned.message}</p>
          {returned.tone !== "ok" && (
            <p className="small muted">
              Código <code>{returned.code}</code>
            </p>
          )}
        </Notice>
      )}
      {connection.isPending && <Loading />}
      {connection.isError && <ErrorNotice title="Não foi possível ler a conexão com o Jira" error={connection.error} />}
      {connection.data && (
        <div className="card stack narrow">
          <p>
            Status: <Badge tone={JIRA_STATUS[connection.data.status].tone}>{JIRA_STATUS[connection.data.status].label}</Badge>
          </p>
          {connection.data.status === "needs_reconnect" && (
            <Notice tone="warn">
              O Jira recusou a renovação do seu acesso. Reconecte para voltar a executar avaliações.
            </Notice>
          )}
          {connection.data.status !== "not_connected" && (
            <dl className="facts">
              <dt>Conta Atlassian</dt>
              <dd>
                <code>{connection.data.account_id ?? "—"}</code>
              </dd>
              <dt>Site (cloud id)</dt>
              <dd>
                <code>{connection.data.cloud_id ?? "—"}</code>
              </dd>
              <dt>Atualizada em</dt>
              <dd>
                <Time value={connection.data.updated_at} />
              </dd>
            </dl>
          )}
          <div className="actions">
            {connection.data.status === "not_connected" && (
              <button type="button" className="button" onClick={start} disabled={connect.isPending}>
                Conectar o Jira
              </button>
            )}
            {connection.data.status === "needs_reconnect" && (
              <button type="button" className="button" onClick={start} disabled={connect.isPending}>
                Reconectar o Jira
              </button>
            )}
            {connection.data.status !== "not_connected" && (
              <button
                type="button"
                className="button secondary"
                onClick={() => disconnect.mutate()}
                disabled={disconnect.isPending}
              >
                Desconectar
              </button>
            )}
          </div>
          {connect.isError &&
            (isApiError(connect.error, "jira_oauth_not_configured") ? (
              <Notice tone="warn">
                Este servidor não tem o app OAuth da Atlassian configurado, então ainda não dá para conectar o Jira.
                Avise quem opera a plataforma (código <code>jira_oauth_not_configured</code>).
              </Notice>
            ) : (
              <ErrorNotice title="Não foi possível iniciar a conexão" error={connect.error} />
            ))}
          {disconnect.isError && <ErrorNotice title="Não foi possível desconectar" error={disconnect.error} />}
        </div>
      )}
    </>
  );
}
