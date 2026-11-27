from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from plataforma.config import ConfigError
from plataforma.domain import Frozen

AuthMode = Literal["oidc", "dev"]
JiraAccessMode = Literal["oauth", "api_token", "snapshot"]
EvaluatorMode = Literal["llm", "fake"]

ENV_NAMES = {
    "env": "PLATAFORMA_ENV",
    "auth_mode": "PLATAFORMA_AUTH_MODE",
    "database_url": "PLATAFORMA_DATABASE_URL",
    "jira_access": "JIRA_ACCESS",
    "snapshot_dir": "PLATAFORMA_SNAPSHOT_DIR",
    "evaluator": "PLATAFORMA_EVALUATOR",
    "run_max_attempts": "PLATAFORMA_RUN_MAX_ATTEMPTS",
    "run_lease_seconds": "PLATAFORMA_RUN_LEASE_SECONDS",
    "worker_poll_seconds": "PLATAFORMA_WORKER_POLL_SECONDS",
}
OIDC_ENV_NAMES = {
    "issuer": "OIDC_ISSUER",
    "audience": "OIDC_AUDIENCE",
    "jwks_url": "OIDC_JWKS_URL",
}
LOCAL_ONLY: dict[str, set[str]] = {
    "auth_mode": {"dev"},
    "evaluator": {"fake"},
    "jira_access": {"snapshot", "api_token"},
}


class OidcSettings(Frozen):
    issuer: str
    audience: str
    jwks_url: str


class Settings(Frozen):
    """Configuração de API e worker, lida das variáveis de ambiente e validada no boot."""

    env: str = "production"
    auth_mode: AuthMode = "oidc"
    oidc: OidcSettings | None = None
    database_url: str
    jira_access: JiraAccessMode = "oauth"
    snapshot_dir: Path = Path("eval/seed")
    evaluator: EvaluatorMode = "llm"
    run_max_attempts: int = Field(default=3, ge=1)
    run_lease_seconds: float = Field(default=60.0, gt=0)
    worker_poll_seconds: float = Field(default=1.0, gt=0)

    @property
    def local(self) -> bool:
        return self.env == "local"

    @model_validator(mode="after")
    def _consistent(self) -> "Settings":
        for field, values in LOCAL_ONLY.items():
            value = getattr(self, field)
            if value in values and not self.local:
                raise ValueError(
                    f"{ENV_NAMES[field]}={value} só é aceito com PLATAFORMA_ENV=local "
                    f"(atual: {self.env})"
                )
        if self.auth_mode == "oidc" and self.oidc is None:
            raise ValueError(f"modo oidc exige {', '.join(OIDC_ENV_NAMES.values())}")
        if not self.database_url.startswith("postgresql"):
            raise ValueError("PLATAFORMA_DATABASE_URL deve apontar para Postgres")
        return self


def load_settings(env: Mapping[str, str]) -> Settings:
    def read(names: dict[str, str]) -> dict[str, str]:
        return {field: env[name].strip() for field, name in names.items() if env.get(name, "")}

    values: dict = read(ENV_NAMES)
    oidc = read(OIDC_ENV_NAMES)
    if oidc:
        values["oidc"] = oidc
    try:
        return Settings.model_validate(values)
    except ValidationError as exc:
        problems = "; ".join(_problem(error) for error in exc.errors())
        raise ConfigError(f"configuração inválida: {problems}") from exc


def _problem(error: dict) -> str:
    message = error["msg"].removeprefix("Value error, ")
    match error["loc"]:
        case ("oidc", field, *_):
            return f"{OIDC_ENV_NAMES[field]}: {message}"
        case (field, *_) if field in ENV_NAMES:
            return f"{ENV_NAMES[field]}: {message}"
        case _:
            return message
