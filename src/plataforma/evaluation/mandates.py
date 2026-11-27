from datetime import date
from pathlib import Path

import yaml
from pydantic import ValidationError

from plataforma.config import ConfigError
from plataforma.evaluation.types import Mandate


def load_mandates(directory: Path) -> list[Mandate]:
    if not directory.is_dir():
        raise ConfigError(f"diretório de Mandates não encontrado: {directory}")
    mandates: list[Mandate] = []
    problems: list[str] = []
    for path in sorted(directory.glob("*.yaml")):
        try:
            mandates.append(Mandate.model_validate(yaml.safe_load(path.read_text("utf-8"))))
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


def is_applicable(mandate: Mandate, project: str, issue_type: str, today: date) -> bool:
    scope = mandate.scope
    return (
        mandate.status == "approved"
        and mandate.valid_from <= today
        and (mandate.valid_to is None or today < mandate.valid_to)
        and (scope.projects is None or project in scope.projects)
        and (scope.issue_types is None or issue_type in scope.issue_types)
    )


def select_applicable(
    mandates: list[Mandate], project: str, issue_type: str, today: date
) -> list[Mandate]:
    return [mandate for mandate in mandates if is_applicable(mandate, project, issue_type, today)]
