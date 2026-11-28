"""O registro de Skills: cada capacidade que já existia é uma Skill com contrato, apontando para
a função de nó que os grafos já usavam."""

import inspect

import pytest
from pydantic import ValidationError

from plataforma.evaluation import graph as evaluation
from plataforma.generation import graph as generation
from plataforma.proposals import graph as proposals
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import APPROVAL, NoFields, SkillSpec, await_approval

DESIGN = {
    "jira.issue.read@1": evaluation.load_issue,
    "confluence.context.read@1": generation.load,
    "mandates.evaluate@1": evaluation.evaluate,
    "jira.issue.propose_update@1": proposals.open_proposal,
    "artifact.generate.adr@1": generation.draft,
    "artifact.generate.diagrams@1": generation.draft,
    "artifact.generate.dr@1": generation.draft,
    "confluence.page.propose_publish@1": generation.open_proposal,
    "core.approval@1": await_approval,
}


@pytest.mark.parametrize("skill_id", sorted(DESIGN))
def test_the_capabilities_of_the_design_are_skills_pointing_at_the_existing_nodes(skill_id):
    assert SKILLS[skill_id].node is DESIGN[skill_id]


def test_every_skill_and_router_is_code_of_the_platform_under_its_own_id():
    for registry in (SKILLS, ROUTERS):
        for key, spec in registry.items():
            code = spec.node if registry is SKILLS else spec.route
            assert key == spec.id
            assert inspect.getmodule(code).__name__.startswith("plataforma."), key


def test_writes_need_approval_and_only_writes_and_proposals_touch_the_outside():
    effects = {skill_id: (spec.effect, spec.requires_approval) for skill_id, spec in SKILLS.items()}

    assert {k for k, (effect, _) in effects.items() if effect == "write"} == {
        "confluence.page.publish@1",
        "jira.issue.update@1",
    }
    assert {k for k, (effect, _) in effects.items() if effect == "propose"} == {
        "confluence.page.propose_publish@1",
        "jira.issue.propose_update@1",
    }
    assert {k for k, (_, approval) in effects.items() if approval} == {
        "confluence.page.publish@1",
        "jira.issue.update@1",
    }


def test_a_write_skill_without_approval_does_not_exist():
    with pytest.raises(ValidationError, match="Skill write exige aprovação humana"):
        SkillSpec.model_validate({**APPROVAL.model_dump(), "id": "x.write@1", "effect": "write"})


@pytest.mark.parametrize("skill_id", ["jira.issue.read", "Jira.read@1", "jira@1", "a.b@0"])
def test_a_skill_id_is_domain_capability_and_version(skill_id):
    with pytest.raises(ValidationError, match="id"):
        SkillSpec(
            id=skill_id,
            purpose="p",
            owner="o",
            input=NoFields,
            output=NoFields,
            effect="read",
            node=await_approval,
        )


def test_the_overall_router_follows_the_verdict_of_the_evaluation():
    router = ROUTERS["mandates.route_overall@1"]

    assert router.outcomes == ("pass", "fail", "inconclusive")
    assert set(router.input.model_fields) == {"evaluation"}
