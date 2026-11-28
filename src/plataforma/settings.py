from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator

from plataforma.config import ConfigError
from plataforma.domain import Frozen

AuthMode = Literal["oidc", "dev"]
JiraAccessMode = Literal["oauth", "api_token", "snapshot"]
EvaluatorMode = Literal["llm", "fake"]

ENV_NAMES = {
    "env": "PLATAFORMA_ENV",
    "auth_mode": "PLATAFORMA_AUTH_MODE",
    "database_url": "DATABASE_URL",
    "secret_key": "PLATAFORMA_SECRET_KEY",
    "jira_access": "JIRA_ACCESS",
    "jira_cloud_id": "JIRA_CLOUD_ID",
    "snapshot_dir": "PLATAFORMA_SNAPSHOT_DIR",
    "snapshot_write_dir": "PLATAFORMA_SNAPSHOT_WRITE_DIR",
    "confluence_local_dir": "PLATAFORMA_CONFLUENCE_LOCAL_DIR",
    "evaluator": "PLATAFORMA_EVALUATOR",
    "run_max_attempts": "PLATAFORMA_RUN_MAX_ATTEMPTS",
    "run_lease_seconds": "PLATAFORMA_RUN_LEASE_SECONDS",
    "worker_poll_seconds": "PLATAFORMA_WORKER_POLL_SECONDS",
    "github_token": "GITHUB_TOKEN",
    "metrics_token": "PLATAFORMA_METRICS_TOKEN",
    "max_body_bytes": "PLATAFORMA_MAX_BODY_BYTES",
}
GROUP_ENV_NAMES = {
    "oidc": {
        "issuer": "OIDC_ISSUER",
        "audience": "OIDC_AUDIENCE",
        "jwks_url": "OIDC_JWKS_URL",
    },
    "atlassian": {
        "client_id": "ATLASSIAN_CLIENT_ID",
        "client_secret": "ATLASSIAN_CLIENT_SECRET",
        "redirect_uri": "ATLASSIAN_REDIRECT_URI",
    },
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


class AtlassianSettings(Frozen):
    """App OAuth 2.0 (3LO) registrado no console de desenvolvedor da Atlassian."""

    client_id: str
    client_secret: SecretStr
    redirect_uri: str = Field(pattern=r"^https?://\S+$")


class Settings(Frozen):
    """Configuração de API e worker, lida das variáveis de ambiente e validada no boot."""

    env: str = "production"
    auth_mode: AuthMode = "oidc"
    oidc: OidcSettings | None = None
    database_url: str
    secret_key: SecretStr | None = None
    jira_access: JiraAccessMode = "oauth"
    atlassian: AtlassianSettings | None = None
    jira_cloud_id: str | None = None
    snapshot_dir: Path = Path("eval/seed")
    snapshot_write_dir: Path = Path("var/jira-local")
    confluence_local_dir: Path = Path("var/confluence-local")
    evaluator: EvaluatorMode = "llm"
    run_max_attempts: int = Field(default=3, ge=1)
    run_lease_seconds: float = Field(default=60.0, gt=0)
    worker_poll_seconds: float = Field(default=1.0, gt=0)
    github_token: SecretStr | None = None
    """Token do Builder no GitHub (Contents, Pull requests e Issues do repositório)."""
    metrics_token: SecretStr | None = None
    """Token que o coletor do Prometheus manda em `GET /metrics`; sem ele, a rota é 404."""
    max_body_bytes: int = Field(default=1_048_576, gt=0)

    @property
    def local(self) -> bool:
        return self.env == "local"

    @field_validator("secret_key")
    @classmethod
    def _fernet_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            try:
                Fernet(value.get_secret_value())
            except ValueError:
                raise ValueError(
                    "use uma chave Fernet (32 bytes em base64 url-safe); gere com "
                    "Fernet.generate_key()"
                ) from None
        return value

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
            raise ValueError(f"modo oidc exige {', '.join(GROUP_ENV_NAMES['oidc'].values())}")
        if not self.database_url.startswith("postgres"):
            raise ValueError("DATABASE_URL deve apontar para Postgres")
        if self.jira_access == "oauth" and self.atlassian is None:
            names = ", ".join(GROUP_ENV_NAMES["atlassian"].values())
            raise ValueError(f"JIRA_ACCESS=oauth exige {names}")
        if self.atlassian is not None and self.secret_key is None:
            raise ValueError("o OAuth da Atlassian exige PLATAFORMA_SECRET_KEY")
        if self.jira_access == "oauth" and not self.local and self.jira_cloud_id is None:
            raise ValueError(
                "JIRA_ACCESS=oauth fora de PLATAFORMA_ENV=local exige JIRA_CLOUD_ID: o site "
                "Jira da organização, o único que as conexões aceitam"
            )
        return self


def load_settings(env: Mapping[str, str]) -> Settings:
    def read(names: dict[str, str]) -> dict[str, str]:
        return {field: env[name].strip() for field, name in names.items() if env.get(name, "")}

    values: dict = read(ENV_NAMES)
    for group, names in GROUP_ENV_NAMES.items():
        if found := read(names):
            values[group] = found
    try:
        return Settings.model_validate(values)
    except ValidationError as exc:
        problems = "; ".join(_problem(error) for error in exc.errors())
        raise ConfigError(f"configuração inválida: {problems}") from exc


def _problem(error: dict) -> str:
    message = error["msg"].removeprefix("Value error, ")
    match error["loc"]:
        case (group, field, *_) if group in GROUP_ENV_NAMES:
            return f"{GROUP_ENV_NAMES[group][field]}: {message}"
        case (field, *_) if field in ENV_NAMES:
            return f"{ENV_NAMES[field]}: {message}"
        case _:
            return message
