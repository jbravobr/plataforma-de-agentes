"""Agente dr_planner: plano de desastre e recuperação (DR) com o diagrama de infra de DR."""

import re
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Annotated, Literal

from pydantic import Field

from plataforma.confluence.storage import bullets, heading, paragraphs, table
from plataforma.diagrams.examples import EXAMPLES
from plataforma.diagrams.model import (
    DIAGRAM_ADAPTER,
    DiagramModel,
    InfraCloudDiagram,
    InfraOnpremDiagram,
    Text,
)
from plataforma.diagrams.text import to_text
from plataforma.domain import Frozen
from plataforma.evaluation.prompt import parse_json
from plataforma.generation.figures import NO_SVGS, Svgs, figure_body
from plataforma.generation.types import Artifact, GenerationContext
from plataforma.generators.adr import LongText
from plataforma.generators.prompt import request
from plataforma.generators.spec import Ask, GeneratorSpec, NoOptions, without_problems

Strategy = Literal["backup_restore", "pilot_light", "warm_standby", "multi_site_active"]
STRATEGIES: dict[Strategy, str] = {
    "backup_restore": "backup e restore",
    "pilot_light": "pilot light",
    "warm_standby": "warm standby",
    "multi_site_active": "multi-site ativo",
}
TestKind = Literal["tabletop", "simulacao", "failover_parcial", "failover_completo"]
TEST_KINDS: dict[TestKind, str] = {
    "tabletop": "exercício de mesa",
    "simulacao": "simulação",
    "failover_parcial": "failover parcial",
    "failover_completo": "failover completo",
}
Minutes = Annotated[int, Field(ge=0, le=525_600)]
InfraDiagram = Annotated[InfraCloudDiagram | InfraOnpremDiagram, Field(discriminator="kind")]


def duration(minutes: int) -> str:
    for size, unit in ((1440, "d"), (60, "h")):
        if minutes and minutes % size == 0:
            return f"{minutes // size} {unit}"
    return f"{minutes} min"


class Backup(Frozen):
    location: Text = Field(description="Onde ficam as cópias (ex.: bucket em outra região).")
    retention: Text = Field(description="Por quanto tempo as cópias ficam (ex.: 35 dias).")
    interval_minutes: int | None = Field(
        default=None,
        gt=0,
        description="De quanto em quanto tempo sai uma cópia, em minutos; omita se não se sabe.",
    )


class CoveredService(Frozen):
    name: Text
    tier: Literal[0, 1, 2, 3] = Field(description="Criticidade: 0 é o mais crítico, 3 o menos.")
    rto_minutes: Minutes = Field(description="RTO: tempo máximo até o serviço voltar, em minutos.")
    rpo_minutes: Minutes = Field(description="RPO: perda máxima de dados aceita, em minutos.")
    dependencies: list[Text] = Field(default_factory=list)
    strategy: Strategy
    backup: Backup | None = None

    def line(self) -> str:
        backup = self.backup
        parts = [
            f"tier {self.tier}",
            f"RTO {duration(self.rto_minutes)}",
            f"RPO {duration(self.rpo_minutes)}",
            f"estratégia {STRATEGIES[self.strategy]}",
        ]
        if backup:
            interval = backup.interval_minutes
            every = f", a cada {duration(interval)}" if interval else ""
            parts.append(f"backup em {backup.location}{every}, retenção {backup.retention}")
        if self.dependencies:
            parts.append("depende de " + ", ".join(self.dependencies))
        return f"- {self.name}: " + "; ".join(parts)


class RunbookStep(Frozen):
    step: int = Field(ge=1)
    action: LongText
    owner: Text = Field(description="Responsável: o papel ou time que executa o passo.")
    success_criterion: Text = Field(description="Como saber que o passo deu certo.")


class DrRole(Frozen):
    name: Text
    responsibilities: Text


class DrTest(Frozen):
    kind: TestKind
    frequency: Text = Field(description="Ex.: semestral, a cada mudança de infraestrutura.")


