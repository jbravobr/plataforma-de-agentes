import json

import pytest
import test_builder_drafting as tb
import test_generator_adr as ta
import test_generator_diagrams as tg
import test_generator_dr as td
import test_proposers as tp
from provedor_fake import ProvedorFake

from plataforma.builder.assistant import LlmAssistant, catalog_of
from plataforma.builder.types import BuilderReply
from plataforma.generators.adr import ADR, AdrDraft
from plataforma.generators.diagrams import DIAGRAM_TYPES, DIAGRAMS, KINDS
from plataforma.generators.dr import DR, DrDraft
from plataforma.generators.spec import LlmGenerator
from plataforma.modelo.provedor import Pergunta
from plataforma.proposals.llm import LlmProposer
from plataforma.proposals.prompt import ProposalOutput


def pergunta(fake):
    return Pergunta(fake, system="s", alias="a", effort=None)


def schemas(fake):
    return [call["schema"] for call in fake.calls]


def test_the_adr_generator_sends_the_draft_schema():
    fake = ProvedorFake(json.dumps(ta.DRAFT))
    LlmGenerator(ADR, pergunta(fake), prompt_version="v").generate(ta.CONTEXT, {})
    assert schemas(fake) == [AdrDraft]


def test_the_dr_generator_sends_the_draft_schema():
    fake = ProvedorFake(json.dumps(td.DRAFT))
    LlmGenerator(DR, pergunta(fake), prompt_version="v").generate(td.CONTEXT, {})
    assert schemas(fake) == [DrDraft]


@pytest.mark.parametrize("kind", KINDS)
def test_the_diagram_generator_sends_the_schema_of_the_kind(kind):
    fake = ProvedorFake(tg.answer(kind))
    LlmGenerator(DIAGRAMS, pergunta(fake), prompt_version="v").generate(
        tg.CONTEXT, {"diagram_kinds": [kind]}
    )
    assert schemas(fake) == [DIAGRAM_TYPES[kind]]


def test_the_proposer_sends_the_proposal_schema():
    fake = ProvedorFake(tp.VALID)
    LlmProposer(pergunta(fake)).propose(tp.SNAP, tp.ARQ_014, tp.FINDING)
    assert schemas(fake) == [ProposalOutput]


def test_the_builder_sends_the_reply_schema():
    fake = ProvedorFake(json.dumps(tb.demo_reply().model_dump(mode="json")))
    LlmAssistant(pergunta(fake)).reply(tb.said(tb.DEMO), catalog_of({"a": "b"}))
    assert schemas(fake) == [BuilderReply]
