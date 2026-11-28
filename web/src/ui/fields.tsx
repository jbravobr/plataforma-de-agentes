import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

type Common = { label: ReactNode; hint?: ReactNode };

function useFieldIds(hint: ReactNode | undefined) {
  const id = useId();
  const hintId = `${id}-hint`;
  return { id, hintId, describedBy: hint ? hintId : undefined };
}

/** `error`: o problema que a API achou no campo; marca o campo como inválido. */
export function TextField({
  label,
  hint,
  error,
  ...input
}: Common & { error?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  const { id, hintId, describedBy } = useFieldIds(hint);
  const errorId = `${id}-error`;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={hintId} className="hint">
          {hint}
        </p>
      )}
      <input
        id={id}
        aria-describedby={error ? [describedBy, errorId].filter(Boolean).join(" ") : describedBy}
        aria-invalid={error ? true : undefined}
        {...input}
      />
      {error && (
        <p id={errorId} className="field-error">
          {error}
        </p>
      )}
    </div>
  );
}

export function TextArea({ label, hint, ...input }: Common & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const { id, hintId, describedBy } = useFieldIds(hint);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={hintId} className="hint">
          {hint}
        </p>
      )}
      <textarea id={id} aria-describedby={describedBy} rows={4} {...input} />
    </div>
  );
}

export function SelectField({
  label,
  hint,
  children,
  ...select
}: Common & SelectHTMLAttributes<HTMLSelectElement>) {
  const { id, hintId, describedBy } = useFieldIds(hint);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={hintId} className="hint">
          {hint}
        </p>
      )}
      <select id={id} aria-describedby={describedBy} {...select}>
        {children}
      </select>
    </div>
  );
}

type Option<T extends string> = { value: T; label: ReactNode };

/** Grupo de rádios com fieldset/legend; navegável por setas, como o navegador faz. */
export function RadioGroup<T extends string>({
  legend,
  name,
  options,
  value,
  onChange,
  required,
}: {
  legend: ReactNode;
  name: string;
  options: Option<T>[];
  value: T | null;
  onChange: (value: T) => void;
  required?: boolean;
}) {
  return (
    <fieldset className="field radios">
      <legend>{legend}</legend>
      {options.map((option) => (
        <label key={option.value} className="radio">
          <input
            type="radio"
            name={name}
            value={option.value}
            checked={value === option.value}
            onChange={() => onChange(option.value)}
            required={required}
          />
          {option.label}
        </label>
      ))}
    </fieldset>
  );
}
