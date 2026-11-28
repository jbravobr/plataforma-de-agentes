import type { MandatePatch, MandateRecord, Severity } from "../api/types";
import { splitList } from "./format";

/** Valores do formulário do rascunho: texto como a pessoa digita, convertido só no envio. */
export type MandateFormValues = {
  title: string;
  text: string;
  severity: Severity | "";
  projects: string;
  issue_types: string;
  fields: string[];
  agents: string[];
  valid_from: string;
  valid_to: string;
  source: string;
  owner: string;
  owners: string;
};

export function mandateValues(record: MandateRecord): MandateFormValues {
  const body = record.body;
  return {
    title: body.title,
    text: body.text,
    severity: body.severity ?? "",
    projects: body.scope?.projects?.join(", ") ?? "",
    issue_types: body.scope?.issue_types?.join(", ") ?? "",
    fields: body.fields ?? [],
    agents: body.agents ?? [],
    valid_from: body.valid_from ?? "",
    valid_to: body.valid_to ?? "",
    source: body.source ?? "",
    owner: body.owner ?? "",
    owners: record.owners.join(", "),
  };
}

const listOrAll = (text: string) => {
  const items = splitList(text);
  return items.length ? items : null;
};
const optional = (text: string) => text.trim() || null;

/** O PATCH do rascunho. Escopo vazio vale para todos os projetos e tipos. `owners` só vai
 * quando mudou: trocar owners exige ser owner, e quem não é owner também edita o rascunho. */
export function toMandatePatch(values: MandateFormValues, record: MandateRecord): MandatePatch {
  const patch: MandatePatch = {
    title: values.title.trim(),
    text: values.text,
    severity: values.severity || null,
    scope: { projects: listOrAll(values.projects), issue_types: listOrAll(values.issue_types) },
    fields: values.fields.length ? values.fields : null,
    agents: values.agents.length ? values.agents : null,
    valid_from: values.valid_from || null,
    valid_to: values.valid_to || null,
    source: optional(values.source),
    owner: optional(values.owner),
  };
  const owners = splitList(values.owners);
  if (owners.join("\n") !== record.owners.join("\n")) patch.owners = owners;
  return patch;
}