class DrDraft(Frozen):
    """O plano como o modelo escreve; issue e links vêm do código."""

    scope: LongText = Field(description="O sistema, os ambientes e o que fica fora do plano.")
    services: list[CoveredService] = Field(min_length=1)
    scenarios: list[Text] = Field(min_length=1, description="Cenários de desastre cobertos.")
    failover: list[RunbookStep] = Field(min_length=1)
    failback: list[RunbookStep] = Field(min_length=1)
    roles: list[DrRole] = Field(min_length=1)
    communication: LongText = Field(description="Quem avisa quem, por qual canal e quando.")
    tests: list[DrTest] = Field(min_length=1, description="Plano de teste do DR.")
    risks: list[Text] = Field(default_factory=list, description="Riscos e lacunas conhecidos.")
    diagram: InfraDiagram = Field(
        description="Infraestrutura de DR: o site principal e o de recuperação."
    )


def _numbering(runbook: str, steps: Sequence[RunbookStep]) -> list[str]:
    counts = Counter(step.step for step in steps)
    repeated = [f"{runbook}: passo {n} repetido" for n, c in sorted(counts.items()) if c > 1]
    missing = [
        f"{runbook}: falta o passo {n}; os passos vão de 1 a {len(steps)}"
        for n in range(1, len(steps) + 1)
        if n not in counts
    ]
    return repeated + missing


def _runbook(steps: Sequence[RunbookStep]) -> list[RunbookStep]:
    return sorted(steps, key=lambda step: step.step)


class DrPlan(Artifact, DrDraft):
    KIND = "plano_dr"
    LABEL = "Plano de DR"
    SECTIONS = (
        "escopo",
        "servicos",
        "cenarios",
        "failover",
        "failback",
        "papeis",
        "comunicacao",
        "testes",
        "riscos",
        "diagrama",
    )

    issue_key: str
    sources: list[str] = Field(default_factory=list, description="URLs das páginas lidas.")

    def problems(self) -> list[str]:
        names = Counter(" ".join(s.name.casefold().split()) for s in self.services)
        repeated = [f"serviço '{name}' repetido" for name, count in names.items() if count > 1]
        backups = [
            f"serviço '{s.name}': uma cópia a cada {duration(s.backup.interval_minutes)} pode "
            f"perder mais dados que o RPO de {duration(s.rpo_minutes)}"
            for s in self.services
            if s.backup and s.backup.interval_minutes and s.backup.interval_minutes > s.rpo_minutes
        ]
        return [
            *repeated,
            *backups,
            *_numbering("failover", self.failover),
            *_numbering("failback", self.failback),
        ]

    @staticmethod
    def _steps_text(steps: Sequence[RunbookStep]) -> str:
        return "\n".join(
            f"{s.step}. {s.action} (responsável: {s.owner}; sucesso: {s.success_criterion})"
            for s in _runbook(steps)
        )

    def sections(self) -> dict[str, str]:
        """`riscos` fica vazio quando o plano não registra risco nem lacuna."""
        return {
            "escopo": self.scope,
            "servicos": "\n".join(service.line() for service in self.services),
            "cenarios": "\n".join(f"- {scenario}" for scenario in self.scenarios),
            "failover": self._steps_text(self.failover),
            "failback": self._steps_text(self.failback),
            "papeis": "\n".join(f"- {role.name}: {role.responsibilities}" for role in self.roles),
            "comunicacao": self.communication,
            "testes": "\n".join(
                f"- {TEST_KINDS[test.kind]}: {test.frequency}" for test in self.tests
            ),
            "riscos": "\n".join(f"- {risk}" for risk in self.risks),
            "diagrama": to_text(self.diagram),
        }

    def figures(self) -> dict[str, DiagramModel]:
        return {f"{self.issue_key}-dr-{self.diagram.kind}": self.diagram}

    def page_body(self, svgs: Svgs = NO_SVGS) -> str:
        def runbook(steps: Sequence[RunbookStep]) -> str:
            rows = [
                [str(s.step), s.action, s.owner, s.success_criterion] for s in _runbook(steps)
            ]
            return table(["Passo", "Ação", "Responsável", "Critério de sucesso"], rows)

        def service_row(service: CoveredService) -> list[str]:
            backup = service.backup
            copies = "—"
            if backup:
                every = duration(backup.interval_minutes) if backup.interval_minutes else "?"
                copies = f"{backup.location}; a cada {every}; retenção {backup.retention}"
            return [
                service.name,
                str(service.tier),
                duration(service.rto_minutes),
                duration(service.rpo_minutes),
                STRATEGIES[service.strategy],
                copies,
                ", ".join(service.dependencies) or "—",
            ]

        services = table(
            ["Serviço", "Tier", "RTO", "RPO", "Estratégia", "Backup", "Dependências"],
            [service_row(service) for service in self.services],
        )
        figures = "".join(
            figure_body(name, model, svgs.get(name)) for name, model in self.figures().items()
        )
        tests = [f"{TEST_KINDS[test.kind]}: {test.frequency}" for test in self.tests]
        roles = [f"{role.name}: {role.responsibilities}" for role in self.roles]
        return "".join(
            [
                paragraphs(f"Issue: {self.issue_key}"),
                heading("Escopo"),
                paragraphs(self.scope),
                heading("Serviços cobertos"),
                services,
                heading("Cenários de desastre"),
                bullets(self.scenarios),
                heading("Infraestrutura de DR"),
                figures,
                heading("Runbook de failover"),
                runbook(self.failover),
                heading("Runbook de failback"),
                runbook(self.failback),
                heading("Papéis e comunicação"),
                bullets(roles),
                paragraphs(self.communication),
                heading("Plano de teste"),
                bullets(tests),
                heading("Riscos e lacunas"),
                bullets(self.risks) or paragraphs("Nenhum risco ou lacuna registrado."),
                heading("Links"),
                bullets([f"Issue {self.issue_key}", *self.sources]),
            ]
        )


