"""O assistente do Builder: lê o catálogo (Skills do registro e os TOML do commit-base, só
leitura) e a conversa, e devolve a resposta (`BuilderReply`). O LLM fala pela mesma interface
de modelo dos avaliadores (LiteLLM ou Anthropic, por alias). O fake é determinístico: cobre o
pedido da demo (workflow com ADR e diagramas) e o pedido que exige uma Skill que não existe."""

import tomllib
import unicodedata
from collections.abc import Mapping
from typing import Any, Protocol

from plataforma.builder.types import BuilderReply, FileChange, Message, MissingSkill
from plataforma.config import ConfigError, PlatformConfig
from plataforma.domain import DomainError, Frozen
from plataforma.evaluation.llm import JsonQuestion, Refused, anthropic_client, resolve_model
from plataforma.evaluation.ports import Usage
from plataforma.evaluation.prompt import OutputError, data_block, parse_json
from plataforma.skills import ROUTERS, SKILLS
from plataforma.workflow import fields_of, type_name


class SkillEntry(Frozen):
    id: str
    purpose: str
    effect: str
    requires_approval: bool
    input: list[str]
    output: list[str]


class Catalog(Frozen):
    """O que o assistente lê: as Skills e os roteadores do registro, e o texto de cada TOML de
    agents/ e workflows/ no commit-base, pelo caminho."""

    skills: list[SkillEntry]
    routers: list[str]
    files: dict[str, str]

    def ids(self, directory: str) -> set[str]:
        prefix = f"{directory}/"
        return {
            path.removeprefix(prefix).removesuffix(".toml")
            for path in self.files
            if path.startswith(prefix)
        }


def catalog_of(files: Mapping[str, str]) -> Catalog:
    def described(contract) -> list[str]:
        return [
            f"{name}: {type_name(kind)}{'' if required else ' (opcional)'}"
            for name, (kind, required) in fields_of(contract).items()
        ]

    skills = [
        SkillEntry(
            id=spec.id,
            purpose=spec.purpose,
            effect=spec.effect,
            requires_approval=spec.requires_approval,
            input=described(spec.input),
            output=described(spec.output),
        )
        for spec in SKILLS.values()
    ]
    return Catalog(skills=skills, routers=sorted(ROUTERS), files=dict(files))


class AssistantRefusedError(DomainError):
    """O modelo recusou responder."""


class AssistantOutputError(DomainError):
    """O modelo não devolveu a resposta no formato pedido, nem depois do reparo."""


class Assistant(Protocol):
    """`reply` devolve a resposta e o uso de tokens da chamada (None no fake)."""

    model_alias: str | None

    def reply(
        self, messages: list[Message], catalog: Catalog
    ) -> tuple[BuilderReply, Usage | None]: ...


# -- fake --------------------------------------------------------------------


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return " " + "".join(char for char in folded if not unicodedata.combining(char)) + " "


STEPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("adr", "artifact.generate.adr@1", (" adr", "decisao de arquitetura")),
    ("diagramas", "artifact.generate.diagrams@1", ("diagrama",)),
    ("dr", "artifact.generate.dr@1", ("plano de dr", "recuperacao de desastre")),
)
"""Passo, a Skill que gera o artefato dele e as palavras do pedido que o pedem, na ordem em que
o workflow os roda. O agente de cada passo sai do catálogo: o que tem a Skill no workflow."""
GENERATED_BEFORE: dict[str, tuple[str, ...]] = {"diagramas": ("adr",), "dr": ("adr", "diagramas")}
"""De que passos anteriores cada passo recebe o artefato no contexto."""
LABELS = {"adr": "ADR", "diagramas": "diagramas", "dr": "plano de DR"}
MISSING: tuple[tuple[tuple[str, ...], MissingSkill], ...] = (
    (
        ("slack",),
        MissingSkill(
            id="slack.message.post@1",
            purpose="Postar uma mensagem num canal do Slack.",
            effect="write",
            contract="Lê o canal e o texto da mensagem; devolve o link da mensagem postada.",
        ),
    ),
    (
        ("teams",),
        MissingSkill(
            id="teams.message.post@1",
            purpose="Postar uma mensagem num canal do Microsoft Teams.",
            effect="write",
            contract="Lê o canal e o texto da mensagem; devolve o link da mensagem postada.",
        ),
    ),
    (
        (" e-mail", " email"),
        MissingSkill(
            id="email.message.send@1",
            purpose="Enviar um e-mail com o resultado do agente.",
            effect="write",
            contract="Lê os destinatários, o assunto e o corpo; devolve o id da mensagem.",
        ),
    ),
)
"""Capacidades que nenhuma Skill do registro tem, pelas palavras do pedido."""


