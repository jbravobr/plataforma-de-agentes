// Nomes curtos para os tipos gerados de openapi.json. Nenhum tipo de API é escrito à mão.
// Respostas passam por Readable, a mesma transformação que o openapi-fetch aplica.
import type { Readable } from "openapi-typescript-helpers";
import type { components, paths } from "./schema";

type S = components["schemas"];
type R<K extends keyof S> = Readable<S[K]>;

export type ErrorBody = R<"ErrorBody">;
export type AuthConfig = R<"AuthConfig">;
export type OidcInfo = R<"OidcInfo">;
export type User = R<"User">;
export type AgentView = R<"AgentView">;
export type Flow = AgentView["flow"];
export type WorkflowEdge = R<"WorkflowEdge">;
export type SkillView = R<"SkillView">;
export type SkillEffect = SkillView["effect"];

export type WorkflowView = R<"WorkflowView">;
export type WorkflowStep = R<"WorkflowStepView">;
export type OnFail = WorkflowStep["on_fail"];
export type StepProgress = R<"StepProgress">;
export type StepStatus = StepProgress["status"];

export type RunSummary = R<"RunSummary">;
export type RunDetail = R<"RunDetail">;
export type FindingProposal = R<"FindingProposal">;
export type RunEvent = R<"RunEvent">;
export type RunEventKind = RunEvent["kind"];
export type RunStatus = RunSummary["status"];
export type JobKind = RunSummary["kind"];
export type RunErrorCode = R<"RunError">["code"];
export type Evaluation = R<"Evaluation">;
export type Finding = R<"Finding">;
export type Verdict = Finding["status"];
export type InconclusiveReason = NonNullable<Finding["reason"]>;
export type Evidence = NonNullable<Finding["evidence"]>[number];
export type IssueSnapshot = R<"IssueSnapshot">;
export type FindingFeedback = R<"FindingFeedback">;
export type FeedbackRequest = S["FeedbackRequest"];

export type Suite = R<"Suite">;
export type SuiteStatus = NonNullable<Suite["status"]>;
export type SuiteDetail = R<"SuiteDetail">;
export type SuiteCreate = S["SuiteCreate"];
export type SuitePatch = S["SuitePatch"];
export type Thresholds = S["Thresholds"];

export type Case = R<"Case">;
export type CaseSummary = R<"CaseSummary">;
export type CaseStatus = Case["status"];
export type CaseDetail = R<"CaseDetail">;
export type CaseCreate = S["CaseCreate"];
export type Label = R<"Label">;
export type CaseConsensus = R<"CaseConsensus">;
export type Consensus = CaseConsensus["mandates"][string];

export type Critique = R<"Critique">;
export type CritiqueCreate = S["CritiqueCreate"];
export type CritiqueKind = Critique["kind"];
export type CritiqueTarget = Critique["target"];
export type CritiqueStatus = NonNullable<Critique["status"]>;

export type AgreementReport = R<"AgreementReport">;
export type EvalRunSummary = R<"EvalRunSummary">;
export type EvalRunDetail = R<"EvalRunDetail">;
export type EvalReport = R<"EvalRun">;
export type CaseResult = R<"CaseResult">;
export type Outcome = CaseResult["outcome"];
export type OutcomeStats = R<"OutcomeStats">;

export type Mandate = R<"Mandate">;
export type Severity = Mandate["severity"];
export type MandateRecord = R<"MandateRecord">;
export type MandateStatus = MandateRecord["status"];
export type MandateBody = MandateRecord["body"];
export type Provenance = MandateRecord["provenance"];
export type ProvenanceKind = Provenance["kind"];
export type MandateDetail = R<"MandateDetail">;
export type MandateEvent = R<"MandateEvent">;
export type FieldChange = R<"FieldChange">;
export type KnownField = R<"KnownField">;
export type Loaded = R<"Loaded">;
export type RovoPrompt = S["RovoPrompt"];
export type MandateCreate = S["MandateCreate"];
export type MandatePatch = S["MandatePatch"];
export type MandateAction =
  paths["/api/v1/mandates/{mandate_id}/versions/{version}/{action}"]["post"]["parameters"]["path"]["action"];

export type JiraConnectionStatus = R<"JiraConnectionStatus">;
export type JiraStatus = JiraConnectionStatus["status"];
export type JiraCallback = S["JiraCallback"];
export type JiraCallbackError = R<"JiraCallbackErrorBody">["code"];

export type ProposalSummary = R<"ProposalSummary">;
export type FieldProposalDetail = R<"FieldProposalDetail">;
export type PageProposalDetail = R<"PageProposalDetail">;
export type Attachment = R<"Attachment">;
export type ProposalDetail = FieldProposalDetail | PageProposalDetail;
export type ProposalEvent = R<"ProposalEventView">;
export type Person = R<"Person">;
export type ProposalStatus = ProposalSummary["status"];
export type ProposalKind = ProposalSummary["kind"];
export type ProposalErrorCode = NonNullable<ProposalSummary["error_code"]>;

export type BuilderInfo = R<"BuilderInfo">;
export type BuilderRequestView = R<"BuilderRequestView">;
export type BuilderRequestSummary = R<"BuilderRequestSummary">;
export type BuilderDraft = R<"DraftView">;
export type BuilderStatus = BuilderRequestView["status"];
export type GitHubLink = R<"GitHubLink">;
export type LinkState = GitHubLink["state"];
export type Recommendation = NonNullable<BuilderDraft["recommendation"]>;
