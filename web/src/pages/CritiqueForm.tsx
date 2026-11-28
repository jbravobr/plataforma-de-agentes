import { useState, type FormEvent } from "react";
import { useOpenCritique } from "../api/queries";
import type { CritiqueKind, CritiqueTarget, Verdict } from "../api/types";
import { CRITIQUE_KIND, CRITIQUE_KINDS, VERDICT, VERDICTS } from "../domain/vocab";
import { RadioGroup, SelectField, TextArea } from "../ui/fields";
import { ErrorNotice } from "../ui/status";

export type CritiqueTargetOption = { target: CritiqueTarget; targetId: string; label: string };

/** Qualquer arquiteto critica um gabarito, um caso, um rótulo ou uma regra. O backend recusa
 * combinações de tipo e alvo que não fazem sentido, com o motivo. */
export function CritiqueForm({
  suiteId,
  targets,
  onDone,
}: {
  suiteId: string;
  targets: CritiqueTargetOption[];
  onDone?: () => void;
}) {
  const open = useOpenCritique(suiteId);
  const [targetIndex, setTargetIndex] = useState(0);
  const [kind, setKind] = useState<CritiqueKind>("other");
  const [proposed, setProposed] = useState<Verdict | null>(null);
  const [body, setBody] = useState("");
  const target = targets[targetIndex];

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!target) return;
    open.mutate(
      {
        target: target.target,
        target_id: target.targetId,
        kind,
        body: body.trim(),
        proposed_verdict: kind === "label_wrong" ? proposed : null,
        suite_id: suiteId,
      },
      {
        onSuccess: () => {
          setBody("");
          setProposed(null);
          onDone?.();
        },
      },
    );
  }

  return (
    <form className="card stack" onSubmit={submit} aria-label="Abrir crítica">
      <SelectField label="Alvo" value={targetIndex} onChange={(event) => setTargetIndex(Number(event.target.value))}>
        {targets.map((option, index) => (
          <option key={`${option.target}:${option.targetId}`} value={index}>
            {option.label}
          </option>
        ))}
      </SelectField>
      <SelectField
        label="Tipo"
        hint={CRITIQUE_KIND[kind].onAccept}
        value={kind}
        onChange={(event) => setKind(event.target.value as CritiqueKind)}
      >
        {CRITIQUE_KINDS.map((value) => (
          <option key={value} value={value}>
            {CRITIQUE_KIND[value].label}
          </option>
        ))}
      </SelectField>
      {kind === "label_wrong" && (
        <RadioGroup
          legend="Veredito proposto (opcional)"
          name="veredito-proposto"
          options={VERDICTS.map((value) => ({ value, label: VERDICT[value].label }))}
          value={proposed}
          onChange={setProposed}
        />
      )}
      <TextArea label="Crítica" value={body} onChange={(event) => setBody(event.target.value)} required />
      {open.isError && <ErrorNotice title="A crítica não foi aberta" error={open.error} />}
      {open.isSuccess && <p role="status">Crítica aberta.</p>}
      <div className="actions">
        <button type="submit" className="button" disabled={!body.trim() || open.isPending}>
          Abrir crítica
        </button>
      </div>
    </form>
  );
}
