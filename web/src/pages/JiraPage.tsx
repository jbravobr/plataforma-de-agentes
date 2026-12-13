import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { isApiError } from "../api/errors";
import { useJiraCallback, useJiraConnect, useJiraConnection, useJiraDisconnect } from "../api/queries";
import { cannotApprove, jiraReadOnly } from "../domain/roles";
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

  const readOnly = jiraReadOnly(connection.data);
  const cannotPublish = cannotApprove("page_publish", connection.data);

  function start() {
    connect.mutate(undefined, { onSuccess: ({ authorization_url }) => window.location.assign(authorization_url) });
  }

  return (
    <>
      <PageHeader
        title="Conectar Jira"
        subtitle="A plataforma lê as issues e as páginas do Confluence ligadas a elas com a sua permissão na Atlassian. Só escreve quando você aprova uma proposta, com o seu acesso: o campo no Jira, ou a página no Confluence e o comentário com o link na issue."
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
            Situação: <Badge tone={JIRA_STATUS[connection.data.status].tone}>{JIRA_STATUS[connection.data.status].label}</Badge>
          </p>
          {connection.data.status === "needs_reconnect" && (
            <Notice tone="warn">
              O Jira recusou a renovação do seu acesso. Reconecte para voltar a executar avaliações.
            </Notice>
          )}
          {readOnly && (
            <Notice tone="warn">
              A sua conexão só permite leitura. Reconecte para aprovar propostas: a Atlassian vai pedir a permissão de
              escrita.
            </Notice>
          )}
          {cannotPublish && (
            <Notice tone="warn">
              A sua conexão não permite publicar no Confluence. Reconecte para aprovar publicações de página: a Atlassian
              vai pedir as permissões do Confluence.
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
              <dt>Escrita no Jira</dt>
              <dd>{connection.data.can_write ? "Permitida" : "Não permitida"}</dd>
              <dt>Publicar no Confluence</dt>
              <dd>{connection.data.can_publish ? "Permitido" : "Não permitido"}</dd>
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
            {(connection.data.status === "needs_reconnect" || readOnly || cannotPublish) && (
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

/** Volta da Atlassian: `/jira/retorno?code=…&state=…`, ou `error` no lugar de `code`. Tira code e
 * state da URL e manda os dois com o token de quem está logado; a API recusa o state de outra
 * pessoa. Depois segue para /jira com o resultado. */
export function JiraReturnPage() {
  usePageTitle("Conectar Jira");
  const [params] = useSearchParams();
  const complete = useJiraCallback();
  const navigate = useNavigate();
  const sent = useRef(false);

  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    window.history.replaceState(window.history.state, "", window.location.pathname);
    const finish = (result: Record<string, string>) => {
      void navigate(`/jira?${new URLSearchParams(result).toString()}`, { replace: true });
    };
    const state = params.get("state");
    if (!state) {
      finish({ error: "invalid_state" });
      return;
    }
    void complete.mutateAsync({ state, code: params.get("code"), error: params.get("error") }).then(
      () => finish({ status: "connected" }),
      (error: unknown) => finish({ error: isApiError(error) ? error.code : "network_error" }),
    );
  }, [params, complete, navigate]);

  return <Loading label="Concluindo a conexão com o Jira…" />;
}