def plan(draft: DrDraft, context: GenerationContext) -> DrPlan:
    return DrPlan(
        **dict(draft),
        issue_key=context.issue.issue_key,
        sources=[page.url for page in context.pages],
    )


_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
ONPREM_WORDS = ("datacenter", "data center", "on-prem", "on premises", "rack")
RISK_WORDS = ("risco", "lacuna")


def _texts(context: GenerationContext) -> list[str]:
    description = context.issue.fields.get("description") or ""
    return [description, *(page.text for page in context.pages)]


def _sentences_with(texts: list[str], words: tuple[str, ...]) -> list[str]:
    found = (
        sentence.strip()
        for text in texts
        for sentence in _SENTENCE.split(text)
        if any(word in sentence.casefold() for word in words)
    )
    return list(dict.fromkeys(sentence[:300] for sentence in found if sentence))


def fake_dr(context: GenerationContext, options: NoOptions) -> DrPlan:
    """Plano de exemplo, determinístico: escopo da descrição da issue; serviços, runbooks e
    testes fixos de exemplo; riscos são as frases da issue e das páginas que falam de risco ou
    lacuna (nenhuma: lista vazia); diagrama on-premises de exemplo quando o texto fala de
    datacenter, senão o de nuvem. Prova o encanamento, não planeja nada."""
    issue = context.issue
    summary = " ".join((issue.fields.get("summary") or issue.issue_key).split())
    texts = _texts(context)
    onprem = any(word in text.casefold() for text in texts for word in ONPREM_WORDS)
    kind = "infra_onprem" if onprem else "infra_cloud"
    title = f"{summary} — DR (exemplo)"[:300]
    diagram = DIAGRAM_ADAPTER.validate_python({**EXAMPLES[kind].model_dump(), "title": title})
    owner = "Time de plataforma (exemplo)"
    draft = DrDraft(
        scope=(issue.fields.get("description") or "").strip()
        or f"[a definir pelo time: escopo do DR de {summary}]",
        services=[
            CoveredService(
                name="Banco de dados (exemplo)",
                tier=0,
                rto_minutes=60,
                rpo_minutes=15,
                strategy="warm_standby",
                backup=Backup(
                    location="[exemplo] cópia em outra região",
                    retention="35 dias",
                    interval_minutes=15,
                ),
            ),
            CoveredService(
                name="API (exemplo)",
                tier=1,
                rto_minutes=120,
                rpo_minutes=60,
                strategy="pilot_light",
                dependencies=["Banco de dados (exemplo)"],
            ),
        ],
        scenarios=["[exemplo] Perda do site principal", "[exemplo] Corrupção de dados"],
        failover=[
            RunbookStep(
                step=1,
                action="[exemplo] Declarar o desastre e abrir a sala de crise",
                owner="Coordenador do incidente (exemplo)",
                success_criterion="Sala aberta e times avisados",
            ),
            RunbookStep(
                step=2,
                action="[exemplo] Promover a réplica do banco no site de recuperação",
                owner=owner,
                success_criterion="Banco aceita escrita no site de recuperação",
            ),
            RunbookStep(
                step=3,
                action="[exemplo] Subir a API no site de recuperação e virar o DNS",
                owner=owner,
                success_criterion="Health check da API verde pelo DNS público",
            ),
        ],
        failback=[
            RunbookStep(
                step=1,
                action="[exemplo] Ressincronizar o banco do site principal",
                owner=owner,
                success_criterion="Réplica sem atraso",
            ),
            RunbookStep(
                step=2,
                action="[exemplo] Voltar o DNS para o site principal na janela combinada",
                owner=owner,
                success_criterion="Tráfego no site principal sem erro",
            ),
        ],
        roles=[
            DrRole(
                name="Coordenador do incidente (exemplo)",
                responsibilities="Declara o desastre e decide o failover e o failback",
            ),
            DrRole(name=owner, responsibilities="Executa os runbooks"),
        ],
        communication="[exemplo] O coordenador avisa as áreas no canal de incidentes a cada "
        "30 minutos até o fim do failback.",
        tests=[
            DrTest(kind="tabletop", frequency="semestral"),
            DrTest(kind="failover_parcial", frequency="anual"),
        ],
        risks=_sentences_with(texts, RISK_WORDS),
        diagram=diagram,
    )
    return plan(draft, context)


