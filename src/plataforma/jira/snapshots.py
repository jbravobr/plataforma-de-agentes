from pathlib import Path

import yaml
from pydantic import ValidationError

from plataforma.config import ConfigError
from plataforma.evaluation.types import IssueSnapshot
from plataforma.gabarito.bundle import Bundle


def _snapshots_in(path: Path) -> list[IssueSnapshot]:
    """Um arquivo é um snapshot solto ou um gabarito (bundle) com snapshots nos casos."""
    try:
        data = yaml.safe_load(path.read_text("utf-8"))
        if isinstance(data, dict) and "suite" in data:
            return [case.snapshot for case in Bundle.model_validate(data).cases]
        return [IssueSnapshot.model_validate(data)]
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"{path}: snapshot inválido: {exc}") from exc


def load_snapshot_dir(directory: Path) -> list[IssueSnapshot]:
    """JIRA_ACCESS=snapshot (só local): issues lidas de YAML, sem Jira, pela chave."""
    if not directory.is_dir():
        raise ConfigError(f"diretório de snapshots não encontrado: {directory}")
    by_key: dict[str, IssueSnapshot] = {}
    for path in sorted(directory.glob("*.yaml")):
        for snapshot in _snapshots_in(path):
            known = by_key.get(snapshot.issue_key)
            if known and known.content_hash() != snapshot.content_hash():
                raise ConfigError(
                    f"{snapshot.issue_key} aparece com conteúdos diferentes em {directory}"
                )
            by_key[snapshot.issue_key] = snapshot
    return list(by_key.values())
