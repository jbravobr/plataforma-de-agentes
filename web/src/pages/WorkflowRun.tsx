import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { useWorkflows } from "../api/queries";
import type { StepProgress } from "../api/types";
import { PROPOSAL_STATUS, RUN_ERROR, STEP_STATUS } from "../domain/vocab";
import { skipReason } from "../domain/workflows";
import { Badge, VerdictBadge } from "../ui/status";
import { AgentNames } from "./RunAgentPage";

/** O nome do workflow; um id fora do deploy aparece como está. */
export function WorkflowName({ id }: { id: string }) {
  const workflows = useWorkflows();
  return <>{workflows.data?.find((workflow) => workflow.id === id)?.name ?? id}</>;
}

/** Os passos do run de workflow na ordem do TOML: status, veredito, proposta, motivo de não
 * ter rodado e o run filho de cada um. O passo que espera decisão leva direto à proposta. */
export function WorkflowSteps({ steps }: { steps: StepProgress[] }) {
  return (
    <ol className="steps">
      {steps.map((step, index) => (
        <StepItem key={step.id} step={step} position={index + 1} />
      ))}
    </ol>
  );
}

function StepItem({ step, position }: { step: StepProgress; position: number }) {
  const term = STEP_STATUS[step.status];
  const headingId = `passo-${step.id}`;
  const decide = step.status === "waiting" && step.proposal_id;
  const previous = useRef(step.status);
  const changed = previous.current !== step.status;
  useEffect(() => {
    previous.current = step.status;
  });
  return (
    <li className={`card step step-${step.status} tone-${term.tone}${changed ? " step-changed" : ""}`} aria-labelledby={headingId}>
      <h3 id={headingId}>
        {position}. Passo {step.id} · <AgentNames ids={[step.agent_id]} />
      </h3>
      <p>
        <Badge key={step.status} tone={term.tone}>
          {term.label}
        </Badge>
        {step.overall && (
          <>
            {" "}
            · veredito <VerdictBadge verdict={step.overall} />
          </>
        )}
        {step.proposal_status && (
          <>
            {" "}
            · proposta{" "}
            <Badge tone={PROPOSAL_STATUS[step.proposal_status].tone}>{PROPOSAL_STATUS[step.proposal_status].label}</Badge>
          </>
        )}
      </p>
      {step.reason && <p>Motivo: {skipReason(step.reason)}</p>}
      {step.error_code && (
        <p>
          {RUN_ERROR[step.error_code]} <span className="small muted">(código <code>{step.error_code}</code>)</span>
        </p>
      )}
      {decide && (
        <p>
          <Link className="button" to={`/propostas/${step.proposal_id}`}>
            Decidir a proposta do passo {step.id}
          </Link>
        </p>
      )}
      {(step.run_id || (step.proposal_id && !decide)) && (
        <p className="actions">
          {step.run_id && <Link to={`/execucoes/${step.run_id}`}>Ver a execução do passo {step.id}</Link>}
          {step.proposal_id && !decide && (
            <Link to={`/propostas/${step.proposal_id}`}>Ver a proposta do passo {step.id}</Link>
          )}
        </p>
      )}
    </li>
  );
}
