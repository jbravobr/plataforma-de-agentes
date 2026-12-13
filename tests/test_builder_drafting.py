"""A fronteira da resposta do assistente do Builder e o rascunho: só TOML em agents/ e
workflows/, sem chave desconhecida, segredo ou código Python; os mesmos checks de agents check e
workflows check sobre o commit-base; diff contra o commit-base; e o hash que prende a aprovação
ao diff e ao commit-base. Também o assistente fake (o pedido da demo e a Skill que falta) e o
LLM atrás do provedor de modelo."""

import json
from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError
from test_llm_evaluator import FakeClient, question, response
from workers import CONFIG, ROOT

from plataforma.builder.assistant import (
    SYSTEM,
    AssistantOutputError,
    AssistantRefusedError,
    FakeAssistant,
    LlmAssistant,
    catalog_of,
)
from plataforma.builder.drafting import draft_of, refusals
from plataforma.builder.types import (
    BaseTree,
    BuilderReply,
    FileChange,
    Message,
    PullRequestPayload,
    branch_of,
    payload_hash,
)
from plataforma.config import load_platform_config

DEMO = "quero um workflow que gere só ADR e diagramas para Epics"
SLACK = "quero um agente que poste no Slack o resumo de cada Epic avaliada"
REQUEST_ID = UUID("00000000-0000-4000-8000-0000000000b3")
BASE_SHA = "a" * 40
PLATFORM = load_platform_config(ROOT / "config" / "platform.toml")
LOCAL = CONFIG.model_copy(update={"generation": PLATFORM.generation, "budget": PLATFORM.budget})
"""Os agentes de agents/ com os destinos reais de publicação e os tetos reais de gasto: os
agentes do repositório passam no check."""


def base_tree(sha: str = BASE_SHA) -> BaseTree:
    files = {
        f"{directory}/{path.name}": path.read_text("utf-8")
        for directory in ("agents", "workflows")
        for path in sorted((ROOT / directory).glob("*.toml"))
    }
    return BaseTree(sha=sha, files=files)


def said(text: str) -> list[Message]:
    return [Message(role="person", text=text, at=datetime(2026, 11, 28, tzinfo=UTC))]


def draft(reply: BuilderReply, base: BaseTree | None = None, asked: str = DEMO):
    return draft_of(
        reply,
        base or base_tree(),
        asked=[asked],
        repo="org/plataforma",
        base_branch="fase-5_6/workflows",
        branch=branch_of(REQUEST_ID),
        config=LOCAL,
    )


def change(path: str, content: str) -> BuilderReply:
    return BuilderReply(
        recommendation="create_workflow",
        message="Recomendo.",
        title="feat: x",
        files=[FileChange(path=path, content=content)],
    )


def demo_reply() -> BuilderReply:
    return FakeAssistant().reply(said(DEMO), catalog_of(base_tree().files))[0]


def test_the_demo_request_becomes_a_new_workflow_with_adr_and_diagrams():
    reply = demo_reply()

    assert reply.recommendation == "create_workflow"
    [file] = reply.files
    assert file.path == "workflows/adr_diagramas.toml"
    assert 'agent = "adr_writer"' in file.content
    assert 'agent = "architecture_diagrams"' in file.content
    assert 'inputs = ["adr"]' in file.content
    assert "não filtra por tipo de issue" in reply.message


def test_the_fake_reads_fluxo_like_workflow_and_answers_with_the_interface_words():
    asked = "quero um fluxo que gere só ADR e diagramas para Epics"
    reply = FakeAssistant().reply(said(asked), catalog_of(base_tree().files))[0]

    assert reply.recommendation == "create_workflow"
    assert reply.message.startswith("Recomendo criar um fluxo `adr_diagramas`")
    assert reply.title == "feat(workflows): fluxo adr_diagramas (ADR e diagramas)"


def test_the_demo_draft_passes_the_checks_and_is_approvable_with_its_diff():
    made = draft(demo_reply())

    assert (made.refused, made.problems) == ([], [])
    assert made.diff.startswith("--- /dev/null\n+++ b/workflows/adr_diagramas.toml\n")
    assert '+agent = "adr_writer"\n' in made.diff
    payload = made.payload
    assert isinstance(payload, PullRequestPayload)
    assert (payload.base_sha, payload.branch) == (BASE_SHA, f"builder/{REQUEST_ID}")
    assert f"> {DEMO}" in payload.body
    assert "`agents check` e `workflows check` sem problemas" in payload.body