def _toml_list(values: list[str]) -> str:
    return "[" + ", ".join(f'"{value}"' for value in values) + "]"


def generators(catalog: Catalog) -> dict[str, str]:
    """A Skill de geração de cada agente do catálogo: Skill -> id do agente."""
    found: dict[str, str] = {}
    for path, text in sorted(catalog.files.items()):
        if path.startswith("agents/"):
            data = tomllib.loads(text)
            for skill in data.get("workflow", {}).get("nodes", {}).values():
                found.setdefault(skill, data["agent"]["id"])
    return found


def workflow_toml(
    workflow_id: str, name: str, description: str, steps: dict[str, str]
) -> str:
    """`steps`: passo -> agente, na ordem do workflow."""
    lines = [
        "[workflow]",
        f'id = "{workflow_id}"',
        'version = "1.0.0"',
        f'name = "{name}"',
        f'description = "{description}"',
        "",
        "[input]",
        'kind = "issue"',
    ]
    for step, agent in steps.items():
        lines += ["", "[[steps]]", f'id = "{step}"', f'agent = "{agent}"']
        inputs = [source for source in GENERATED_BEFORE.get(step, ()) if source in steps]
        if inputs:
            lines.append(f"inputs = {_toml_list(inputs)}")
    return "\n".join(lines) + "\n"


CLARIFY = BuilderReply(
    recommendation="clarify",
    title="Pedido ao Builder",
    message="Não entendi o que mudar. Diga que artefatos o workflow gera (ADR, diagramas, "
    "plano de DR) ou que capacidade nova você precisa.",
)


class FakeAssistant:
    """Sem modelo: responde de forma determinística à mensagem mais recente da pessoa que pede
    algo que ele reconhece ("refaça" volta ao pedido anterior)."""

    model_alias: str | None = None

    def reply(self, messages: list[Message], catalog: Catalog) -> tuple[BuilderReply, None]:
        asked = (_plain(m.text) for m in reversed(messages) if m.role == "person")
        found = next(
            (reply for text in asked if (reply := self._read(text, catalog)) is not CLARIFY),
            CLARIFY,
        )
        return found, None

    def _read(self, asked: str, catalog: Catalog) -> BuilderReply:
        for words, skill in MISSING:
            if any(word in asked for word in words):
                return self._missing(skill)
        agents = generators(catalog)
        steps = {
            step: agents[skill]
            for step, skill, words in STEPS
            if skill in agents and any(word in asked for word in words)
        }
        if "workflow" in asked and steps:
            return self._workflow(steps, catalog, epics=" epic" in asked)
        return CLARIFY

    @staticmethod
    def _missing(skill: MissingSkill) -> BuilderReply:
        return BuilderReply(
            recommendation="missing_skill",
            title=f"Solicitação de implementação: Skill {skill.id}",
            message=f"Nenhuma Skill do catálogo faz isto: {skill.purpose[0].lower()}"
            f"{skill.purpose[1:]} Skill nova é código revisado por pessoa desenvolvedora, então "
            "recomendo abrir a solicitação de implementação. Depois que ela existir, um agente "
            "pode usá-la pelo TOML.",
            missing_skill=skill,
        )

    @staticmethod
    def _workflow(steps: dict[str, str], catalog: Catalog, epics: bool) -> BuilderReply:
        workflow_id = "_".join(steps)
        exists = workflow_id in catalog.ids("workflows")
        labels = [LABELS[step] for step in steps]
        named = " e ".join([", ".join(labels[:-1]), labels[-1]] if len(labels) > 1 else labels)
        description = (
            f"Só {named}: cada artefato vem do passo anterior e só chega ao Confluence com "
            "aprovação."
        )
        message = (
            f"Recomendo {'alterar o' if exists else 'criar um'} workflow `{workflow_id}` com os "
            f"passos {', '.join(steps)}, todos com agentes que já existem; cada passo gerador "
            "recebe os artefatos dos anteriores no contexto."
        )
        if epics:
            message += (
                " O workflow roda na issue que você escolher: a condição `when` desta fase só "
                "olha o resultado de passos anteriores e não filtra por tipo de issue, então use-o "
                "nas Epics."
            )
        content = workflow_toml(workflow_id, named[0].upper() + named[1:], description, steps)
        return BuilderReply(
            recommendation="change_workflow" if exists else "create_workflow",
            title=f"feat(workflows): workflow {workflow_id} ({named})",
            message=message,
            files=[FileChange(path=f"workflows/{workflow_id}.toml", content=content)],
        )


