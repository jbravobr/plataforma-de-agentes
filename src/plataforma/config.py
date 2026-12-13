import tomllib
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from plataforma.domain import Frozen

DEFAULT_CONFIG_PATH = Path("config/platform.toml")

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class ConfigError(Exception):
    pass


class ModelsConfig(Frozen):
    evaluation: str
    proposal: str | None = None
    effort: Effort | None = None
    max_tokens: int = Field(default=16000, gt=0)
    direct: dict[str, str] = Field(default_factory=dict)
    headless: dict[str, str] = Field(default_factory=dict)


class PathsConfig(Frozen):
    mandates_dir: Path
    agents_dir: Path = Path("agents")
    workflows_dir: Path = Path("workflows")
    jira_fields: Path
    database: Path


class ApprovalsConfig(Frozen):
    ttl_hours: float = Field(default=24, gt=0)


class Destination(Frozen):
    """Onde um agente gerador publica: o espaço e a página-pai, por id ou por título."""

    space_key: str = Field(min_length=1)
    parent_id: str | None = Field(default=None, pattern=r"^\d+$")
    parent_title: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _one_parent(self) -> "Destination":
        if (self.parent_id is None) == (self.parent_title is None):
            raise ValueError("informe parent_id ou parent_title, um dos dois")
        return self


class GenerationConfig(Frozen):
    """Agentes geradores: quanto do Confluence entra no contexto e onde cada um publica."""

    max_page_chars: int = Field(default=20_000, gt=0)
    max_context_chars: int = Field(default=60_000, gt=0)
    destinations: dict[str, Destination] = Field(default_factory=dict)


class OpenRetry(Frozen):
    """Erro passageiro do GitHub ao abrir o PR ou a issue: até `attempts` tentativas. A espera
    antes da seguinte é a que o GitHub pediu ou, sem pedido, começa em `first_wait_seconds` e
    dobra; nunca passa de `max_wait_seconds`. O worker espera parado, com o lease renovado."""

    attempts: int = Field(default=4, ge=1)
    first_wait_seconds: float = Field(default=2.0, ge=0)
    max_wait_seconds: float = Field(default=60.0, ge=0)


class BuilderConfig(Frozen):
    """Onde o Builder abre PR e issue. O token vem de GITHUB_TOKEN no ambiente, nunca daqui."""

    repo: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    base_branch: str = Field(min_length=1)
    model: str | None = Field(
        default=None, description="Alias do modelo do assistente; sem ele, o de avaliação."
    )
    retry: OpenRetry = Field(default_factory=OpenRetry)


class RetentionConfig(Frozen):
    """Prazos em dias: `audit_days` para as linhas de auditoria, `payload_days` para o snapshot
    e a avaliação guardados no run, os eventos e os checkpoints."""

    audit_days: int = Field(default=365, gt=0)
    payload_days: int = Field(default=90, gt=0)


class GabaritoConfig(Frozen):
    """Limites do gabarito, que gasta modelo a cada caso: quantos casos propostos ou aceitos
    uma suite guarda (e quantos aceitos um eval roda) e quanto texto, somado nos campos, o
    snapshot de um caso tem."""

    max_cases: int = Field(default=200, gt=0)
    max_snapshot_chars: int = Field(default=100_000, gt=0)


class Price(Frozen):
    """USD por milhão de tokens de um alias de modelo."""

    input: float = Field(ge=0)
    output: float = Field(ge=0)


class BudgetConfig(Frozen):
    """Teto de gasto por dia (UTC), em USD, por chave: o id do agente, ou `builder` para o
    assistente do Builder. Chave sem teto não é limitada. `reserve_usd`: o custo estimado de um
    run pendente (ou de uma resposta do Builder em andamento) por chave, que o pedido novo
    soma ao gasto; sem entrada, zero. `provisional`: os valores ainda não vêm da medição da
    fase 1B; aparece no /metrics e no health."""

    provisional: bool = True
    daily_usd: dict[str, float] = Field(default_factory=dict)
    reserve_usd: dict[str, float] = Field(default_factory=dict)

    @field_validator("daily_usd", "reserve_usd")
    @classmethod
    def _positive(cls, values: dict[str, float]) -> dict[str, float]:
        negative = sorted(key for key, value in values.items() if value < 0)
        if negative:
            raise ValueError(f"valor negativo para {', '.join(negative)}")
        return values


class PlatformConfig(Frozen):
    models: ModelsConfig
    paths: PathsConfig
    approvals: ApprovalsConfig = ApprovalsConfig()
    generation: GenerationConfig = GenerationConfig()
    builder: BuilderConfig | None = None


    retention: RetentionConfig = RetentionConfig()
    budget: BudgetConfig = BudgetConfig()
    gabarito: GabaritoConfig = GabaritoConfig()
    prices: dict[str, Price] = Field(default_factory=dict)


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
