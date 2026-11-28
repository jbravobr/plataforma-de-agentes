from pathlib import Path

import pytest

from plataforma.jira.fields import (
    FieldConfigError,
    FixedId,
    JiraField,
    field_ids_for,
    load_fields_config,
    parse_fields_config,
    resolve_fields,
)

ROOT = Path(__file__).resolve().parents[1]

CATALOG = [
    JiraField(id="summary", name="Summary"),
    JiraField(id="description", name="Description"),
    JiraField(id="customfield_10042", name="Critérios de aceite"),
    JiraField(id="customfield_10050", name="Critérios de Aceite (legado)"),
    JiraField(id="customfield_20001", name="Equipe"),
    JiraField(id="customfield_20002", name="Equipe"),
]

RAW = {
    "defaults": {"summary": "Summary", "description": "Description"},
    "projects": {
        "PSR": {
            "acceptance_criteria": "Critérios de aceite",
            "issue_types": {"Epic": {"acceptance_criteria": {"id": "customfield_10050"}}},
        },
        "OPS": {"description": {"id": "summary"}},
    },
}


def test_repo_example_parses():
    layers = load_fields_config(ROOT / "tests" / "fixtures" / "jira_fields.toml")

    assert [(layer.project, layer.issue_type) for layer in layers] == [
        (None, None),
        ("PSR", None),
        ("PSR", "Epic"),
    ]
    assert layers[2].fields["acceptance_criteria"] == FixedId(id="customfield_10042")


class TestPrecedence:
    resolved = resolve_fields(parse_fields_config(RAW), CATALOG)

    def test_defaults_only_for_project_without_section(self):
        ids = field_ids_for(self.resolved, "XYZ", "Story")

        assert ids == {"summary": "summary", "description": "description"}

    def test_project_adds_and_overrides_defaults(self):
        assert field_ids_for(self.resolved, "PSR", "Story")["acceptance_criteria"] == (
            "customfield_10042"
        )
        assert field_ids_for(self.resolved, "OPS", "Story")["description"] == "summary"

    def test_issue_type_beats_project(self):
        ids = field_ids_for(self.resolved, "PSR", "Epic")

        assert ids["acceptance_criteria"] == "customfield_10050"
        assert ids["summary"] == "summary"


def test_unknown_name_lists_candidates():
    raw = {"defaults": {"acceptance_criteria": "Criterios de aceite"}}

    with pytest.raises(FieldConfigError) as error:
        resolve_fields(parse_fields_config(raw), CATALOG)

    message = str(error.value)
    assert "defaults.acceptance_criteria" in message
    assert "'Critérios de aceite'" in message


def test_ambiguous_name_lists_ids_and_suggests_fixed_id():
    raw = {"projects": {"PSR": {"issue_types": {"Story": {"team": "Equipe"}}}}}

    with pytest.raises(FieldConfigError) as error:
        resolve_fields(parse_fields_config(raw), CATALOG)

    message = str(error.value)
    assert "projects.PSR.issue_types.Story.team" in message
    assert "customfield_20001" in message and "customfield_20002" in message
    assert "id =" in message


def test_fixed_id_must_exist_and_all_problems_are_reported_together():
    raw = {"defaults": {"a": {"id": "customfield_99999"}, "b": "Nada"}}

    with pytest.raises(FieldConfigError) as error:
        resolve_fields(parse_fields_config(raw), CATALOG)

    assert len(error.value.problems) == 2
    assert "customfield_99999" in error.value.problems[0]


def test_fixed_id_skips_name_lookup():
    raw = {"defaults": {"team": {"id": "customfield_20002"}}}

    resolved = resolve_fields(parse_fields_config(raw), CATALOG)

    assert field_ids_for(resolved, "PSR", "Story") == {"team": "customfield_20002"}


def test_unknown_section_and_bad_value_are_config_errors():
    with pytest.raises(FieldConfigError, match="seção desconhecida"):
        parse_fields_config({"padroes": {}})
    with pytest.raises(FieldConfigError):
        parse_fields_config({"defaults": {"summary": 42}})


def test_the_site_config_of_the_repo_parses():
    layers = load_fields_config(ROOT / "config" / "jira_fields.toml")

    assert {layer.project for layer in layers} == {None, "PSR"}
