"""O registro de Skills e roteadores: o único lugar de onde um workflow tira código. Skill
nova é código revisado aqui, nunca texto do TOML."""

from collections.abc import Sequence
from typing import TypeVar

from plataforma.evaluation.graph import EVALUATION_ROUTERS, EVALUATION_SKILLS
from plataforma.generation.graph import GENERATION_SKILLS
from plataforma.proposals.graph import PROPOSAL_SKILLS
from plataforma.workflow import APPROVAL, RouterSpec, SkillSpec

Spec = TypeVar("Spec", SkillSpec, RouterSpec)


def _by_id(specs: Sequence[Spec]) -> dict[str, Spec]:
    registry = {spec.id: spec for spec in specs}
    if len(registry) != len(specs):
        raise ValueError("id de Skill ou roteador repetido no registro")
    return registry


SKILLS: dict[str, SkillSpec] = _by_id(
    (*EVALUATION_SKILLS, *GENERATION_SKILLS, *PROPOSAL_SKILLS, APPROVAL)
)
ROUTERS: dict[str, RouterSpec] = _by_id(EVALUATION_ROUTERS)
