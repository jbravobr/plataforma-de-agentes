import pytest
from cryptography.fernet import Fernet

from plataforma.config import ConfigError
from plataforma.settings import load_settings

PG = "postgresql+psycopg://u@localhost/db"
SECRET_KEY = Fernet.generate_key().decode()
ATLASSIAN = {
    "ATLASSIAN_CLIENT_ID": "app-id",
    "ATLASSIAN_CLIENT_SECRET": "app-secret",
    "ATLASSIAN_REDIRECT_URI": "https://plataforma.example/api/v1/jira/callback",
    "PLATAFORMA_SECRET_KEY": SECRET_KEY,
}
OIDC = {
    "OIDC_ISSUER": "https://idp.example/",
    "OIDC_AUDIENCE": "plataforma-api",
    "OIDC_JWKS_URL": "https://idp.example/jwks",
    **ATLASSIAN,
}


@pytest.mark.parametrize("env", [{}, {"PLATAFORMA_ENV": "production"}, {"PLATAFORMA_ENV": "Local"}])
def test_dev_auth_is_refused_outside_local(env):
    with pytest.raises(ConfigError, match="PLATAFORMA_AUTH_MODE=dev só é aceito com"):
        load_settings({**env, "PLATAFORMA_AUTH_MODE": "dev", "DATABASE_URL": PG})


def test_dev_auth_is_accepted_in_local_without_oidc():
    settings = load_settings(
        {"PLATAFORMA_ENV": "local", "PLATAFORMA_AUTH_MODE": "dev", "DATABASE_URL": PG, **ATLASSIAN}
    )

    assert (settings.auth_mode, settings.oidc) == ("dev", None)


def test_oidc_is_the_default_and_needs_every_variable():
    settings = load_settings({**OIDC, "DATABASE_URL": PG})
    assert settings.auth_mode == "oidc"
    assert settings.oidc.audience == "plataforma-api"

    with pytest.raises(ConfigError, match="OIDC_JWKS_URL: Field required"):
        load_settings({**OIDC, "OIDC_JWKS_URL": "", "DATABASE_URL": PG})
    with pytest.raises(ConfigError, match="modo oidc exige OIDC_ISSUER"):
        load_settings({"DATABASE_URL": PG})


def test_api_and_worker_need_postgres():
    with pytest.raises(ConfigError, match="DATABASE_URL: Field required"):
        load_settings(OIDC)
    with pytest.raises(ConfigError, match="deve apontar para Postgres"):
        load_settings({**OIDC, "DATABASE_URL": "sqlite:///var/plataforma.db"})


@pytest.mark.parametrize(
    "option",
    [
        {"PLATAFORMA_EVALUATOR": "fake"},
        {"JIRA_ACCESS": "snapshot"},
        {"JIRA_ACCESS": "api_token"},
    ],
)
def test_fake_evaluator_and_shared_jira_access_are_local_only(option):
    base = {**OIDC, "DATABASE_URL": PG, **option}
    with pytest.raises(ConfigError, match="só é aceito com PLATAFORMA_ENV=local"):
        load_settings(base)

    assert load_settings({**base, "PLATAFORMA_ENV": "local"})


def test_worker_numbers_come_from_the_environment():
    settings = load_settings(
        {
            **OIDC,
            "DATABASE_URL": PG,
            "PLATAFORMA_RUN_MAX_ATTEMPTS": "5",
            "PLATAFORMA_RUN_LEASE_SECONDS": "2.5",
        }
    )

    assert (settings.run_max_attempts, settings.run_lease_seconds) == (5, 2.5)
    with pytest.raises(ConfigError, match="PLATAFORMA_RUN_MAX_ATTEMPTS"):
        load_settings({**OIDC, "DATABASE_URL": PG, "PLATAFORMA_RUN_MAX_ATTEMPTS": "0"})


def test_oauth_is_the_default_jira_access_and_needs_the_atlassian_app():
    settings = load_settings({**OIDC, "DATABASE_URL": PG, "JIRA_CLOUD_ID": "cloud-1"})
    assert settings.jira_access == "oauth"
    assert (settings.atlassian.client_id, settings.jira_cloud_id) == ("app-id", "cloud-1")
    assert "app-secret" not in repr(settings)

    without_app = {k: v for k, v in OIDC.items() if not k.startswith("ATLASSIAN_")}
    with pytest.raises(ConfigError, match="JIRA_ACCESS=oauth exige ATLASSIAN_CLIENT_ID"):
        load_settings({**without_app, "DATABASE_URL": PG})
    with pytest.raises(ConfigError, match="ATLASSIAN_CLIENT_SECRET: Field required"):
        load_settings({**OIDC, "ATLASSIAN_CLIENT_SECRET": "", "DATABASE_URL": PG})
    with pytest.raises(ConfigError, match="ATLASSIAN_REDIRECT_URI: String should match"):
        load_settings({**OIDC, "ATLASSIAN_REDIRECT_URI": "/callback", "DATABASE_URL": PG})


@pytest.mark.xfail(strict=True, reason="JIRA_ACCESS=oauth sobe sem JIRA_CLOUD_ID fora do local")
def test_oauth_outside_local_needs_the_jira_site_of_the_organization():
    with pytest.raises(ConfigError, match="fora de PLATAFORMA_ENV=local exige JIRA_CLOUD_ID"):
        load_settings({**OIDC, "DATABASE_URL": PG})
    local = {"PLATAFORMA_ENV": "local", "PLATAFORMA_AUTH_MODE": "dev", "DATABASE_URL": PG}
    settings = load_settings({**ATLASSIAN, **local})
    assert (settings.jira_access, settings.jira_cloud_id) == ("oauth", None)


def test_the_atlassian_app_needs_a_fernet_secret_key():
    with pytest.raises(ConfigError, match="exige PLATAFORMA_SECRET_KEY"):
        load_settings({**OIDC, "PLATAFORMA_SECRET_KEY": "", "DATABASE_URL": PG})
    with pytest.raises(ConfigError, match="PLATAFORMA_SECRET_KEY: use uma chave Fernet") as err:
        load_settings({**OIDC, "PLATAFORMA_SECRET_KEY": "curta-demais", "DATABASE_URL": PG})
    assert "curta-demais" not in str(err.value)
