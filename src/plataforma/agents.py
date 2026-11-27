from plataforma.domain import Frozen
from plataforma.runs.types import IssueKey


class SolutionArchitectInput(Frozen):
    issue_key: IssueKey


class AgentSpec(Frozen):
    id: str
    name: str
    description: str
    input_model: type[Frozen]


AGENTS: dict[str, AgentSpec] = {
    "solution_architect": AgentSpec(
        id="solution_architect",
        name="Arquiteto de Soluções",
        description="Avalia uma issue do Jira contra os Mandates aplicáveis, sem escrever no Jira.",
        input_model=SolutionArchitectInput,
    ),
}
