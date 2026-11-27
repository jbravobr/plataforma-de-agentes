import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

DEFAULT_CONFIG_PATH = Path("config/platform.toml")

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class ConfigError(Exception):
    pass


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelsConfig(_Frozen):
    evaluation: str
    effort: Effort | None = None
    max_tokens: int = Field(default=16000, gt=0)
    direct: dict[str, str] = Field(default_factory=dict)


class PathsConfig(_Frozen):
    mandates_dir: Path
    jira_fields: Path
    database: Path


class PlatformConfig(_Frozen):
    models: ModelsConfig
    paths: PathsConfig


def read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError as exc:
        raise ConfigError(f"arquivo de configuração não encontrado: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: TOML inválido: {exc}") from exc


def load_platform_config(path: Path = DEFAULT_CONFIG_PATH) -> PlatformConfig:
    try:
        return PlatformConfig.model_validate(read_toml(path))
    except ValidationError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
