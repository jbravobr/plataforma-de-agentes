from pathlib import Path

import pytest
from typer.testing import CliRunner

from plataforma.cli import app
from plataforma.config import ConfigError, load_platform_config

ROOT = Path(__file__).resolve().parents[1]


def test_repo_platform_config_loads():
    config = load_platform_config(ROOT / "config" / "platform.toml")

    assert config.models.evaluation == "avaliacao-padrao"
    assert config.models.direct["avaliacao-padrao"] == "claude-opus-5-5"
    assert config.models.headless.keys() == config.models.direct.keys()
    assert config.models.effort == "medium"
    assert config.paths.database == Path("var/plataforma.db")


def test_unknown_key_is_config_error(tmp_path):
    path = tmp_path / "platform.toml"
    path.write_text(
        '[models]\nevaluation = "x"\ntemperature = 0.2\n'
        '[paths]\nmandates_dir = "m"\njira_fields = "j"\ndatabase = "d"\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="temperature"):
        load_platform_config(path)


def test_missing_file_is_config_error(tmp_path):
    with pytest.raises(ConfigError, match="não encontrado"):
        load_platform_config(tmp_path / "nada.toml")


def test_cli_help_runs():
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "plataforma" in result.output.lower() or "Usage" in result.output
