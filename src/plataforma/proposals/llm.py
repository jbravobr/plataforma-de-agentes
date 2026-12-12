from collections.abc import Mapping

from plataforma.config import PlatformConfig
from plataforma.evaluation.prompt import OutputError
from plataforma.evaluation.types import Finding, IssueSnapshot, Mandate
from plataforma.modelo.escolha import build_provedor
from plataforma.modelo.provedor import Pergunta, Refused, formato_json
from plataforma.proposals.ports import ProposerOutputError, ProposerRefusedError
from plataforma.proposals.prompt import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    ProposalOutput,
    build_user_message,
)
from plataforma.proposals.types import Draft


class LlmProposer:
    prompt_version = PROMPT_VERSION

    def __init__(self, question: Pergunta):
        self.model_alias = question.alias
        self.model = question.model
        self.question = question

    def propose(self, snapshot: IssueSnapshot, mandate: Mandate, finding: Finding) -> Draft:
        content = build_user_message(snapshot, mandate, finding)
        result, usage = self.question.ask(content, formato_json(ProposalOutput))
        match result:
            case Refused():
                raise ProposerRefusedError("o modelo recusou propor")
            case OutputError():
                raise ProposerOutputError("o modelo não devolveu a proposta no formato pedido")
        return Draft(**result.model_dump(), usage=usage)


def build_llm_proposer(config: PlatformConfig, env: Mapping[str, str]) -> LlmProposer:
    """Alias [models] proposal; sem ele, o mesmo da avaliação."""
    question = Pergunta(
        build_provedor(config, env),
        system=SYSTEM_PROMPT,
        alias=config.models.proposal or config.models.evaluation,
        effort=config.models.effort,
    )
    return LlmProposer(question)
