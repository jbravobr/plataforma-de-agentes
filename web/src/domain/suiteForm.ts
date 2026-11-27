import type { Suite, SuiteCreate, SuitePatch, SuiteStatus, Thresholds } from "../api/types";
import { splitList } from "./format";
import { THRESHOLDS } from "./vocab";

type ThresholdKey = (typeof THRESHOLDS)[number]["key"];

/** Valores do formulário do gabarito: texto como o usuário digita, convertido só no envio. */
export type SuiteFormValues = {
  id: string;
  name: string;
  agent_id: string;
  description: string;
  owners: string;
  mandate_ids: string[];
  status: SuiteStatus;
  thresholds: Record<ThresholdKey, string>;
};

export function newSuiteValues(owner: string, agentId: string): SuiteFormValues {
  return {
    id: "",
    name: "",
    agent_id: agentId,
    description: "",
    owners: owner,
    mandate_ids: [],
    status: "draft",
    thresholds: {
      max_false_fail_rate: "0.1",
      max_false_pass_rate: "0.1",
      max_inconclusive_rate: "0.2",
      max_invalid_evidence_rate: "0",
      min_cases: "10",
    },
  };
}

export function suiteValues(suite: Suite): SuiteFormValues {
  const thresholds = suite.thresholds;
  return {
    id: suite.id,
    name: suite.name,
    agent_id: suite.agent_id,
    description: suite.description ?? "",
    owners: suite.owners.join(", "),
    mandate_ids: suite.mandate_ids,
    status: suite.status ?? "draft",
    thresholds: {
      max_false_fail_rate: String(thresholds.max_false_fail_rate),
      max_false_pass_rate: String(thresholds.max_false_pass_rate),
      max_inconclusive_rate: String(thresholds.max_inconclusive_rate),
      max_invalid_evidence_rate: String(thresholds.max_invalid_evidence_rate ?? 0),
      min_cases: String(thresholds.min_cases),
    },
  };
}

function thresholds(values: SuiteFormValues): Thresholds {
  const t = values.thresholds;
  return {
    max_false_fail_rate: Number(t.max_false_fail_rate),
    max_false_pass_rate: Number(t.max_false_pass_rate),
    max_inconclusive_rate: Number(t.max_inconclusive_rate),
    max_invalid_evidence_rate: Number(t.max_invalid_evidence_rate),
    min_cases: Number(t.min_cases),
  };
}

export function toSuiteCreate(values: SuiteFormValues): SuiteCreate {
  return {
    id: values.id.trim(),
    name: values.name.trim(),
    agent_id: values.agent_id,
    description: values.description.trim(),
    owners: splitList(values.owners),
    mandate_ids: values.mandate_ids,
    thresholds: thresholds(values),
  };
}

export function toSuitePatch(values: SuiteFormValues): SuitePatch {
  return {
    name: values.name.trim(),
    description: values.description.trim(),
    owners: splitList(values.owners),
    mandate_ids: values.mandate_ids,
    status: values.status,
    thresholds: thresholds(values),
  };
}