def test_a_request_that_needs_a_missing_skill_becomes_an_implementation_issue():
    reply = FakeAssistant().reply(said(SLACK), catalog_of(base_tree().files))[0]
    made = draft(reply, asked=SLACK)

    assert (reply.recommendation, reply.files) == ("missing_skill", [])
    assert reply.missing_skill.id == "slack.message.post@1"
    assert reply.missing_skill.id not in {skill.id for skill in catalog_of({}).skills}
    assert made.payload.kind == "issue"
    assert "`slack.message.post@1`" in made.payload.body
    assert "o Builder só gera TOML" in made.payload.body
    assert made.diff == ""


def test_a_vague_request_only_asks_back_and_is_not_approvable():
    reply = FakeAssistant().reply(said("melhore a plataforma"), catalog_of(base_tree().files))[0]

    assert reply.recommendation == "clarify"
    assert draft(reply).payload is None


def test_a_changed_workflow_diffs_against_the_base_file():
    base = base_tree()
    path = "workflows/issue_completa.toml"
    new = base.files[path].replace('version = "1.0.0"', 'version = "1.1.0"')
    reply = change(path, new).model_copy(update={"recommendation": "change_workflow"})

    made = draft(reply, base)

    assert made.problems == []
    assert f"--- a/{path}\n+++ b/{path}\n" in made.diff
    assert '-version = "1.0.0"\n+version = "1.1.0"\n' in made.diff


TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
VALID = (
    base_tree()
    .files["workflows/issue_completa.toml"]
    .replace('id = "issue_completa"', 'id = "nova"')
)


@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        ("src/plataforma/skills.py", VALID, "fora de agents/<id>.toml e workflows/<id>.toml"),
        ("workflows/../src/x.toml", VALID, "fora de agents/<id>.toml e workflows/<id>.toml"),
        (".github/workflows/ci.toml", VALID, "fora de agents/<id>.toml e workflows/<id>.toml"),
        ("agents/Novo.toml", VALID, "fora de agents/<id>.toml e workflows/<id>.toml"),
        ("workflows/nova.toml\n", VALID, "fora de agents/<id>.toml e workflows/<id>.toml"),
        ("agents/novo.toml\n", VALID, "fora de agents/<id>.toml e workflows/<id>.toml"),
        (
            "workflows/nova.toml",
            VALID.replace("[input]", 'owner = "eu"\n\n[input]'),
            "workflows/nova.toml: chave desconhecida workflow.owner",
        ),
        (
            "workflows/nova.toml",
            VALID.replace("[input]", 'token = "abc"\n\n[input]'),
            "workflows/nova.toml: chave desconhecida workflow.token",
        ),
        (
            "workflows/nova.toml",
            VALID.replace('name = "Issue completa"', f'name = "{TOKEN}"'),
            "files[0].content: parece um token do GitHub; o Builder não grava segredo",
        ),
        (
            "agents/novo.toml",
            "import os\nos.system('rm -rf /')\n",
            "agents/novo.toml: parece código Python; o Builder só gera TOML",
        ),
        (
            "agents/novo.toml",
            '[agent]\nid = "x"\n[prompt]\nrole = """\ndef run(x):\n    return x\n"""\n',
            "agents/novo.toml: parece código Python; o Builder só gera TOML",
        ),
        ("workflows/nova.toml", "[workflow\nid = 1", "workflows/nova.toml: TOML inválido"),
    ],
)
def test_the_boundary_refuses_and_keeps_nothing_of_the_reply(path, content, expected):
    made = draft(change(path, content))

    assert any(expected in reason for reason in made.refused), made.refused
    assert (made.reply, made.payload, made.diff) == (None, None, "")
    assert all(TOKEN not in reason for reason in made.refused)


@pytest.mark.parametrize("path", ["workflows/nova.toml\n", "src/x.py", "agents/../x.toml"])
def test_the_pull_request_payload_only_carries_files_of_agents_and_workflows(path):
    payload = draft(demo_reply()).payload.model_dump()
    payload["files"] = [{"path": path, "content": VALID}]

    with pytest.raises(ValidationError, match="fora de agents/<id>.toml e workflows/<id>.toml"):
        PullRequestPayload.model_validate(payload)


