from datetime import date
from pathlib import Path

import pytest
from builders import TODAY, mandate

from plataforma.config import ConfigError
from plataforma.evaluation.mandates import is_applicable, load_mandates, select_applicable

ROOT = Path(__file__).resolve().parents[1]


def test_repo_mandates_load_and_are_examples_from_the_pdf():
    mandates = {m.id: m for m in load_mandates(ROOT / "mandates") if m.id.startswith("ARQ-")}

    assert set(mandates) == {"ARQ-014", "ARQ-021"}
    assert all(m.agents == ["solution_architect"] for m in mandates.values())
    assert (mandates["ARQ-014"].version, mandates["ARQ-021"].version) == (3, 2)
    assert all(m.example and m.status == "approved" for m in mandates.values())
    assert mandates["ARQ-021"].fields == ["acceptance_criteria"]


def test_invalid_yaml_reports_file_name(tmp_path):
    (tmp_path / "ruim.yaml").write_text("id: X\nversion: zero\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="ruim.yaml"):
        load_mandates(tmp_path)


def test_duplicate_id_is_config_error(tmp_path):
    body = (ROOT / "mandates" / "ARQ-014.yaml").read_text("utf-8")
    (tmp_path / "a.yaml").write_text(body, encoding="utf-8")
    (tmp_path / "b.yaml").write_text(body, encoding="utf-8")

    with pytest.raises(ConfigError, match="mais de um arquivo"):
        load_mandates(tmp_path)


def test_missing_directory_is_config_error(tmp_path):
    with pytest.raises(ConfigError, match="não encontrado"):
        load_mandates(tmp_path / "nada")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, True),
        ({"status": "draft"}, False),
        ({"status": "retired"}, False),
        ({"valid_from": date(2026, 11, 28)}, False),
        ({"valid_from": TODAY}, True),
        ({"valid_to": TODAY}, False),
        ({"valid_to": date(2026, 11, 28)}, True),
        ({"projects": ["PSR"]}, True),
        ({"projects": ["OPS"]}, False),
        ({"issue_types": ["Story"]}, True),
        ({"issue_types": ["Epic"]}, False),
    ],
)
def test_is_applicable(kwargs, expected):
    assert is_applicable(mandate(**kwargs), "PSR", "Story", TODAY) is expected


def test_select_applicable_keeps_order():
    first, second = mandate("A"), mandate("B")
    skipped = mandate("C", issue_types=["Epic"])

    assert select_applicable([first, skipped, second], "PSR", "Story", TODAY) == [first, second]