RULES = """\
- "scope": o sistema, os ambientes e o que fica fora do plano.
- "services": cada serviço coberto, com "tier" (0 é o mais crítico), "rto_minutes" e \
"rpo_minutes" (os dois, sempre, em minutos), "strategy" (backup_restore, pilot_light, \
warm_standby ou multi_site_active), as dependências e, quando há cópia, "backup" com local, \
retenção e "interval_minutes". Nomes de serviço não se repetem.
- O intervalo entre cópias não passa do RPO: "interval_minutes" maior que "rpo_minutes" perde \
mais dados que o aceito. Ajuste a estratégia ou o intervalo, ou registre a lacuna em "risks".
- "scenarios": os cenários de desastre cobertos (perda de região ou de datacenter, corrupção \
de dados, ransomware...).
- "failover" e "failback": passos com "step" de 1 até o número de passos, sem repetir nem \
pular; cada um com "action", "owner" (o papel ou time que executa) e "success_criterion" (como \
saber que o passo deu certo).
- "roles": papéis e responsabilidades; "communication": quem avisa quem, por qual canal e \
quando.
- "tests": pelo menos um teste do plano, com "kind" (tabletop, simulacao, failover_parcial ou \
failover_completo) e "frequency".
- "risks": riscos e lacunas, um por item. RTO, RPO ou intervalo que a issue e as páginas não \
dizem: use a sua melhor estimativa e registre em "risks" que o time precisa confirmar.
- "diagram": um diagrama "infra_cloud" ou "infra_onprem" com o site principal e o de \
recuperação como grupos e a replicação e o backup como arestas. Ids únicos que começam com \
letra; "group" e "parent" apontam para grupos declarados; arestas só entre nós declarados; não \
preencha "icon".
- Não escreva a issue nem links: o servidor preenche.\
"""


def dr_request(context: GenerationContext) -> str:
    task = (
        "Escreva o plano de desastre e recuperação (DR) do sistema que a issue descreve, a "
        "partir da issue e das páginas do Confluence abaixo."
    )
    return request(task, RULES, DrDraft.model_json_schema(), context)


def dr_parser(context: GenerationContext) -> Callable[[str], DrPlan]:
    return lambda text: without_problems(plan(parse_json(text, DrDraft), context))


def write_dr(ask: Ask, context: GenerationContext, options: NoOptions) -> DrPlan:
    return ask(dr_request(context), dr_parser(context))


DR = GeneratorSpec(
    version="plano-dr-v1",
    artifact_type=DrPlan,
    options_type=NoOptions,
    fake=fake_dr,
    write=write_dr,
)
