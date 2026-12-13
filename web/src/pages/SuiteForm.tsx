import { useState, type FormEvent } from "react";
import { useAgents, useMandatesInForce } from "../api/queries";
import type { SuiteFormValues } from "../domain/suiteForm";
import { SUITE_STATUS, SUITE_STATUSES, THRESHOLDS } from "../domain/vocab";
import { SelectField, TextArea, TextField } from "../ui/fields";
import { ErrorNotice, Loading } from "../ui/status";

/** Formulário de configuração do gabarito. Em "create" pede id e agente; em "edit", status. */
export function SuiteForm({
  mode,
  initial,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  mode: "create" | "edit";
  initial: SuiteFormValues;
  pending: boolean;
  error: unknown;
  onSubmit: (values: SuiteFormValues) => void;
  onCancel: () => void;
}) {
  const [values, setValues] = useState(initial);
  const mandates = useMandatesInForce();
  const agents = useAgents();
  const set = <K extends keyof SuiteFormValues>(key: K, value: SuiteFormValues[K]) =>
    setValues((current) => ({ ...current, [key]: value }));
  const rulesOf = (agentId: string) =>
    (mandates.data ?? []).filter((mandate) => mandate.body.agents?.includes(agentId));
  const offered = rulesOf(values.agent_id);

  /** Trocar o agente tira as regras marcadas que não valem para o novo agente. */
  function chooseAgent(agentId: string) {
    const kept = new Set(rulesOf(agentId).map((mandate) => mandate.id));
    setValues((current) => ({
      ...current,
      agent_id: agentId,
      mandate_ids: current.mandate_ids.filter((id) => kept.has(id)),
    }));
  }

  function toggleMandate(id: string, checked: boolean) {
    set("mandate_ids", checked ? [...values.mandate_ids, id] : values.mandate_ids.filter((item) => item !== id));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    onSubmit(values);
  }

  return (
    <form className="card stack" onSubmit={submit} aria-label="Configuração do gabarito">
      {mode === "create" && (
        <>
          <TextField
            label="Identificador"
            hint="Letras minúsculas, números, - e _. Não muda depois."
            value={values.id}
            onChange={(event) => set("id", event.target.value)}
            pattern="[a-z0-9][a-z0-9_\-]*"
            maxLength={100}
            required
          />
          <SelectField
            label="Agente"
            value={values.agent_id}
            onChange={(event) => chooseAgent(event.target.value)}
            required
          >
            {(agents.data ?? []).map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </SelectField>
        </>
      )}
      <TextField label="Nome" value={values.name} onChange={(event) => set("name", event.target.value)} required />
      <TextArea
        label="Descrição"
        value={values.description}
        onChange={(event) => set("description", event.target.value)}
        rows={3}
      />
      <TextField
        label="Responsáveis"
        hint="Usuários separados por vírgula. Você precisa estar na lista para continuar configurando."
        value={values.owners}
        onChange={(event) => set("owners", event.target.value)}
        required
        spellCheck={false}
      />
      <fieldset className="field">
        <legend>Regras cobertas</legend>
        <p className="hint">A versão em vigor das regras que valem para o agente do gabarito.</p>
        {mandates.isPending && <Loading />}
        {mandates.isError && <ErrorNotice error={mandates.error} />}
        {mandates.data && offered.length === 0 && <p className="muted">Nenhuma regra em vigor vale para este agente.</p>}
        {offered.map((mandate) => (
          <label key={mandate.id} className="checkbox">
            <input
              type="checkbox"
              checked={values.mandate_ids.includes(mandate.id)}
              onChange={(event) => toggleMandate(mandate.id, event.target.checked)}
            />
            {mandate.id} v{mandate.version} · {mandate.body.title}
          </label>
        ))}
      </fieldset>
      <fieldset className="field grid-2">
        <legend>Metas do gate</legend>
        {THRESHOLDS.map((item) => (
          <TextField
            key={item.key}
            label={item.label}
            hint={item.kind === "rate" ? "Fração de 0 a 1." : undefined}
            type="number"
            inputMode={item.kind === "rate" ? "decimal" : "numeric"}
            min={0}
            max={item.kind === "rate" ? 1 : undefined}
            step={item.kind === "rate" ? 0.01 : 1}
            value={values.thresholds[item.key]}
            onChange={(event) => set("thresholds", { ...values.thresholds, [item.key]: event.target.value })}
            required
          />
        ))}
      </fieldset>
      {mode === "edit" && (
        <SelectField
          label="Situação"
          hint="Rascunho → ativo → arquivado. Só gabarito ativo roda."
          value={values.status}
          onChange={(event) => set("status", event.target.value as SuiteFormValues["status"])}
        >
          {SUITE_STATUSES.map((status) => (
            <option key={status} value={status}>
              {SUITE_STATUS[status].label}
            </option>
          ))}
        </SelectField>
      )}
      {error !== null && error !== undefined && <ErrorNotice title="A configuração não foi salva" error={error} />}
      <div className="actions">
        <button type="submit" className="button" disabled={pending || values.mandate_ids.length === 0}>
          {mode === "create" ? "Criar gabarito" : "Salvar configuração"}
        </button>
        <button type="button" className="button secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
