"""Factory: monta o grafo de um agente a partir do workflow do TOML dele, resolvendo cada nó e
roteador no registro. O registry já validou o workflow no boot (`check_definition`)."""

from langgraph.checkpoint.base import BaseCheckpointSaver

from plataforma.agents import RUNS, AgentDefinition
from plataforma.ports import RunContext
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import compile_workflow


def build_agent_graph(
    agent: AgentDefinition, context: RunContext, checkpointer: BaseCheckpointSaver | None
):
    start, _ = RUNS[agent.flow]
    return compile_workflow(
        agent.workflow,
        context,
        skills=SKILLS,
        routers=ROUTERS,
        start=start,
        checkpointer=checkpointer,
    )
