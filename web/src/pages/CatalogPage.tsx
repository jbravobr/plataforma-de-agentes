import { Link } from "react-router";
import { useAgents, useSkills, useWorkflows } from "../api/queries";
import type { AgentView, SkillView, WorkflowEdge, WorkflowView } from "../api/types";
import { AGENT_OPTION, FLOW, ON_FAIL, SKILL_EFFECT } from "../domain/vocab";
import { PageHeader, usePageTitle } from "../ui/layout";
import { Badge, ErrorNotice, Loading } from "../ui/status";

/** O que a plataforma sabe fazer, como o registro e os TOML do deploy dizem: Skills, agentes e
 * workflows. Tudo aqui muda por Pull Request, não pela web. */
export function CatalogPage() {
  usePageTitle("Catálogo");
  const skills = useSkills();
  const agents = useAgents();
  const workflows = useWorkflows();
  const skillById = new Map((skills.data?.skills ?? []).map((skill) => [skill.id, skill]));
  const agentName = (id: string) => agents.data?.find((agent) => agent.id === id)?.name ?? id;

  return (
    <>
      <PageHeader
        title="Catálogo"
        subtitle="Habilidades, agentes e fluxos desta instalação. Cada um vem de código ou de um TOML revisado em Pull Request."
        actions={
          <Link to="/executar-workflow" className="button">
            Executar fluxo
          </Link>
        }
      />
      <nav aria-label="Seções do catálogo" className="actions">
        <a href="#skills">Habilidades</a>
        <a href="#agentes">Agentes</a>
        <a href="#workflows">Fluxos</a>
      </nav>

      <section aria-labelledby="skills" className="section">
        <h2 id="skills">Habilidades</h2>
        {skills.isPending && <Loading />}
        {skills.isError && <ErrorNotice error={skills.error} />}
        {skills.data && <SkillTable skills={skills.data.skills} />}
      </section>

      <section aria-labelledby="agentes" className="section">
        <h2 id="agentes">Agentes</h2>
        {agents.isPending && <Loading />}
        {agents.isError && <ErrorNotice error={agents.error} />}
        {agents.data && (
          <ul className="cards">
            {agents.data.map((agent) => (
              <AgentCard key={agent.id} agent={agent} skillById={skillById} />
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="workflows" className="section">
        <h2 id="workflows">Fluxos</h2>
        {workflows.isPending && <Loading />}
        {workflows.isError && <ErrorNotice error={workflows.error} />}
        {workflows.data &&
          (workflows.data.length === 0 ? (
            <p className="muted">Nenhum fluxo em workflows/.</p>
          ) : (
            <ul className="cards">
              {workflows.data.map((workflow) => (
                <WorkflowCard key={workflow.id} workflow={workflow} agentName={agentName} />
              ))}
            </ul>
          ))}
      </section>
    </>
  );
}

export function EffectBadge({ skill }: { skill: SkillView }) {
  const term = SKILL_EFFECT[skill.effect];
  return <Badge tone={term.tone}>{term.label}</Badge>;
}

function SkillTable({ skills }: { skills: SkillView[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">Habilidade</th>
            <th scope="col">Efeito</th>
            <th scope="col">Aprovação</th>
            <th scope="col">Para quê</th>
            <th scope="col">Escopos Atlassian</th>
          </tr>
        </thead>
        <tbody>
          {skills.map((skill) => (
            <tr key={skill.id}>
              <td>
                <code>{skill.id}</code>
              </td>
              <td>
                <EffectBadge skill={skill} />
              </td>
              <td>{skill.requires_approval ? "Exige aprovação" : "Não exige"}</td>
              <td>{skill.purpose}</td>
              <td>{skill.scopes.length ? skill.scopes.join(", ") : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function edgeText(edge: WorkflowEdge): string {
  const target = edge.target === "END" ? "fim" : edge.target;
  return edge.router ? `${edge.source} → ${target}, quando ${edge.router} dá ${edge.outcome}` : `${edge.source} → ${target}`;
}

function AgentCard({ agent, skillById }: { agent: AgentView; skillById: Map<string, SkillView> }) {
  const headingId = `agente-${agent.id}`;
  return (
    <li className="card" aria-labelledby={headingId}>
      <h3 id={headingId}>{agent.name}</h3>
      <p className="muted small">
        <code>{agent.id}</code> v{agent.version} · {FLOW[agent.flow]}
      </p>
      <p>{agent.description}</p>
      <details className="agent-detail">
        <summary>Como o agente trabalha ({agent.workflow.nodes.length} nós)</summary>
        <div className="table-wrap">
          <table aria-label={`Nós de ${agent.name}`}>
            <thead>
              <tr>
                <th scope="col">Nó</th>
                <th scope="col">Habilidade</th>
                <th scope="col">Efeito</th>
              </tr>
            </thead>
            <tbody>
              {agent.workflow.nodes.map((node) => {
                const skill = skillById.get(node.skill);
                return (
                  <tr key={node.name}>
                    <td>
                      {node.name}
                      {node.name === agent.workflow.entrypoint && <span className="muted small"> · início</span>}
                    </td>
                    <td>
                      <code>{node.skill}</code>
                    </td>
                    <td>{skill ? <EffectBadge skill={skill} /> : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <details>
          <summary>Arestas ({agent.workflow.edges.length})</summary>
          <ul className="list" aria-label={`Arestas de ${agent.name}`}>
            {agent.workflow.edges.map((edge) => (
              <li key={`${edge.source}-${edge.target}-${edge.outcome ?? ""}`}>{edgeText(edge)}</li>
            ))}
          </ul>
        </details>
      </details>
    </li>
  );
}

/** As opções do passo no TOML, com os rótulos da tela quando a opção é conhecida. */
function stepOptionsText(options: Record<string, unknown>): string {
  return Object.entries(options)
    .map(([name, value]) => {
      const term = AGENT_OPTION[name];
      const values = Array.isArray(value) ? value.map((item) => term?.values[String(item)] ?? String(item)) : [String(value)];
      return `${term?.label ?? name}: ${values.join(", ")}`;
    })
    .join("; ");
}

function WorkflowCard({ workflow, agentName }: { workflow: WorkflowView; agentName: (id: string) => string }) {
  const headingId = `workflow-${workflow.id}`;
  return (
    <li className="card" aria-labelledby={headingId}>
      <h3 id={headingId}>{workflow.name}</h3>
      <p className="muted small">
        <code>{workflow.id}</code> v{workflow.version} · começa de uma issue do Jira
      </p>
      <p>{workflow.description}</p>
      <div className="table-wrap">
        <table aria-label={`Passos de ${workflow.name}`}>
          <thead>
            <tr>
              <th scope="col">Passo</th>
              <th scope="col">Agente</th>
              <th scope="col">Roda quando</th>
              <th scope="col">Se não der certo</th>
              <th scope="col">Contexto de</th>
              <th scope="col">Opções</th>
            </tr>
          </thead>
          <tbody>
            {workflow.steps.map((step) => (
              <tr key={step.id}>
                <td>{step.id}</td>
                <td>{agentName(step.agent_id)}</td>
                <td>{step.when === "always" ? "Sempre" : <code>{step.when}</code>}</td>
                <td>{ON_FAIL[step.on_fail]}</td>
                <td>{step.inputs.length ? step.inputs.join(", ") : "—"}</td>
                <td>{Object.keys(step.options).length ? stepOptionsText(step.options) : "Padrão do agente"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        <Link to={`/executar-workflow?workflow=${workflow.id}`}>Executar {workflow.name}</Link>
      </p>
    </li>
  );
}
