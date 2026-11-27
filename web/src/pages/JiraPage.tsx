import { isApiError } from "../api/errors";
import { useJiraConnect, useJiraConnection, useJiraDisconnect } from "../api/queries";
import { JIRA_STATUS } from "../domain/vocab";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, Notice } from "../ui/status";

export function JiraPage() {
  usePageTitle("Conectar Jira");
  const connection = useJiraConnection();
  const connect = useJiraConnect();
  const disconnect = useJiraDisconnect();

  function start() {
    connect.mutate(undefined, { onSuccess: ({ authorization_url }) => window.location.assign(authorization_url) });
  }

  return (
    <>
      <PageHeader
        title="Conectar Jira"
        subtitle="A plataforma lê as issues com a sua permissão no Jira (escopo read:jira-work) e não escreve nada."
      />
      {connection.isPending && <Loading />}
      {connection.isError &&
        (isApiError(connection.error, "not_implemented") ? (
          <Notice tone="warn">
            <p className="notice-title">A conexão com o Jira ainda não está disponível neste servidor.</p>
            <p>
              A API respondeu <code>not_implemented</code> (request_id <code>{connection.error.requestId}</code>). As
              execuções usam o acesso ao Jira configurado no servidor até a conexão por OAuth chegar.
            </p>
          </Notice>
        ) : (
          <ErrorNotice title="Não foi possível ler a conexão com o Jira" error={connection.error} />
        ))}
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
          {connect.isError && <ErrorNotice title="Não foi possível iniciar a conexão" error={connect.error} />}
          {disconnect.isError && <ErrorNotice title="Não foi possível desconectar" error={disconnect.error} />}
        </div>
      )}
    </>
  );
}