# -- LLM ---------------------------------------------------------------------

SYSTEM = """Você é o Builder de uma plataforma de agentes. Uma pessoa descreve o que quer e você
recomenda criar ou alterar um workflow ou um agente, escrevendo só arquivos TOML, ou informa a
Skill que falta. Você lê o catálogo e não executa nada.

Regras:
- Escreva só `agents/<id>.toml` ou `workflows/<id>.toml`, sempre o arquivo inteiro.
- Use só as chaves dos TOML do catálogo; nenhuma chave nova.
- Nós de agente são Skills do catálogo; Skill com efeito write vem depois de core.approval@1.
- Passo de workflow cita um agente que existe; `when` é `always` ou
  `step.<id>.overall in [pass, fail, inconclusive]` (agente de avaliação) ou
  `step.<id>.status in [applied, rejected, expired, failed, stale]` (agente gerador);
  `inputs` só cita passos geradores anteriores.
- Nunca escreva código Python, segredo, token ou senha.
- Se nenhuma Skill do catálogo faz o que o pedido exige, responda missing_skill com a Skill
  proposta (id domínio.capacidade@1, propósito, efeito read|propose|write, contrato).
- Se o pedido não basta para decidir, responda clarify com a pergunta em `message`.

Responda só com um objeto JSON:
{"recommendation": "create_workflow" | "change_workflow" | "create_agent" | "change_agent" |
 "missing_skill" | "clarify",
 "message": "explicação para a pessoa, em português",
 "title": "título do PR ou da issue",
 "files": [{"path": "workflows/<id>.toml", "content": "<TOML inteiro>"}],
 "missing_skill": null | {"id": "...", "purpose": "...", "effect": "write", "contract": "..."}}
`files` só com create_* e change_*; `missing_skill` só com missing_skill."""


def _reply(text: str) -> BuilderReply:
    return parse_json(text, BuilderReply)


class LlmAssistant:
    def __init__(self, question: JsonQuestion, model_alias: str):
        self._question = question
        self.model_alias = model_alias

    def reply(self, messages: list[Message], catalog: Catalog) -> tuple[BuilderReply, Usage]:
        conversation = [{"role": m.role, "text": m.text} for m in messages]
        content = "\n\n".join(
            [
                "Responda à última mensagem da pessoa.",
                data_block("catalogo", catalog.model_dump(mode="json")),
                data_block("conversa", conversation),
            ]
        )
        result, usage = self._question.ask(content, _reply)
        match result:
            case Refused():
                raise AssistantRefusedError("o modelo recusou responder ao pedido")
            case OutputError():
                raise AssistantOutputError(f"o modelo não devolveu a resposta pedida: {result}")
        return result, usage


def build_assistant(config: PlatformConfig, fake: bool, env: Mapping[str, str]) -> Any:
    """O fake, ou o LLM do alias de [builder] (sem ele, o de avaliação de [models])."""
    if fake:
        return FakeAssistant()
    if config.builder is None:
        raise ConfigError("o Builder precisa de [builder] no platform.toml")
    client, base_url = anthropic_client(env)
    alias = config.builder.model or config.models.evaluation
    question = JsonQuestion(
        client,
        model=resolve_model(config.models, alias, base_url),
        max_tokens=config.models.max_tokens,
        effort=config.models.effort,
        system=SYSTEM,
    )
    return LlmAssistant(question, alias)
