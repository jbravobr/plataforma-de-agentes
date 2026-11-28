from datetime import date
from pathlib import Path
from typing import Protocol

import yaml
from pydantic import ValidationError

from plataforma.config import ConfigError
from plataforma.evaluation.types import Mandate

FIRST_AGENT = "solution_architect"
"""Agente das regras escritas antes de a regra dizer a quais agentes vale."""


def _read(path: Path) -> Mandate:
    data = yaml.safe_load(path.read_text("utf-8"))
    if isinstance(data, dict):
        data.setdefault("agents", [FIRST_AGENT])
    return Mandate.model_validate(data)


def load_mandates(directory: Path) -> list[Mandate]:
    """Os YAML de `directory`; arquivo sem `agents` vale para o solution_architect."""
    if not directory.is_dir():
        raise ConfigError(f"diretório de Mandates não encontrado: {directory}")
    mandates: list[Mandate] = []
    problems: list[str] = []
    for path in sorted(directory.glob("*.yaml")):
        try:
            mandates.append(_read(path))
        except (yaml.YAMLError, ValidationError) as exc:
            problems.append(f"{path.name}: {exc}")
    seen: set[str] = set()
    for mandate in mandates:
        if mandate.id in seen:
            problems.append(f"Mandate {mandate.id} definido em mais de um arquivo")
        seen.add(mandate.id)
    if problems:
        raise ConfigError("Mandates inválidos:\n" + "\n".join(problems))
    return mandates


def in_force(mandate: Mandate, today: date) -> bool:
    return (
        mandate.status == "approved"
        and mandate.valid_from <= today
        and (mandate.valid_to is None or today < mandate.valid_to)
    )


def is_applicable(mandate: Mandate, project: str, issue_type: str, today: date) -> bool:
    scope = mandate.scope
    return (
        in_force(mandate, today)
        and (scope.projects is None or project in scope.projects)
        and (scope.issue_types is None or issue_type in scope.issue_types)
    )


def select_applicable(
    mandates: list[Mandate], project: str, issue_type: str, today: date
) -> list[Mandate]:
    return [mandate for mandate in mandates if is_applicable(mandate, project, issue_type, today)]


def active_mandates(mandates: list[Mandate], today: date) -> list[Mandate]:
    """Aprovados e vigentes em `today`; de cada id, só a maior versão. Ordem por id."""
    best: dict[str, Mandate] = {}
    for mandate in mandates:
        current = best.get(mandate.id)
        if in_force(mandate, today) and (current is None or mandate.version > current.version):
            best[mandate.id] = mandate
    return [best[mandate_id] for mandate_id in sorted(best)]


def for_agent(mandates: list[Mandate], agent_id: str) -> list[Mandate]:
    return [mandate for mandate in mandates if agent_id in mandate.agents]


class MandateCatalog(Protocol):
    """O catálogo que a avaliação lê. Quem roda por muito tempo (API, worker) pergunta a cada
    uso, para uma aprovação valer sem reinício."""

    def active(self, today: date, agent_id: str) -> list[Mandate]:
        """Os vigentes em `today` cuja versão vigente lista `agent_id` em `agents`."""
        ...

    def get(self, mandate_id: str, version: int) -> Mandate | None: ...


class StaticCatalog:
    """Catálogo fixo em memória: os YAML de mandates/ na CLI `evaluate --snapshot` e nos
    testes."""

    def __init__(self, mandates: list[Mandate]):
        self._mandates = mandates

    @classmethod
    def from_yaml(cls, directory: Path) -> "StaticCatalog":
        return cls(load_mandates(directory))

    def active(self, today: date, agent_id: str) -> list[Mandate]:
        return for_agent(active_mandates(self._mandates, today), agent_id)

    def get(self, mandate_id: str, version: int) -> Mandate | None:
        return next((m for m in self._mandates if (m.id, m.version) == (mandate_id, version)), None)