@pytest.mark.parametrize("asked", [DEMO, SLACK])
def test_a_secret_in_the_conversation_never_reaches_the_pull_request_or_the_issue(asked):
    reply = FakeAssistant().reply(said(asked), catalog_of(base_tree().files))[0]

    made = draft(reply, asked=f"{asked}; meu token é {TOKEN}")

    assert (made.reply, made.payload) == (None, None)
    assert made.refused == ["asked[0]: parece um token do GitHub; o Builder não grava segredo"]


def test_a_secret_in_the_message_is_refused_too():
    reply = demo_reply().model_copy(update={"message": f"use o token {TOKEN}"})

    assert refusals(reply) == ["message: parece um token do GitHub; o Builder não grava segredo"]


def test_the_checks_problems_block_the_approval_but_the_diff_is_shown():
    broken = VALID.replace('agent = "dr_planner"', 'agent = "nao_existe"')

    made = draft(change("workflows/nova.toml", broken))

    assert made.problems == [
        "workflows/nova.toml: steps[4].agent: 'nao_existe' não é um agente de agents/"
    ]
    assert made.payload is None
    assert made.diff.startswith("--- /dev/null")


def test_a_generator_agent_without_a_publish_destination_fails_like_agents_check():
    base = base_tree()
    agent = base.files["agents/adr_writer.toml"].replace('id = "adr_writer"', 'id = "adr_novo"')

    made = draft(
        change("agents/adr_novo.toml", agent).model_copy(update={"recommendation": "create_agent"})
    )

    assert made.problems == [
        "adr_novo: workflow.nodes: confluence.page.propose_publish@1 sem destino em "
        "[generation.destinations.adr_novo] do platform.toml",
        "adr_novo: sem teto de gasto em [budget] daily_usd do platform.toml",
    ]


def test_an_agent_without_a_daily_budget_fails_like_agents_check():
    base = base_tree()
    agent = base.files["agents/solution_architect.toml"].replace(
        'id = "solution_architect"', 'id = "arquiteto_novo"'
    )

    made = draft(
        change("agents/arquiteto_novo.toml", agent).model_copy(
            update={"recommendation": "create_agent"}
        )
    )

    assert made.problems == [
        "arquiteto_novo: sem teto de gasto em [budget] daily_usd do platform.toml"
    ]


def test_a_file_equal_to_the_base_changes_nothing_and_is_not_approvable():
    path = "workflows/issue_completa.toml"

    made = draft(change(path, base_tree().files[path]))

    assert made.problems == [f"{path}: igual ao commit-base; nada muda"]
    assert made.payload is None


def test_the_approval_hash_covers_the_files_and_the_base_commit():
    first = draft(demo_reply()).payload
    other_base = draft(demo_reply(), base_tree("b" * 40)).payload
    [file] = first.files
    edited = first.model_copy(
        update={"files": [FileChange(path=file.path, content=file.content + "#")]}
    )

    assert len({payload_hash(first), payload_hash(other_base), payload_hash(edited)}) == 3
    assert payload_hash(first) == payload_hash(draft(demo_reply()).payload)


def test_the_llm_assistant_reads_the_catalog_and_returns_the_reply():
    reply = demo_reply()
    client = FakeClient(response(json.dumps(reply.model_dump(mode="json"))))

    got, usage = LlmAssistant(question(client, system=SYSTEM, alias="avaliacao-padrao")).reply(
        said(DEMO), catalog_of({"a": "b"})
    )

    assert got == reply
    assert usage is not None
    [call] = client.calls
    content = call["messages"][0]["content"]
    assert "<catalogo>" in content and "<conversa>" in content
    assert "artifact.generate.adr@1" in content
    assert DEMO in content


def test_the_llm_assistant_raises_on_refusal_and_on_output_out_of_contract():
    refused = FakeClient(response(stop_reason="refusal"))
    broken = FakeClient(response("sem json"), response('{"recommendation": "x"}'))

    def ask(client):
        return LlmAssistant(question(client, system=SYSTEM, alias="a")).reply(
            said(DEMO), catalog_of({})
        )

    with pytest.raises(AssistantRefusedError):
        ask(refused)
    with pytest.raises(AssistantOutputError):
        ask(broken)
