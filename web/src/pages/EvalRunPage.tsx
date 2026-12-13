import { Link, useParams } from "react-router";
import { useEvalRun } from "../api/queries";
import type { CaseResult, Consensus, EvalReport, OutcomeStats } from "../api/types";
import { formatRate, versionList } from "../domain/format";
import { GATE_CHECK, OUTCOME, OUTCOMES, RUN_ERROR, VERDICT } from "../domain/vocab";
import { PageHeader, Time, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading, VerdictBadge } from "../ui/status";
import { RunStatusBadge } from "./RunsPage";

export function EvalRunPage() {
  const { evalRunId = "" } = useParams();
  usePageTitle("Execução de gabarito");
  const run = useEvalRun(evalRunId);

  if (run.isPending) return <Loading />;
  if (run.isError) return <ErrorNotice title="Não foi possível abrir a execução do gabarito" error={run.error} />;
  const data = run.data;

  return (
    <>
      <PageHeader
        title="Execução de gabarito"
        subtitle={
          <>
            Gabarito <Link to={`/gabaritos/${data.suite_id}/execucoes`}>{data.suite_id}</Link> · pedida em{" "}
            <Time value={data.created_at} />
          </>
        }
      />
      <p aria-live="polite">
        Situação: <RunStatusBadge status={data.status} />
        {data.finished_at && (
          <span className="muted">
            {" "}
            · terminou em <Time value={data.finished_at} />
          </span>
        )}
      </p>
      {data.error && (
        <div role="alert" className="notice notice-bad">
          <p className="notice-title">{RUN_ERROR[data.error.code]}</p>
          <p>{data.error.message}</p>
        </div>
      )}
      {data.report && <Report report={data.report} pending={data.pending} errors={data.errors} />}
    </>
  );
}

function Report({ report, pending, errors }: { report: EvalReport; pending: CaseResult[]; errors: CaseResult[] }) {
  const { metrics } = report;
  return (
    <>
      <section aria-labelledby="gate" className="section">
        <h2 id="gate">
          Gate:{" "}
          <Badge tone={metrics.gate.passed ? "ok" : "bad"}>{metrics.gate.passed ? "Passou" : "Falhou"}</Badge>
        </h2>
        <div className="table-wrap">
          <table>
            <caption>Cada meta do gabarito contra o resultado</caption>
            <thead>
              <tr>
                <th scope="col">Meta</th>
                <th scope="col">Resultado</th>
                <th scope="col">Limite</th>
                <th scope="col">Situação</th>
              </tr>
            </thead>
            <tbody>
              {metrics.gate.checks.map((check) => {
                const isCount = check.name === "min_cases";
                const show = (value: number) => (isCount ? String(value) : formatRate(value));
                return (
                  <tr key={check.name}>
                    <th scope="row">{GATE_CHECK[check.name] ?? check.name}</th>
                    <td>{show(check.value)}</td>
                    <td>
                      {check.operator} {show(check.limit)}
                    </td>
                    <td>
                      <Badge tone={check.passed ? "ok" : "bad"}>{check.passed ? "ok" : "falhou"}</Badge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="muted small">
          {metrics.cases_scored} casos pontuados · modelo {report.model_alias} · prompt {report.prompt_version} ·
          regras{" "}
          {Object.entries(report.mandate_versions)
            .map(([id, version]) => `${id} v${version}`)
            .join(", ")}
        </p>
      </section>

      <section aria-labelledby="por-regra" className="section">
        <h2 id="por-regra">Resultado por regra</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Regra</th>
                <th scope="col">Total</th>
                {OUTCOMES.map((outcome) => (
                  <th key={outcome} scope="col">
                    {OUTCOME[outcome].label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(metrics.by_mandate).map(([mandateId, stats]) => (
                <StatsRow key={mandateId} name={`${mandateId} v${report.mandate_versions[mandateId] ?? "?"}`} stats={stats} />
              ))}
              <StatsRow name="Gabarito inteiro" stats={metrics.suite} />
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="regressoes" className="section">
        <h2 id="regressoes">Regressões</h2>
        {metrics.regressions.length === 0 ? (
          <p className="muted">Nenhum caso que acertava na execução anterior passou a errar.</p>
        ) : (
          <ul className="list">
            {metrics.regressions.map((item) => (
              <li key={`${item.case_id}:${item.mandate_id}`}>
                <Link to={`/casos/${item.case_id}`}>{item.case_id}</Link> · regra {item.mandate_id}:{" "}
                {OUTCOME[item.before].label} → <strong>{OUTCOME[item.after].label}</strong>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="pendencias" className="section">
        <h2 id="pendencias">Pendências de curadoria</h2>
        <p className="muted">Casos disputados ou sem rótulo ficam fora da métrica.</p>
        {pending.length === 0 ? (
          <p className="muted">Nenhuma pendência.</p>
        ) : (
          <ul className="list">
            {pending.map((item) => (
              <li key={`${item.case_id}:${item.mandate_id}`}>
                <Link to={`/casos/${item.case_id}`}>{item.case_id}</Link> · regra {item.mandate_id}:{" "}
                <Expected consensus={item.expected} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="erros" className="section">
        <h2 id="erros">Erros por caso</h2>
        {errors.length === 0 ? (
          <p className="muted">O agente acertou todos os casos pontuados.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Caso</th>
                  <th scope="col">Regra</th>
                  <th scope="col">Esperado</th>
                  <th scope="col">Agente disse</th>
                  <th scope="col">Resultado</th>
                </tr>
              </thead>
              <tbody>
                {errors.map((item) => (
                  <tr key={`${item.case_id}:${item.mandate_id}`}>
                    <td>
                      <Link to={`/casos/${item.case_id}`}>{item.case_id}</Link>
                    </td>
                    <td>{item.mandate_id}</td>
                    <td>
                      <Expected consensus={item.expected} />
                    </td>
                    <td>
                      <VerdictBadge verdict={item.predicted.status} />
                    </td>
                    <td>
                      <Badge tone={OUTCOME[item.outcome].tone}>{OUTCOME[item.outcome].label}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function StatsRow({ name, stats }: { name: string; stats: OutcomeStats }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      <td>{stats.total}</td>
      {OUTCOMES.map((outcome) => (
        <td key={outcome}>
          {stats.counts[outcome] ?? 0}
          {outcome !== "excluded" && <span className="muted small"> ({formatRate(stats.rates[outcome] ?? 0)})</span>}
        </td>
      ))}
    </tr>
  );
}

function Expected({ consensus }: { consensus: Consensus }) {
  switch (consensus.kind) {
    case "agreed":
      return <VerdictBadge verdict={consensus.verdict} />;
    case "disputed":
      return (
        <>
          disputado (
          {Object.entries(consensus.votes)
            .map(([author, verdict]) => `${author}: ${VERDICT[verdict].label}`)
            .join("; ")}
          )
        </>
      );
    case "stale":
      return <>rotular de novo (rótulos da {versionList(consensus.versions)})</>;
    default:
      return <>sem rótulo</>;
  }
}
